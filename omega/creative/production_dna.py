"""ADN de producción — instrumentación rica por video (el dataset propietario, no solo el número).

Un `production_outcome` guarda UN número (éxito 0..1). Eso dice "funcionó o no", pero no POR QUÉ.
El ADN captura el "cómo se hizo" de cada video ANTES de publicar (hook_type, story_type, cta_type,
bloques con su técnica y duración) y, cuando llegan las analíticas, el "qué pasó" (CTR, AVD,
retención media y por bloque, fuente de tráfico). Unidos al outcome, permiten preguntar
"¿qué tipo de hook retiene mejor en MI audiencia?" — el activo difícil de copiar.

RIGOR (crítico): con pocos videos, agrupar éxito por una dimensión del ADN es RUIDO — cada bloque
co-varía con b-roll/voz/música/ritmo (confounding). `dna_calibration` marca 'provisional' hasta
tener n suficiente. La gráfica dice DÓNDE; para saber POR QUÉ hay que aislar la variable
(ver creative/experiments.py y su guard de significancia). Este módulo ALMACENA; no concluye solo.
"""

from __future__ import annotations

import json
import sqlite3
import time

# Dimensiones categóricas por las que se puede calibrar (whitelist: también evita inyección SQL).
DIMENSIONS = {"hook_type", "story_type", "cta_type", "renderer_version"}

# Motor que RENDERIZÓ el video. v1 (canvas 2D procedural, docs/guiones/short-renderer.html) y v2
# (HyperFrames: imagen real, 3D, ritmo medido — docs/V2-CALIDAD.md) NO son comparables: cambiar de
# renderer cambia a la vez imagen, ritmo, tipografía y mezcla. Misma lógica que `score_version`:
# mirar SIEMPRE esto antes de comparar dos videos. Lista cerrada: un typo no crea un grupo nuevo.
RENDERERS = {"v1-canvas", "v2-hyperframes"}
# Todo lo registrado antes de que existiera esta columna salió del motor canvas: el v2 nació el
# 23-sep-2026 (todos los `ref` publicados viven en SHORTS[...] de short-renderer.html).
RENDERER_PREVIO = "v1-canvas"

SCHEMA = """
CREATE TABLE IF NOT EXISTS production_dna (
    production_ref TEXT    PRIMARY KEY,
    hook_type      TEXT,                    -- story | question | contrarian | stat | shock ...
    story_type     TEXT,                    -- personal | character | case_study | none ...
    cta_type       TEXT,                    -- session | subscribe | comment | none ...
    length_s       INTEGER,                 -- duración total del video (s)
    renderer_version TEXT,                  -- v1-canvas | v2-hyperframes (ver RENDERERS)
    block_count    INTEGER NOT NULL,
    blocks         TEXT    NOT NULL,        -- json: [{block, technique, length_s}]
    recorded_at    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS production_analytics (
    production_ref     TEXT    PRIMARY KEY,
    ctr                REAL,                -- click-through de la miniatura (0..1)
    avd_pct            REAL,                -- average view duration como % del video (0..1)
    retention_avg      REAL,                -- retención media (0..1)
    views              INTEGER,             -- vistas absolutas (para horas-vistas = views*avd)
    traffic_source     TEXT,                -- browse | suggested | search | shorts | external ...
    retention_by_block TEXT,               -- json: {block: retention_pct}
    measured_at        INTEGER NOT NULL
);
-- COSTE de aprendizaje: cuánto costó producir este video. Sin esto no puedes optimizar el
-- RENDIMIENTO POR UNIDAD DE ESFUERZO (horas vistas por hora de trabajo) — clave para una fábrica.
CREATE TABLE IF NOT EXISTS production_cost (
    production_ref     TEXT    PRIMARY KEY,
    research_hours     REAL,
    script_hours       REAL,
    edit_hours         REAL,
    ai_cost_usd        REAL,
    time_to_publish_h  REAL,                -- horas de calendario idea -> publicado
    recorded_at        INTEGER NOT NULL
);
-- DÓNDE vive cada video publicado. Antes solo estaba en data/publish_<ref>.json, que NO viaja al
-- repo de estado: una sesión nueva en la nube no sabía qué video aprobar ni de cuál leer analytics.
CREATE TABLE IF NOT EXISTS production_video (
    production_ref TEXT    NOT NULL,
    platform       TEXT    NOT NULL,        -- youtube | facebook | instagram
    video_id       TEXT    NOT NULL,
    publish_at     TEXT,                    -- ISO UTC: programado; analytics-sync pone el real
    recorded_at    INTEGER NOT NULL,
    PRIMARY KEY (production_ref, platform)
);
-- Curva de retención COMPLETA (100 puntos de YouTube Analytics). watch_ratio puede pasar de 1 en
-- Shorts (bucles/repeticiones): se guarda tal cual; solo retention_by_block se recorta a [0,1].
CREATE TABLE IF NOT EXISTS production_retention (
    production_ref TEXT    NOT NULL,
    t_ratio        REAL    NOT NULL,        -- posición en el video (0..1)
    watch_ratio    REAL    NOT NULL,        -- audienceWatchRatio
    relative       REAL,                    -- relativeRetentionPerformance (vs videos de igual duración)
    PRIMARY KEY (production_ref, t_ratio)
);
-- Qué BUSCÓ la gente que llegó al video desde la búsqueda de YouTube: demanda real, medida.
CREATE TABLE IF NOT EXISTS production_search_terms (
    production_ref TEXT    NOT NULL,
    term           TEXT    NOT NULL,
    views          INTEGER NOT NULL,
    measured_at    INTEGER NOT NULL,
    PRIMARY KEY (production_ref, term)
);
-- Latest metrics of each Facebook/Instagram reel (meta-sync). NULL = the platform does not report it.
CREATE TABLE IF NOT EXISTS production_social (
    production_ref TEXT    NOT NULL,
    platform       TEXT    NOT NULL,        -- facebook | instagram
    views          INTEGER,
    reach          INTEGER,
    likes          INTEGER,
    comments       INTEGER,
    saved          INTEGER,
    shares         INTEGER,
    replays        INTEGER,
    avg_watch_s    REAL,
    measured_at    INTEGER NOT NULL,
    PRIMARY KEY (production_ref, platform)
);
-- Hourly public counters after publishing (docs/OBSERVATORIO.md P0): Analytics lags 48-72 h, the
-- Data API does not, so this is the only view of the first hours, when the feed test is decided.
CREATE TABLE IF NOT EXISTS production_snapshot (
    production_ref TEXT    NOT NULL,
    platform       TEXT    NOT NULL,
    hora           INTEGER NOT NULL,        -- whole hours since publishing (one row per hour)
    t_horas        REAL    NOT NULL,
    views          INTEGER,
    likes          INTEGER,                 -- NULL = hidden by the platform, not zero
    comments       INTEGER,
    measured_at    INTEGER NOT NULL,
    PRIMARY KEY (production_ref, platform, hora)
);
"""


def _ensure_columns(
    con: sqlite3.Connection, table: str, columns: dict[str, str]
) -> set[str]:
    """Añade columnas que faltan en una tabla ya existente. `CREATE TABLE IF NOT EXISTS` NO
    migra: si el esquema gana una columna nueva, una BD creada con el esquema viejo se queda
    sin ella y los INSERT petan en silencio. Idempotente. Devuelve las columnas AÑADIDAS."""
    have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    added = set()
    for name, decl in columns.items():
        if name not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
            added.add(name)
    return added


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    # Migraciones idempotentes para BDs creadas antes de que el esquema ganara estas columnas.
    _ensure_columns(
        con,
        "production_analytics",
        {
            "views": "INTEGER",
            "engaged_views": "INTEGER",
            "avg_view_pct_raw": "REAL",
            "subs_gained": "INTEGER",
            "traffic_breakdown": "TEXT",
            "comments": "INTEGER",
        },
    )
    # follow engine (9-dec): which episode of the umbrella series; NULL = before the series
    _ensure_columns(
        con,
        "production_dna",
        {"serie": "TEXT", "episodio": "INTEGER", "parte": "INTEGER"},
    )
    # Instagram Trial Reel graduation strategy (NULL = normal reel). The Graph API cannot read it
    # back, so publish-ig stores it and meta-sync copies it next to each measurement.
    _ensure_columns(con, "production_video", {"trial": "TEXT"})
    _ensure_columns(con, "production_social", {"trial": "TEXT"})
    if "renderer_version" in _ensure_columns(
        con, "production_dna", {"renderer_version": "TEXT"}
    ):
        # Solo en el instante en que nace la columna: lo que ya había es v1 por construcción.
        # Después, un NULL significa "no declarado" y así se muestra — no se rellena a ciegas.
        con.execute(
            "UPDATE production_dna SET renderer_version=? WHERE renderer_version IS NULL",
            (RENDERER_PREVIO,),
        )
    con.commit()


def record_dna(
    con: sqlite3.Connection,
    *,
    production_ref: str,
    blocks: list[dict],
    hook_type: str | None = None,
    story_type: str | None = None,
    cta_type: str | None = None,
    length_s: int | None = None,
    renderer_version: str | None = None,
    serie: str | None = None,
    episodio: int | None = None,
    parte: int | None = None,
    now: int | None = None,
) -> None:
    """Registra el ADN de producción (el 'cómo se hizo') ANTES de publicar. Idempotente por ref.

    blocks: lista de {block, technique, length_s}. block_count se deriva. Capturar esto antes de
    publicar es lo que evita PERDER la señal por bloque del primer video.
    serie/episodio/parte: the umbrella series episode (parte 1/2 of a 2-part story, None = one piece)."""
    if not production_ref:
        raise ValueError("falta production_ref")
    if not isinstance(blocks, list):
        raise TypeError("blocks debe ser una lista de {block, technique, length_s}")
    if renderer_version is not None and renderer_version not in RENDERERS:
        raise ValueError(
            f"renderer_version inválido: {renderer_version!r}. Permitidos: {sorted(RENDERERS)}"
        )
    now = now or int(time.time())
    con.execute(
        "INSERT OR REPLACE INTO production_dna (production_ref, hook_type, story_type, cta_type, "
        "length_s, renderer_version, block_count, blocks, recorded_at, serie, episodio, parte) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            production_ref,
            hook_type,
            story_type,
            cta_type,
            length_s,
            renderer_version,
            len(blocks),
            json.dumps(blocks, ensure_ascii=False),
            now,
            serie,
            episodio,
            parte,
        ),
    )
    con.commit()


def record_analytics(
    con: sqlite3.Connection,
    *,
    production_ref: str,
    ctr: float | None = None,
    avd_pct: float | None = None,
    retention_avg: float | None = None,
    views: int | None = None,
    traffic_source: str | None = None,
    retention_by_block: dict | None = None,
    engaged_views: int | None = None,
    avg_view_pct_raw: float | None = None,
    subs_gained: int | None = None,
    traffic_breakdown: dict | None = None,
    comments: int | None = None,
    now: int | None = None,
) -> None:
    """Registra las analíticas MEDIDAS (el 'qué pasó') tras publicar. Se une al ADN + outcome.

    GUARD de captura-en-origen: ctr/avd_pct/retention_avg son FRACCIONES [0,1], pero YouTube
    Studio las muestra como porcentaje ("CTR 4.5%"). Sin este guard, teclear 4.5 envenenaría el
    dataset en silencio y la calibración con n bajo quedaría basura sin aviso."""
    for field, val in (
        ("ctr", ctr),
        ("avd_pct", avd_pct),
        ("retention_avg", retention_avg),
    ):
        if val is not None and not (0.0 <= val <= 1.0):
            raise ValueError(
                f"{field}={val} fuera de [0,1]. Es FRACCIÓN, no porcentaje: "
                f"si YouTube Studio dice '{val}%', registra {val}/100."
            )
    if views is not None and views < 0:
        raise ValueError(f"views={views} no puede ser negativo")
    if retention_by_block:
        bad = {
            k: v for k, v in retention_by_block.items() if not (0.0 <= float(v) <= 1.0)
        }
        if bad:
            raise ValueError(
                f"retention_by_block fuera de [0,1]: {bad}. "
                "Son fracciones (85% -> 0.85)."
            )
    now = now or int(time.time())
    con.execute(
        "INSERT OR REPLACE INTO production_analytics (production_ref, ctr, avd_pct, retention_avg, "
        "views, traffic_source, retention_by_block, engaged_views, avg_view_pct_raw, subs_gained, "
        "traffic_breakdown, measured_at, comments) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            production_ref,
            ctr,
            avd_pct,
            retention_avg,
            views,
            traffic_source,
            json.dumps(retention_by_block, ensure_ascii=False)
            if retention_by_block
            else None,
            engaged_views,
            avg_view_pct_raw,
            subs_gained,
            json.dumps(traffic_breakdown) if traffic_breakdown else None,
            now,
            comments,
        ),
    )
    con.commit()


def record_video(
    con: sqlite3.Connection,
    production_ref: str,
    video_id: str,
    *,
    platform: str = "youtube",
    publish_at: str | None = None,
    trial: str | None = None,
    now: int | None = None,
) -> None:
    """Dónde quedó publicado (o subido como privado) un video. Idempotente; conserva publish_at
    previo si no se pasa uno nuevo. trial: Instagram Trial Reel graduation strategy, None = normal;
    a new video_id replaces it, so a --forzar re-upload as a normal reel clears the mark."""
    if not production_ref or not video_id:
        raise ValueError("faltan production_ref o video_id")
    con.execute(
        "INSERT INTO production_video (production_ref, platform, video_id, publish_at, recorded_at, "
        "trial) VALUES (?,?,?,?,?,?) ON CONFLICT(production_ref, platform) DO UPDATE SET "
        "publish_at=COALESCE(excluded.publish_at, publish_at), "
        "trial=CASE WHEN excluded.video_id = video_id THEN COALESCE(excluded.trial, trial) "
        "ELSE excluded.trial END, "
        "video_id=excluded.video_id, recorded_at=excluded.recorded_at",
        (
            production_ref,
            platform,
            video_id,
            publish_at,
            now or int(time.time()),
            trial,
        ),
    )
    con.commit()


def video_de(
    con: sqlite3.Connection, production_ref: str, platform: str = "youtube"
) -> str | None:
    row = con.execute(
        "SELECT video_id FROM production_video WHERE production_ref=? AND platform=?",
        (production_ref, platform),
    ).fetchone()
    return row[0] if row else None


def record_social(
    con: sqlite3.Connection,
    production_ref: str,
    platform: str,
    metricas: dict,
    now: int | None = None,
) -> None:
    """Replaces the stored metrics of a reel with the latest measurement."""
    columnas = (
        "views",
        "reach",
        "likes",
        "comments",
        "saved",
        "shares",
        "replays",
        "avg_watch_s",
        "trial",
    )
    con.execute(
        "INSERT OR REPLACE INTO production_social (production_ref, platform, measured_at, "
        f"{', '.join(columnas)}) VALUES (?, ?, ?{', ?' * len(columnas)})",
        (
            production_ref,
            platform,
            now or int(time.time()),
            *(metricas.get(c) for c in columnas),
        ),
    )
    con.commit()


def record_cost(
    con: sqlite3.Connection,
    *,
    production_ref: str,
    research_hours: float | None = None,
    script_hours: float | None = None,
    edit_hours: float | None = None,
    ai_cost_usd: float | None = None,
    time_to_publish_h: float | None = None,
    now: int | None = None,
) -> None:
    """Registra el COSTE de producir un video. Habilita el rendimiento por unidad de esfuerzo."""
    now = now or int(time.time())
    con.execute(
        "INSERT OR REPLACE INTO production_cost (production_ref, research_hours, script_hours, "
        "edit_hours, ai_cost_usd, time_to_publish_h, recorded_at) VALUES (?,?,?,?,?,?,?)",
        (
            production_ref,
            research_hours,
            script_hours,
            edit_hours,
            ai_cost_usd,
            time_to_publish_h,
            now,
        ),
    )
    con.commit()


def efficiency(con: sqlite3.Connection) -> list[dict]:
    """Rendimiento por esfuerzo: para cada video con coste + resultado, éxito por hora de trabajo.

    CRUDO a propósito (proxy): 'éxito/hora' hasta que se registren horas-vistas absolutas. Responde
    la pregunta que un canal normal no puede: ¿qué produce más valor por hora invertida?"""
    rows = con.execute(
        "SELECT c.production_ref, c.research_hours, c.script_hours, c.edit_hours, po.success "
        "FROM production_cost c JOIN production_outcome po ON po.production_ref = c.production_ref"
    ).fetchall()
    out = []
    for r in rows:
        total_h = sum(
            x for x in (r["research_hours"], r["script_hours"], r["edit_hours"]) if x
        )
        out.append(
            {
                "production_ref": r["production_ref"],
                "total_hours": round(total_h, 1),
                "success": r["success"],
                "success_per_hour": round(r["success"] / total_h, 3)
                if total_h
                else None,
            }
        )
    out.sort(
        key=lambda x: (x["success_per_hour"] is not None, x["success_per_hour"] or 0),
        reverse=True,
    )
    return out


def fetch_dna(con: sqlite3.Connection, production_ref: str) -> dict | None:
    r = con.execute(
        "SELECT * FROM production_dna WHERE production_ref=?", (production_ref,)
    ).fetchone()
    if r is None:
        return None
    d = dict(r)
    d["blocks"] = json.loads(d["blocks"]) if d["blocks"] else []
    return d


def list_dna(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT * FROM production_dna ORDER BY recorded_at").fetchall()
    return [dict(r) for r in rows]


def dna_calibration(
    con: sqlite3.Connection, dimension: str, *, min_n: int = 1, confident_n: int = 3
) -> list[dict]:
    """Tasa de éxito real agrupada por una dimensión del ADN (hook_type/story_type/cta_type).

    Solo cuenta producciones con resultado MEDIDO (join con production_outcome). Marca
    'provisional': True cuando n < confident_n — con pocos datos NO es una conclusión (confounding).
    'mixed_renderer': True cuando el grupo junta videos de renderers distintos (v1 y v2 no son
    comparables: el grupo mezcla la dimensión con el cambio de motor).
    """
    if dimension not in DIMENSIONS:
        raise ValueError(
            f"dimensión inválida: {dimension!r}. Permitidas: {sorted(DIMENSIONS)}"
        )
    # dimension viene de la whitelist DIMENSIONS -> seguro interpolarlo
    rows = con.execute(
        f"SELECT d.{dimension} AS v, d.renderer_version AS rv, po.success FROM production_dna d "
        "JOIN production_outcome po ON po.production_ref = d.production_ref"
    ).fetchall()

    agg: dict[str, list[float]] = {}
    motores: dict[str, set] = {}
    for r in rows:
        if r["v"] is None:
            continue
        agg.setdefault(r["v"], []).append(r["success"])
        motores.setdefault(r["v"], set()).add(r["rv"])

    out = []
    for value, vals in agg.items():
        if len(vals) < min_n:
            continue
        out.append(
            {
                "value": value,
                "n": len(vals),
                "success_rate": round(sum(vals) / len(vals), 3),
                "provisional": len(vals) < confident_n,
                "mixed_renderer": len(motores[value]) > 1,
            }
        )
    out.sort(key=lambda x: x["success_rate"], reverse=True)
    return out


SERIE_ANTES = "antes de la serie"


def follow_report(con: sqlite3.Connection) -> list[dict]:
    """Follow engine (9-dec): subscribers per 1,000 YouTube views and comments per video, by group:
    series vs before, 2-part vs one-piece, close type (cta_type). Only published Shorts (production_video).
    Comments = YouTube (production_analytics, measured since 9-dec) + Facebook + Instagram reels."""
    filas = con.execute(
        "SELECT d.serie, d.parte, d.cta_type, a.views, a.subs_gained, a.comments AS c_yt, "
        "(SELECT SUM(s.comments) FROM production_social s WHERE s.production_ref = v.production_ref) AS c_meta "
        "FROM production_video v "
        "LEFT JOIN production_dna d ON d.production_ref = v.production_ref "
        "LEFT JOIN production_analytics a ON a.production_ref = v.production_ref "
        "WHERE v.platform = 'youtube'"
    ).fetchall()

    def grupos(f) -> list[tuple[str, str]]:
        antes = not f["serie"]
        return [
            ("serie", SERIE_ANTES if antes else f["serie"]),
            (
                "partes",
                SERIE_ANTES if antes else ("2 partes" if f["parte"] else "una pieza"),
            ),
            ("cierre", f["cta_type"] or "sin dato"),
        ]

    agg: dict[tuple[str, str], list] = {}
    for f in filas:
        for g in grupos(f):
            agg.setdefault(g, []).append(f)
    out = []
    for (dim, grupo), fs in agg.items():
        views = sum(f["views"] or 0 for f in fs)
        subs = sum(f["subs_gained"] or 0 for f in fs)
        c_yt = [f["c_yt"] for f in fs if f["c_yt"] is not None]
        comentarios = sum(c_yt) + sum(f["c_meta"] or 0 for f in fs)
        out.append(
            {
                "dimension": dim,
                "grupo": grupo,
                "n": len(fs),
                "views": views,
                "subs": subs,
                "subs_per_1000": round(1000 * subs / views, 2) if views else None,
                "comentarios": comentarios,
                "comentarios_por_video": round(comentarios / len(fs), 2),
                "yt_comentarios_medidos": len(c_yt),
            }
        )
    out.sort(key=lambda r: (r["dimension"], -r["n"]))
    return out

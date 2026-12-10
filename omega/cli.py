"""CLI de El Analista.

Comandos:
  python -m omega.cli ingest     # captura RSS -> SQLite (correr a diario)
  python -m omega.cli trends     # reporte de temas en alza/caída
  python -m omega.cli youtube <query>   # demanda REAL: qué temas mueven vistas (YouTube API)
  python -m omega.cli youtube-scan      # barre el nicho y CACHEA demanda -> alimenta 'decide'
  python -m omega.cli youtube-evergreen # catálogo de >=90 días que SIGUE vivo (lo que sí despega)
  python -m omega.cli outliers          # IDEAS probadas: Shorts con vistas >=10x subs de su canal
  python -m omega.cli related <tema>    # temas ADYACENTES: qué más ve esa audiencia (#1)
  python -m omega.cli signals    # extrae señales de lo observado (extractores-plugin)
  python -m omega.cli decide     # flujo completo: señales -> hipótesis -> decisión explicable
  python -m omega.cli patterns   # muestra el Creative Knowledge Base (vocabulario de craft)
  python -m omega.cli combine <sujeto>   # divergencia: k encuadres distintos de un sujeto
  python -m omega.cli think <sujeto>     # el director PIENSA un sujeto (usa LLM si hay key)
  python -m omega.cli record-think [file]          # registra el resultado que te dio tu Claude
  python -m omega.cli record-dna [file]            # registra el ADN de produccion de un video
  python -m omega.cli record-analytics [file]      # registra CTR/AVD/retencion tras publicar
  python -m omega.cli record-cost [file]           # registra horas/coste de producir el video
  python -m omega.cli publish <ref> [file]         # sube el MP4 a YouTube (privado por defecto)
  python -m omega.cli meta-auth                    # setup de una vez: autoriza Facebook/Instagram
  python -m omega.cli publish-fb <ref> [--publicar] # sube a la Pagina de Facebook (borrador por defecto)
  python -m omega.cli publish-ig <ref> [--publicar] [--trial] # Reel de Instagram (sin publicar por defecto; --trial = Trial Reel)
  python -m omega.cli dna                          # dataset de ADN + calibracion + rendimiento/hora
  python -m omega.cli record-outcome <ref> <0..1>  # tras publicar: registra el resultado medido
  python -m omega.cli rescore [--dry-run]          # recalcula el exito de todos desde analytics
  python -m omega.cli analytics-sync [<ref>] [--dry-run]  # trae de YouTube Analytics retención/búsquedas + rescore
  python -m omega.cli vincular <ref> <video_id>    # asocia un video ya subido a su ref (para analytics/programar)
  python -m omega.cli comentar <ref>               # publica el comentario aprobado del Short (ya público); fijarlo es a mano
  python -m omega.cli publicar <ref> [--publicar] [--reemplazar <redes>]  # YouTube, Facebook, Instagram y páginas tras el crítico (sin --publicar: solo el plan)
  python -m omega.cli publish-social <ref> [--publicar]  # carrusel + historia en IG/FB (sin --publicar: solo el plan)
  python -m omega.cli learnings                    # qué patrones funcionan (calibración acumulada)
  python -m omega.cli hypotheses # genera un prompt con la evidencia para pegar en Claude
  python -m omega.cli resolve-prediction <id> <outcome> [nota]  # cierra una predicción vencida
  python -m omega.cli backup     # zip fechado del moat (SQLite+voces+JSONs) -> copiar a nube/USB
  python -m omega.cli status     # estado de la base + predicciones vencidas sin resolver

Todos aceptan --canal <id> (canales/<id>.json: tokens, base, feeds y búsquedas de ese canal).
Sin --canal: networthy, como siempre. `youtube-auth --canal <id>` guarda el token de ese canal.
"""

from __future__ import annotations

import contextlib
import json
import sys
import time
from datetime import UTC, datetime

# Forzar UTF-8 en la consola de Windows (evita los caracteres '?'). Sin reconfigure (stdout
# redirigido a algo que no es TextIOWrapper) se sigue con la codificación que haya.
with contextlib.suppress(AttributeError):
    sys.stdout.reconfigure(encoding="utf-8")

from . import config, db
from .analyze import momentum
from .sources import rss


def _fmt(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%d %H:%M UTC")


def _theme_instrument_version() -> str:
    """Versión del instrumento que produce la señal 'theme' — el que mide la línea base de las
    predicciones de demanda ('momentum de presencia'). Vive aquí, en el dominio: el kernel no
    puede importar extractores (test de pureza), así que se la pasamos nosotros."""
    from .extractors.theme import ThemeExtractor

    return f"{ThemeExtractor.name}@{ThemeExtractor.version}"


def cmd_ingest() -> None:
    db.init()
    feeds = config.load_feeds()
    print(f"Ingesta de {len(feeds)} fuentes RSS...")
    items, errors = rss.fetch_all(feeds)
    inserted = db.upsert_items(items)
    print(
        f"\n{len(items)} items recibidos | {inserted} NUEVOS guardados | "
        f"{len(items) - inserted} duplicados ignorados"
    )
    if errors:
        print(f"{len(errors)} fuentes con error (ignoradas).")
    print(f"Total acumulado en la base: {db.count_total()}")


def cmd_trends() -> None:
    db.init()
    r = momentum.compute()
    print("=" * 64)
    print(f"REPORTE DE MOMENTUM  ({_fmt(r['now'])})")
    print(
        f"Ventana reciente: {config.RECENT_WINDOW_DAYS}d ({r['recent_docs']} docs) | "
        f"baseline previo: {config.PRIOR_WINDOW_DAYS}d ({r['prior_docs']} docs)"
    )
    print("=" * 64)
    if r["recent_docs"] < 5:
        print("\n[!] Pocos documentos. Corre 'ingest' a diario unos días para que el")
        print("    momentum tenga señal real. El sistema mejora cuanto más observa.")
    print("\n--- TEMAS EN ALZA (momentum = log2 del cambio de presencia) ---")
    if not r["rising"]:
        print("  (sin señal todavía)")
    for x in r["rising"]:
        print(
            f"  +{x['momentum']:>5}  {x['term']:<22} (docs: {x['prior_df']}->{x['recent_df']})"
        )
        print(f"            ej: {x['examples'][0][:70] if x['examples'] else ''}")
    print("\n--- TEMAS EN CAÍDA ---")
    if not r["declining"]:
        print("  (sin señal todavía)")
    for x in r["declining"]:
        print(
            f"  {x['momentum']:>6}  {x['term']:<22} (docs: {x['prior_df']}->{x['recent_df']})"
        )


def cmd_youtube() -> None:
    """Señal de DEMANDA REAL: qué videos de finanzas consiguen vistas y qué temas las mueven.

    A diferencia de 'trends' (presencia en artículos), esto usa las VISTAS reales de YouTube:
    el detector de temas serio. Necesita YOUTUBE_API_KEY en .env (cuota gratuita)."""
    from .analyze import demand
    from .sources import youtube

    query = " ".join(sys.argv[2:]).strip() or "stock market investing"
    print(
        f"YouTube — demanda real para: '{query}'  (últimos 30 días, orden por vistas)\n"
    )
    try:
        videos = youtube.fetch_recent(query, days=30, max_results=25)
    except youtube.YouTubeError as exc:
        print(f"Error de YouTube API: {exc}")
        print(
            "Revisa que YOUTUBE_API_KEY esté en .env y que la API esté habilitada en el proyecto."
        )
        return
    if not videos:
        print("Sin resultados para esa búsqueda.")
        return

    print("--- TOP VIDEOS POR VISTAS ---")
    for v in videos[:12]:
        print(f"  {v['views']:>12,}  {v['title'][:64]}")
        print(f"                {v['channel']}  |  {v['url']}")

    print("\n--- TEMAS QUE MUEVEN VISTAS (suma de vistas por término del título) ---")
    ranked = demand.theme_demand(videos)
    if not ranked:
        print("  (pocos títulos para agregar; sube max_results o prueba otra query)")
    for r in ranked[:15]:
        print(
            f"  {r['total_views']:>12,}  {r['term']:<24} "
            f"(en {r['videos']} videos, media {r['avg_views']:,})"
        )
    print(
        "\nEsto es DEMANDA (vistas reales), no volumen editorial. El detector de temas serio."
    )


def cmd_youtube_scan() -> None:
    """Sensor de DEMANDA del nicho: barre varias búsquedas, agrega vistas por tema y las CACHEA.

    A partir de aquí 'decide' pondera por demanda real (feature 'demand'), no solo por presencia
    en titulares. Corre esto como el 'ingest' de YouTube: cada cierto tiempo, no en cada decide."""
    from .analyze import demand
    from .sources import youtube

    db.init()
    queries = config.YOUTUBE_NICHE_QUERIES
    print(f"Escaneando demanda del nicho en YouTube ({len(queries)} búsquedas)...")
    for q in queries:
        print(f"  · {q}")
    try:
        rows, videos = demand.scan_nicho(queries, days=30, max_results=25)
    except youtube.YouTubeError as exc:
        print(f"\nError de YouTube API: {exc}")
        print("Revisa YOUTUBE_API_KEY en .env y que la API esté habilitada.")
        return

    scanned_at = int(time.time())
    db.clear_theme_demand()  # snapshot del presente: fuera los términos del basket anterior
    saved = db.upsert_theme_demand(rows, scanned_at)
    db.append_theme_demand_history(
        rows, scanned_at
    )  # acumula para el momentum de demanda
    db.replace_scanned_videos(
        videos, scanned_at
    )  # videos crudos para la adyacencia (related)
    print(
        f"\n{len(videos)} videos únicos analizados | {saved} temas con demanda cacheados."
    )
    print("\nTop temas por vistas reales (lo que 'decide' ahora premia):")
    for r in rows[:12]:
        print(f"  {r['total_views']:>12,}  {r['term']:<24} (en {r['videos']} videos)")
    print(
        "\nListo. Corre 'python -m omega.cli decide' para decidir ponderando esta demanda."
    )


def cmd_youtube_evergreen() -> None:
    """Sensor EVERGREEN: el catálogo que `youtube-scan` no puede ver.

    `youtube-scan` pide publishedAfter=30d, así que solo ve NOTICIA. Pero docs/VIRALIDAD.md §3.1
    midió que los 39 despegues del nicho tienen 133-352 días y siguen acumulando: cero son noticia.
    Es decir, el sistema era estructuralmente ciego a lo único que demostró funcionar — y la
    noticia es justo lo que peor le fue al canal (el FED hizo 10 espectadores).

    Pondera por vistas/DÍA, no por total: con catálogo antiguo el total premia la edad."""
    from .analyze import demand
    from .sources import youtube

    db.init()
    queries = config.YOUTUBE_NICHE_QUERIES
    print(
        f"Barrido EVERGREEN del nicho ({len(queries)} búsquedas, catálogo de >=90 días)"
    )
    print(
        "Filtros de VIRALIDAD.md §1: canales de 1.000-100.000 subs y likes/vista >=1%."
    )
    try:
        rows, videos = demand.scan_evergreen(queries, max_results=25)
    except youtube.YouTubeError as exc:
        print(f"\nError de YouTube API: {exc}")
        print("Revisa YOUTUBE_API_KEY en .env y que la API esté habilitada.")
        return

    scanned_at = int(time.time())
    saved = db.replace_theme_evergreen(rows, scanned_at)
    print(f"\n{len(videos)} videos evergreen únicos | {saved} temas cacheados.")
    if not videos:
        print("Sin resultados: o la cuota se agotó, o el guard de mercado filtró todo.")
        return

    print("\nTop temas por VISTAS/DÍA (catálogo que sigue vivo):")
    for r in rows[:12]:
        print(
            f"  {r['views_per_day']:>10,.0f}/día  {r['term']:<24} (en {r['videos']} videos)"
        )

    print("\nLos 8 evergreen más rápidos DE TU LIGA (el formato que aguanta meses):")
    for v in sorted(videos, key=lambda x: x.get("views_per_day", 0), reverse=True)[:8]:
        edad = (
            time.time() - datetime.fromisoformat(v["published_at"]).timestamp()
        ) / 86400
        like = v.get("likes", 0) / max(v.get("views", 1), 1)
        print(
            f"  {v['views_per_day']:>8,.0f}/día {int(edad):>4}d "
            f"{v.get('subs', 0):>7,} subs {like:>5.1%} like  {v['title'][:50]}"
        )
    print(
        "\n⚠ vistas/día es un PROMEDIO de toda la vida del video: no distingue 'explotó y murió'"
    )
    print(
        "  de 'acumula constante'. Repite el barrido en unos días y compara para saberlo."
    )


def cmd_outliers() -> None:
    """IDEAS PROBADAS: Shorts que hicieron >=10x los subs de su canal (1k-100k subs).

    `decide` da un término; esto da la idea concreta (tema + gancho) que ya batió a su canal.
    Se copia la IDEA, nunca el guion ni las imágenes. Guarda data/outliers.json para /producir."""
    from .analyze import demand
    from .sources import youtube

    queries = config.YOUTUBE_OUTLIER_QUERIES
    print(
        f"Buscando outliers ({len(queries)} búsquedas, ~{len(queries) * 200} de cuota)..."
    )
    try:
        rows = demand.scan_outliers(queries)
    except youtube.YouTubeError as exc:
        print(f"\nError de YouTube API: {exc}")
        return
    salida = config.DB_PATH.parent / "outliers.json"
    salida.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(rows)} outliers -> {salida}\n")
    for v in rows[:20]:
        like = v.get("likes", 0) / max(v.get("views", 1), 1)
        print(
            f"  {v['outlier']:>6.0f}x {v['views']:>11,} vistas {v['subs']:>7,} subs "
            f"{like:>5.1%}  {v['title'][:60]}  {v['url']}"
        )


def cmd_related() -> None:
    """ADYACENCIA (#1): qué OTROS temas ve la audiencia que ve un tema dado. El input de datos a
    la reflexión creativa: 'si ven X, también les interesa Y'. Adelantarse = servir esa adyacencia
    desatendida con un ángulo inesperado. Necesita un 'youtube-scan' previo (videos crudos)."""
    from .analyze import demand

    db.init()
    root = " ".join(sys.argv[2:]).strip()
    if not root:
        print('Uso: related <tema>   (ej: related "build wealth")')
        return
    videos = db.fetch_scanned_videos()
    if not videos:
        print("No hay videos escaneados. Corre 'youtube-scan' primero.")
        return
    rows = demand.related(root, videos)
    print(f"Temas ADYACENTES a '{root}' — lo que TAMBIÉN ve esa audiencia:\n")
    if not rows:
        print(
            "  (sin co-ocurrencias suficientes; usa un tema presente en el último escaneo)"
        )
        return
    for r in rows:
        print(
            f"  {r['views']:>12,}  {r['term']:<24} (juntos en {r['together']} videos)"
        )
    print("\nInput a la reflexión creativa: si ven el tema, también les interesa esto.")
    print(
        "Adelantarse = servir esta adyacencia DESATENDIDA con un ángulo inesperado (think)."
    )


def cmd_hypotheses() -> None:
    """Modo cero-coste: empaqueta la evidencia en un prompt para pegar en Claude.

    Cuando haya presupuesto, este mismo prompt se manda por API automáticamente.
    """
    db.init()
    r = momentum.compute()
    lines = [
        "Eres un estratega de contenido. Abajo hay temas en ALZA y en CAÍDA",
        "detectados observando noticias/foros (frecuencia de aparición, no opinión).",
        "Plataforma objetivo: YouTube (largo + Shorts como embudo).",
        "",
        "Genera EXACTAMENTE 3 propuestas de video. Para cada una indica:",
        "  1) Ángulo/tema y por qué AHORA (cita la evidencia de abajo).",
        "  2) Hook de los primeros 3 segundos.",
        "  3) Qué parte está RESPALDADA por la evidencia vs qué es HIPÓTESIS a validar.",
        "  4) Formato sugerido (largo +8min o Shorts) y por qué.",
        "",
        "=== EVIDENCIA: TEMAS EN ALZA ===",
    ]
    for x in r["rising"][:10]:
        lines.append(
            f"- '{x['term']}' (presencia {x['prior_df']}->{x['recent_df']}, "
            f"momentum {x['momentum']}). Ej: {x['examples'][0] if x['examples'] else ''}"
        )
    lines.append("\n=== EVIDENCIA: TEMAS EN CAÍDA (evitar / contrarian) ===")
    for x in r["declining"][:5]:
        lines.append(f"- '{x['term']}' (momentum {x['momentum']})")

    out = config.DATA_DIR / "hypotheses_prompt.txt"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n[Guardado en {out}]")
    print(
        ">> Pega este texto en Claude para obtener las 3 propuestas (cero coste de API)."
    )


def cmd_signals() -> None:
    """Corre todos los extractores-plugin sobre lo observado y guarda señales genéricas.

    datos (dominio) -> extractores (dominio) -> señales (kernel). El kernel solo ve
    pares (name, value) opacos.
    """
    from .extractors import load_extractors
    from .reasoning import signals as sigstore
    from .reasoning import store as kstore

    db.init()
    con = kstore.connect(str(config.DB_PATH))
    sigstore.init(con)
    extractors = load_extractors()
    print(f"Extractores cargados: {[e.name for e in extractors]}")

    with db.connect() as dc:
        rows = dc.execute("SELECT * FROM observed_content").fetchall()

    inserted = 0
    for r in rows:
        asset = {
            "external_id": r["external_id"],
            "title": r["title"],
            "summary": r["summary"],
            "source": r["source"],
        }
        for ext in extractors:
            try:
                sigs = ext.extract(asset)
            except Exception as exc:  # noqa: BLE001 — un extractor no debe tumbar el pipeline
                print(f"  [{ext.name}] error en un asset: {exc}")
                continue
            for s in sigs:
                inserted += sigstore.add_signal(
                    con,
                    domain="content",
                    asset_ref=r["external_id"],
                    source=r["source"],
                    observed_at=r["published_at"],
                    extractor=ext.name,
                    extractor_version=getattr(ext, "version", None),
                    **s,
                )

    print(f"\n{inserted} señales nuevas | total: {sigstore.count_total(con)}")
    print("Señales por tipo:")
    for row in sigstore.count_by_name(con, "content"):
        print(f"  {row['name']:<16} {row['n']}")
    con.close()


def cmd_decide() -> None:
    """Flujo completo: señales -> hipótesis (dominio) -> decisión explicable (kernel).

    datos reales -> Decision Record con razonamiento reconstruible. Sin API key.
    """
    from .analyze import hypothesis_engine
    from .reasoning import (
        decision_engine,
        decisions,
    )
    from .reasoning import (
        hypotheses as hyp,
    )
    from .reasoning import (
        opportunities as opp,
    )
    from .reasoning import (
        signals as sigstore,
    )
    from .reasoning import (
        store as kstore,
    )

    db.init()
    con = kstore.connect(str(config.DB_PATH))
    for mod in (kstore, sigstore, hyp, opp, decisions):
        mod.init(con)

    # idempotencia del demo: descartar candidatas previas para no duplicar
    con.execute(
        "UPDATE hypothesis SET status='discarded' WHERE status='candidate' AND domain='content'"
    )
    con.commit()

    if not sigstore.count_total(con):  # derived cache the state repo does not carry
        print(
            "Sin señales en la base (no viajan en omega.sql): regenerándolas con `signals`…"
        )
        cmd_signals()
    created = hypothesis_engine.generate(con, domain="content")
    print(f"Hypothesis Engine v0: {len(created)} hipótesis candidatas generadas.\n")

    result = decision_engine.decide(
        con,
        domain="content",
        weights=config.DECISION_WEIGHTS,
        abstain_threshold=config.ABSTAIN_THRESHOLD,
        horizon_days=config.PREDICTION_HORIZON_DAYS,
        instrument_version=_theme_instrument_version(),
    )

    print("=" * 64)
    print(decisions.render_explanation(decisions.explain(con, result["decision_id"])))
    print("=" * 64)
    con.close()


def cmd_think() -> None:
    """Pone al director creativo a PENSAR un sujeto. Con ANTHROPIC_API_KEY usa el LLM real;
    sin key, corre en modo $0 (export-prompt) y muestra qué pasos necesitarían un modelo."""
    from .creative import thinking
    from .llm import get_llm, make_think_fn
    from .reasoning import store as kstore

    subject = " ".join(sys.argv[2:]).strip() or "tiburones"
    llm = get_llm()
    print(f"LLM: {llm.name}\nSujeto: '{subject}'\n")

    con = kstore.connect(str(config.DB_PATH))
    session = thinking.ThinkingSession(con, think_fn=make_think_fn(llm, tier="smart"))
    r = session.run(subject)

    if r["executed_think_steps"] == 0:
        # Modo $0: el sistema no piensa solo, pero TÚ tienes Claude. Exporta el paquete a pegar.
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        pack_path = config.DATA_DIR / "think_pack.txt"
        lines = [
            f"# Paquete de pensamiento — sujeto: '{subject}'",
            "# Pega esto en tu Claude (claude.ai o Claude Code) y responde cada paso en orden.",
            "# Eso ES el pensamiento del sistema, hecho con tu cuenta, a coste $0.",
            "",
        ]
        for i, p in enumerate(session.pending, 1):
            lines.append(f"--- PASO {i} ---\n{p}\n")
        pack_path.write_text("\n".join(lines), encoding="utf-8")
        # plantilla para devolver el resultado al sistema (puente de vuelta)
        import json

        tpl = {
            "subject": subject,
            "production_ref": "<id-unico-del-video>",
            "decision_type": "angle",
            "angle": "<pega aquí el ángulo elegido que te dio Claude>",
            "pattern_tags": ["curiosity_gap", "novel_combination", "pattern_break"],
        }
        (config.DATA_DIR / "think_result.template.json").write_text(
            json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            "Modo $0 (sin API key): el sistema NO puede pensar solo — pero tu Claude sí."
        )
        print(f"Paquete listo para pegar guardado en: {pack_path}\n")
        for i, p in enumerate(session.pending, 1):
            print(f"[PASO {i}] {p}\n")
        print(
            "Cuando Claude responda: copia data/think_result.template.json a "
            "data/think_result.json, rellénalo y corre 'record-think'."
        )
    else:
        print(
            f"Pensó en {r['executed_think_steps']} pasos. Mejor ángulo:\n  {r['best']}\n"
        )
        print("Traza:")
        for t in r["trace"]:
            if t.get("status") == "done" and t["kind"] != "diverge" and t.get("output"):
                print(f"  [{t['kind']}] {t['output'][:200]}")
    con.close()


def cmd_combine() -> None:
    """Operador de divergencia: k encuadres distintos de un sujeto, rankeados por novedad."""
    from .creative import combinator
    from .reasoning import store as kstore

    subject = " ".join(sys.argv[2:]).strip() or "historia romana"
    con = kstore.connect(str(config.DB_PATH))
    combinator.init(con)
    combos = combinator.generate(con, subject, k=6)
    print(f"Divergencia sobre: '{subject}'  (k encuadres distintos, no el obvio)\n")
    for c in combos:
        flag = "  (encuadre por defecto)" if c["is_default"] else ""
        print(f"  novedad {c['novelty']:<5}  {c['statement']}{flag}")
    print("\nLa novedad decae con el uso: el sistema busca lo que nunca se combinó.")
    con.close()


def cmd_patterns() -> None:
    """Muestra el Creative Knowledge Base: el vocabulario controlado de patrones de craft."""
    from .creative import patterns
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    patterns.init(con)
    new = patterns.seed(con)
    rows = patterns.list_patterns(con)
    print(f"Creative Knowledge Base — {len(rows)} patrones ({new} nuevos)\n")
    current = None
    for r in rows:
        if r["category"] != current:
            current = r["category"]
            print(f"[{current}]")
        print(f"  {r['tag']:<18} {r['description']}")
    print("\nToda decisión creativa debe justificarse con estos tags (no texto libre).")
    print("Su tasa de éxito real se calibra con resultados publicados.")
    con.close()


def cmd_record_think() -> None:
    """Puente de vuelta: registra en el sistema el resultado que pensó tu Claude (a mano, $0).

    Lee data/think_result.json (o el archivo pasado como argumento) y guarda la decisión creativa
    justificada con tags del CKB. Así el sistema acumula conocimiento aunque el pensar sea manual.
    """
    import json
    from pathlib import Path

    from .creative import decisions, patterns
    from .reasoning import store as kstore

    path = (
        Path(sys.argv[2])
        if len(sys.argv) > 2
        else (config.DATA_DIR / "think_result.json")
    )
    if not path.exists():
        print(
            f"No existe {path}. Corre 'think <sujeto>', copia la plantilla "
            "data/think_result.template.json a data/think_result.json y rellénala."
        )
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    angle = (data.get("angle") or "").strip()
    tags = data.get("pattern_tags") or []
    ref = data.get("production_ref") or f"manual-{int(time.time())}"
    if not angle or "<" in angle or not tags:
        print(
            "Faltan 'angle' o 'pattern_tags' (o quedó el placeholder). Rellena el JSON primero."
        )
        return

    con = kstore.connect(str(config.DB_PATH))
    for mod in (patterns, decisions):
        mod.init(con)
    patterns.seed(con)
    try:
        decisions.record_decision(
            con,
            production_ref=ref,
            decision_type=data.get("decision_type", "angle"),
            choice=angle,
            pattern_tags=tags,
        )
    except ValueError as exc:
        print(f"Rechazado: {exc}")
        print("Tags válidos del CKB:", ", ".join(sorted(patterns.vocabulary(con))))
        con.close()
        return
    print(f"Registrado. produccion='{ref}', tags={tags}")
    print(f"  Ángulo: {angle[:120]}")
    print("\nCuando publiques el video, mide su rendimiento y corre:")
    print(f"  python -m omega.cli record-outcome {ref} <0..1>")
    con.close()


def cmd_record_dna() -> None:
    """Registra el ADN de producción de un video (el 'cómo se hizo'), ANTES de publicar. Así el
    primer video ya entra instrumentado al dataset — no se pierde la señal por bloque."""
    import json
    from pathlib import Path

    from .creative import production_dna
    from .reasoning import store as kstore

    path = (
        Path(sys.argv[2])
        if len(sys.argv) > 2
        else (config.DATA_DIR / "production_dna.json")
    )
    if not path.exists():
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tpl = {
            "production_ref": "<id-del-video>",
            "hook_type": "story|question|contrarian|stat|shock",
            "story_type": "personal|character|case_study|none",
            "cta_type": "session|subscribe|comment|none",
            "length_s": 450,
            "renderer_version": "v1-canvas|v2-hyperframes",
            "blocks": [
                {"block": "hook", "technique": "two_men_story", "length_s": 35},
                {"block": "proof", "technique": "compound_curve", "length_s": 135},
            ],
        }
        (config.DATA_DIR / "production_dna.template.json").write_text(
            json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"No existe {path}. Plantilla escrita en production_dna.template.json — "
            "rellénala, renómbrala a production_dna.json y reintenta."
        )
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    production_dna.record_dna(
        con,
        production_ref=data["production_ref"],
        blocks=data.get("blocks", []),
        hook_type=data.get("hook_type"),
        story_type=data.get("story_type"),
        cta_type=data.get("cta_type"),
        length_s=data.get("length_s"),
        renderer_version=data.get("renderer_version"),
        serie=data.get("serie"),
        episodio=data.get("episodio"),
        parte=data.get("parte"),
    )
    print(
        f"ADN registrado: {data['production_ref']} — {len(data.get('blocks', []))} bloques "
        f"(hook={data.get('hook_type')}, story={data.get('story_type')}, cta={data.get('cta_type')}, "
        f"renderer={data.get('renderer_version')})."
    )
    if not data.get("renderer_version"):
        print(
            "  ⚠ Sin renderer_version: este video no se podrá separar por motor (v1 vs v2 no son "
            "comparables). Añádelo al JSON y vuelve a registrar."
        )
    print("Tras publicar y medir: record-analytics + record-outcome, y luego 'dna'.")
    con.close()


def cmd_record_analytics() -> None:
    """Registra las analíticas MEDIDAS tras publicar (CTR/AVD/retención/fuente). El 'qué pasó'."""
    import json
    from pathlib import Path

    from .creative import production_dna
    from .reasoning import store as kstore

    path = (
        Path(sys.argv[2])
        if len(sys.argv) > 2
        else (config.DATA_DIR / "production_analytics.json")
    )
    if not path.exists():
        print(
            f"No existe {path}. Crea un JSON con: production_ref, ctr, avd_pct, retention_avg, "
            "traffic_source, retention_by_block."
        )
        return
    d = json.loads(path.read_text(encoding="utf-8"))
    if not d.get("production_ref") or str(d["production_ref"]).startswith("<"):
        print(f"Rechazado: falta 'production_ref' en {path} (o quedó el placeholder).")
        return
    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    try:
        production_dna.record_analytics(
            con,
            production_ref=d["production_ref"],
            ctr=d.get("ctr"),
            avd_pct=d.get("avd_pct"),
            retention_avg=d.get("retention_avg"),
            views=d.get("views"),
            traffic_source=d.get("traffic_source"),
            retention_by_block=d.get("retention_by_block"),
        )
    except ValueError as exc:
        print(f"Rechazado: {exc}")
        con.close()
        return
    print(f"Analíticas registradas: {d['production_ref']}.")
    con.close()


def cmd_record_cost() -> None:
    """Registra el COSTE de producir un video (horas + $ IA + tiempo a publicar). Lee
    data/production_cost.json. Habilita 'rendimiento por hora de trabajo' en 'dna'."""
    import json
    from pathlib import Path

    from .creative import production_dna
    from .reasoning import store as kstore

    path = (
        Path(sys.argv[2])
        if len(sys.argv) > 2
        else (config.DATA_DIR / "production_cost.json")
    )
    if not path.exists():
        print(
            f"No existe {path}. Crea un JSON con: production_ref, research_hours, script_hours, "
            "edit_hours, ai_cost_usd, time_to_publish_h."
        )
        return
    d = json.loads(path.read_text(encoding="utf-8"))
    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    production_dna.record_cost(
        con,
        production_ref=d["production_ref"],
        research_hours=d.get("research_hours"),
        script_hours=d.get("script_hours"),
        edit_hours=d.get("edit_hours"),
        ai_cost_usd=d.get("ai_cost_usd"),
        time_to_publish_h=d.get("time_to_publish_h"),
    )
    print(f"Coste registrado: {d['production_ref']}.")
    con.close()


def _critico_ok(d: dict, ref: str) -> bool:
    """Gate before anything goes live: the critic must have passed the exact MP4 in publish_<ref>.json."""
    from pathlib import Path

    from . import publish

    video = Path(d.get("video_path", ""))
    motivo = (
        publish.exigir_critico(ref, video)
        if video.is_file()
        else f"'video_path' no existe: {video}"
    )
    if motivo:
        print(f"Rechazado: {motivo}")
    return not motivo


def cmd_publish() -> None:
    """Sube un Short ya renderizado a YouTube (privado por defecto). Lee data/publish_<ref>.json."""
    import json
    import time
    from pathlib import Path

    from . import publish

    args = [a for a in sys.argv if not a.startswith("--")]
    if len(args) < 3:
        print("Uso: python -m omega.cli publish <ref> [file] [--forzar]")
        return
    ref = args[2]
    path = Path(args[3]) if len(args) > 3 else (config.DATA_DIR / f"publish_{ref}.json")
    if not path.exists():
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tpl = {
            "production_ref": ref,
            "video_path": "<ruta-al-mp4-exportado>",
            "title": "<titulo, <=100 chars>",
            "description": "<descripcion, <=5000 chars>",
            "tags": [],
            "category_id": "27",
            "privacy_status": "private",
            "made_for_kids": False,
        }
        tpl_path = config.DATA_DIR / f"publish_{ref}.template.json"
        tpl_path.write_text(
            json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"No existe {path}. Plantilla escrita en {tpl_path.name} — "
            f"rellénala, renómbrala a publish_{ref}.json y reintenta."
        )
        return

    d = json.loads(path.read_text(encoding="utf-8"))
    title = str(d.get("title", ""))
    description = str(d.get("description", ""))
    video_path = Path(d.get("video_path", ""))
    if not title or title.startswith("<"):
        print(f"Rechazado: falta 'title' en {path} (o quedó el placeholder).")
        return
    if not description or description.startswith("<"):
        print(f"Rechazado: falta 'description' en {path} (o quedó el placeholder).")
        return
    if not video_path.exists():
        print(f"Rechazado: 'video_path' no existe: {video_path}")
        return
    if d.get("privacy_status", "private") != "private" and not _critico_ok(d, ref):
        return
    if _ya_publicado(d.get("production_ref", ref), "youtube"):
        return

    try:
        result = publish.upload_video(
            video_path,
            title,
            description,
            tags=d.get("tags"),
            category_id=d.get("category_id", "27"),
            privacy_status=d.get("privacy_status", "private"),
            made_for_kids=d.get("made_for_kids", False),
        )
    except publish.PublishError as exc:
        print(f"Rechazado: {exc}")
        return

    print(
        f"Subido: {result['url']}  (video_id={result['video_id']}, "
        f"privacy={d.get('privacy_status', 'private')})"
    )
    d["video_id"] = result[
        "video_id"
    ]  # lo necesita `programar` para aprobar sin re-subir
    d.setdefault("subido", {})["youtube"] = publish.sha256_de(video_path)
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    _registrar_video(d.get("production_ref", ref), result["video_id"])
    log_path = config.DATA_DIR / "publish_log.jsonl"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "production_ref": d.get("production_ref", ref),
                    "video_id": result["video_id"],
                    "timestamp": int(time.time()),
                    "privacy_status": d.get("privacy_status", "private"),
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    print("Siguiente paso: python -m omega.cli record-dna")


def _load_publish_json(ref: str) -> dict:
    """Lee data/publish_<ref>.json (el mismo archivo que ya rellena el flujo de YouTube) y
    valida los campos comunes. Usado por publish-fb y publish-ig para no duplicar el título/
    descripción/ruta del video."""
    import json
    from pathlib import Path

    path = config.DATA_DIR / f"publish_{ref}.json"
    if not path.exists():
        print(
            f"No existe {path}. Corré primero 'python -m omega.cli publish {ref}' "
            "(aunque sea para generar la plantilla) y rellenala."
        )
        return {}
    d = json.loads(path.read_text(encoding="utf-8"))
    title = str(d.get("title", ""))
    description = str(d.get("description", ""))
    video_path = Path(d.get("video_path", ""))
    if not title or title.startswith("<"):
        print(f"Rechazado: falta 'title' en {path} (o quedó el placeholder).")
        return {}
    if not description or description.startswith("<"):
        print(f"Rechazado: falta 'description' en {path} (o quedó el placeholder).")
        return {}
    if not video_path.exists():
        print(f"Rechazado: 'video_path' no existe: {video_path}")
        return {}
    return d


def _log_publish(platform: str, ref: str, result: dict, live: bool) -> None:
    import json

    log_path = config.DATA_DIR / "publish_log.jsonl"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "production_ref": ref,
                    "platform": platform,
                    "timestamp": int(time.time()),
                    "live": live,
                    **result,
                },
                ensure_ascii=False,
            )
            + "\n"
        )


def cmd_meta_auth() -> None:
    """Setup de una sola vez: autoriza la app de Meta contra tu Página/Instagram y guarda el token."""
    from . import publish_meta

    try:
        publish_meta._authorize()
    except publish_meta.PublishError as exc:
        print(f"Rechazado: {exc}")


def cmd_publish_fb() -> None:
    """Sube un Short a la Página de Facebook (borrador por defecto; --publicar lo deja público)."""
    from pathlib import Path

    from . import publish_meta

    if len(sys.argv) < 3:
        print("Uso: python -m omega.cli publish-fb <ref> [--publicar]")
        return
    ref = sys.argv[2]
    d = _load_publish_json(ref)
    if not d:
        return
    from datetime import datetime

    # --programar: misma hora que el publishAt de YouTube; cuenta como publicado (sale solo)
    programar = (
        int(datetime.fromisoformat(d["publish_at"]).timestamp())
        if "--programar" in sys.argv and d.get("publish_at")
        else None
    )
    if "--programar" in sys.argv and not programar:
        print(
            "Rechazado: publish_<ref>.json no tiene publish_at (programa YouTube primero)"
        )
        return
    live = "--publicar" in sys.argv or bool(programar)
    ref = d.get("production_ref", ref)
    if live and not _critico_ok(d, ref):
        return
    if live and _ya_publicado(
        ref, "facebook"
    ):  # un borrador es invisible: solo cuenta lo público
        return

    try:
        result = publish_meta.upload_facebook_reel(
            Path(d["video_path"]),
            d["title"],
            d["description"],
            published=live,
            programar=programar,
        )
    except publish_meta.PublishError as exc:
        print(f"Rechazado: {exc}")
        return

    estado = (
        f"PROGRAMADO {d['publish_at']}"
        if programar
        else "PÚBLICO"
        if live
        else "borrador, sin publicar"
    )
    print(f"Subido a Facebook: {result['url']}  ({estado})")
    _log_publish("facebook", ref, result, live)
    if live:
        _registrar_publicacion(ref, "facebook", result)
        _anotar_subida(ref, "facebook", d["video_path"])


def cmd_publish_ig() -> None:
    """Sube un Short como Reel de Instagram (solo contenedor por defecto; --publicar lo publica)."""
    from pathlib import Path

    from . import publish_meta

    if len(sys.argv) < 3:
        print("Uso: python -m omega.cli publish-ig <ref> [--publicar] [--trial]")
        return
    ref = sys.argv[2]
    d = _load_publish_json(ref)
    if not d:
        return
    caption = str(d.get("ig_caption") or publish_meta.caption_ig(d["description"]))
    live = "--publicar" in sys.argv
    # Trial Reel: non-followers only, auto-shared to followers if it performs well (SS_PERFORMANCE)
    trial = "SS_PERFORMANCE" if "--trial" in sys.argv else None
    ref = d.get("production_ref", ref)
    if live and not _critico_ok(d, ref):
        return
    if live and _ya_publicado(ref, "instagram"):
        return

    try:
        result = publish_meta.upload_instagram_reel(
            Path(d["video_path"]), caption, publish=live, trial=trial
        )
    except publish_meta.PublishError as exc:
        print(f"Rechazado: {exc}")
        return

    if live:
        print(
            f"Publicado en Instagram: {result['url']}"
            + (" (Trial Reel)" if trial else "")
        )
        _registrar_publicacion(ref, "instagram", {**result, "trial": trial})
        _anotar_subida(ref, "instagram", d["video_path"])
    else:
        print(
            f"Subido a Instagram, {result['status']} (contenedor {result['container_id']}). "
            "Corré con --publicar para hacerlo público."
        )
    _log_publish("instagram", ref, result, live)


def cmd_dna() -> None:
    """Muestra el dataset de ADN de producción + calibración por dimensión (con guard de rigor)."""
    from .creative import decisions, production_dna
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    for mod in (production_dna, decisions):
        mod.init(con)
    rows = production_dna.list_dna(con)
    print(f"Dataset de ADN de producción: {len(rows)} videos instrumentados\n")
    for r in rows:
        print(f"  {r['production_ref']}")
        print(
            f"    hook={r['hook_type']} | story={r['story_type']} | cta={r['cta_type']} | "
            f"{r['block_count']} bloques | {r['length_s']}s | renderer={r['renderer_version'] or '¿?'}"
        )

    print("\n--- Calibración por dimensión (solo con resultado medido) ---")
    any_data = False
    for dim in ("hook_type", "story_type", "cta_type", "renderer_version"):
        cal = production_dna.dna_calibration(con, dim)
        if not cal:
            continue
        any_data = True
        print(f"\n  [{dim}]")
        for c in cal:
            flag = "  ⚠ PROVISIONAL (n bajo, posible ruido)" if c["provisional"] else ""
            if c["mixed_renderer"]:
                flag += "  ⚠ MEZCLA v1+v2 (no comparable)"
            print(f"    {c['value']:<16} {c['success_rate']:.0%}  (n={c['n']}){flag}")
    if not any_data:
        print("  (aún sin resultados medidos: registra outcomes y vuelve)")

    eff = production_dna.efficiency(con)
    if eff:
        print("\n--- Rendimiento por esfuerzo (éxito por hora de trabajo, CRUDO) ---")
        for e in eff:
            sph = (
                f"{e['success_per_hour']}"
                if e["success_per_hour"] is not None
                else "s/h?"
            )
            print(
                f"    {e['production_ref']:<42} {e['success']:.2f} éxito / {e['total_hours']}h = {sph}"
            )

    print(
        "\n[!] La gráfica dice DÓNDE, no POR QUÉ. Con pocos videos cada dimensión co-varía con"
    )
    print(
        "    b-roll/voz/música (confounding). Aísla la variable (experiments) antes de concluir."
    )
    print(
        f"    Hito: 10 videos instrumentados antes de tratar un patrón como hipótesis. Vas por {len(rows)}."
    )
    con.close()


def cmd_record_outcome() -> None:
    """Tras publicar: registra el resultado MEDIDO (0..1) de una producción. Alimenta la calibración."""
    from .creative import decisions, patterns
    from .reasoning import store as kstore

    if len(sys.argv) < 4:
        print("Uso: record-outcome <production_ref> <success 0..1>")
        return
    ref = sys.argv[2]
    try:
        success = float(sys.argv[3])
    except ValueError:
        print(
            f"Rechazado: '{sys.argv[3]}' no es un número. success va en [0,1] (ej. 0.35)."
        )
        return
    con = kstore.connect(str(config.DB_PATH))
    for mod in (patterns, decisions):
        mod.init(con)
    try:
        decisions.record_outcome(con, ref, success)
    except ValueError as exc:
        print(f"Rechazado: {exc}")
        con.close()
        return
    print(
        f"Resultado registrado: {ref} -> {success}. Corre 'learnings' para ver la calibración."
    )
    con.close()


def _asegurar_adn(con, ref: str) -> None:
    """Records video-v2/<ref>/adn.json if the DNA row is missing: the manual `record-dna` step got
    skipped (housing-turn), and without length_s the Meta retention cannot be computed."""
    import json

    from .creative import production_dna

    path = config.ROOT / "video-v2" / ref / "adn.json"
    if production_dna.fetch_dna(con, ref) is not None or not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    production_dna.record_dna(
        con,
        production_ref=ref,
        blocks=data.get("blocks", []),
        hook_type=data.get("hook_type"),
        story_type=data.get("story_type"),
        cta_type=data.get("cta_type"),
        length_s=data.get("length_s"),
        renderer_version=data.get("renderer_version"),
        serie=data.get("serie"),
        episodio=data.get("episodio"),
        parte=data.get("parte"),
    )


def _repuntuar(con, ref: str) -> tuple[float, dict] | None:
    """Recalcula y guarda el outcome. Sin muestra suficiente borra el anterior: es derivado de las
    analíticas y dejarlo enseñaría un número que ya no es válido."""
    from .creative import decisions, scoring

    _asegurar_adn(con, ref)
    try:
        score, partes = scoring.desde_analytics(con, ref)
    except scoring.MuestraInsuficiente:
        con.execute("DELETE FROM production_outcome WHERE production_ref=?", (ref,))
        con.commit()
        return None
    decisions.record_outcome(
        con, ref, score, score_version=scoring.SCORE_VERSION, score_parts=partes
    )
    return score, partes


def cmd_rescore() -> None:
    """Recalcula el éxito de TODOS los videos con la fórmula actual, leyendo sus analíticas.

    El `success` se tecleaba a mano con una regla que vivía en los docs. Eso significaba que la
    definición de éxito podía cambiar sin que el dataset se enterara. Ahora sale del código, queda
    sellada con su versión y se puede volver a calcular entera cuando la fórmula cambie."""
    from .creative import decisions, patterns, production_dna, scoring
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    for mod in (patterns, decisions, production_dna):
        mod.init(con)

    refs = [
        r["production_ref"]
        for r in con.execute(
            "SELECT production_ref FROM production_analytics UNION "
            "SELECT production_ref FROM production_social ORDER BY production_ref"
        )
    ]
    if not refs:
        print("No hay analíticas registradas. Corre antes 'record-analytics'.")
        con.close()
        return

    print(
        f"Fórmula: {scoring.SCORE_VERSION}  "
        f"({scoring.PESO_RETENCION:.0%} retención/{scoring.UMBRAL_RETENCION:.0%} + "
        f"{scoring.PESO_ALCANCE:.0%} alcance/{scoring.ALCANCE_REF})\n"
    )
    seco = "--dry-run" in sys.argv
    for ref in refs:
        if not seco:
            _asegurar_adn(con, ref)
        antes = con.execute(
            "SELECT success, score_version FROM production_outcome WHERE production_ref=?",
            (ref,),
        ).fetchone()
        try:
            nuevo, partes = scoring.desde_analytics(con, ref)
        except scoring.MuestraInsuficiente as exc:
            print(f"  {exc}: sin score")
            if not seco:
                _repuntuar(con, ref)
            continue
        except ValueError as exc:
            print(f"  {ref}: {exc}")
            continue
        viejo = (
            f"{antes['success']:.3f} ({antes['score_version'] or 'v1-alcance'})"
            if antes
            else "—"
        )
        marca = " ⚠ parcial" if partes.get("parcial") else ""
        print(
            f"  {ref}\n      {viejo}  ->  {nuevo:.3f} ({scoring.SCORE_VERSION}){marca}"
        )
        if not seco:
            decisions.record_outcome(
                con, ref, nuevo, score_version=scoring.SCORE_VERSION, score_parts=partes
            )
    if seco:
        print("\n(--dry-run: no se ha escrito nada)")
    else:
        print(
            f"\n{len(refs)} outcomes recalculados y sellados. 'learnings' y 'dna' ya usan el nuevo."
        )
    con.close()


def cmd_learnings() -> None:
    """El moat visible: qué patrones de craft funcionan según resultados REALES (no opinión)."""
    from .creative import decisions, patterns
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    for mod in (patterns, decisions):
        mod.init(con)
    cal = decisions.pattern_calibration(con)
    if not cal:
        print(
            "Aún no hay aprendizaje calibrado. Registra decisiones (record-think) y, tras "
            "publicar, resultados (record-outcome). Con suficientes datos aparecerán aquí."
        )
    else:
        print(
            "Aprendizaje creativo (patrón -> tasa de éxito real, nº de producciones):\n"
        )
        for c in cal:
            print(f"  {c['pattern']:<18} {c['success_rate']:.0%}   (n={c['n']})")
    _informe_seguidores(con)
    con.close()


def _informe_seguidores(con) -> None:
    """Follow engine report: subs per 1,000 YouTube views and comments per video, by group."""
    from .creative import production_dna

    production_dna.init(con)
    filas = production_dna.follow_report(con)
    if not filas:
        return
    print(
        "\nSeguidores (subs por 1.000 vistas de YouTube · comentarios YT+FB+IG por vídeo; PROVISIONAL n<10):"
    )
    for r in filas:
        spm = "-" if r["subs_per_1000"] is None else f"{r['subs_per_1000']:.2f}"
        print(
            f"  {r['dimension']:<7} {r['grupo']:<20} n={r['n']:<3} {r['views']:>6} vistas  "
            f"{r['subs']:>3} subs  {spm:>5}/1000  {r['comentarios_por_video']:.2f} com/vídeo "
            f"(YT medidos {r['yt_comentarios_medidos']}/{r['n']})"
        )


def cmd_status() -> None:
    from .reasoning import store as kstore

    db.init()
    print(f"Base de conocimiento: {db.count_total()} documentos observados")
    print(f"DB: {config.DB_PATH}")

    # Deuda epistémica visible: predicciones cuya fecha de verificación llegó y nadie resolvió.
    # Sin esto, 'decide' acumula predicciones que jamás se comprueban (el fallo nº1 del kernel)
    # y la calibración ("¿cuando decimos 70% acertamos 70%?") es inevaluable.
    con = kstore.connect(str(config.DB_PATH))
    kstore.init(con)
    due = kstore.due_predictions(con)
    if due:
        print(
            f"\n⚠ {len(due)} predicción(es) VENCIDAS sin resolver (deuda epistémica):"
        )
        for p in due:
            print(f"  #{p['id']}  {p['statement'][:70]}")
            print(
                f"        vencía {_fmt(p['expected_verification_at'])} | criterio: {p['refutation_criterion'][:60]}"
            )
        print(
            "Resuélvelas: python -m omega.cli resolve-prediction <id> <confirmed|refuted|inconclusive> [nota]"
        )
    else:
        print("Sin predicciones vencidas pendientes.")
    con.close()


def cmd_resolve_prediction() -> None:
    """Cierra el ciclo epistémico: resuelve una predicción vencida contra la realidad observada.
    Resolver NO actualiza la creencia (No Silent Learning): eso es un paso explícito aparte."""
    from .reasoning import store as kstore

    if len(sys.argv) < 4:
        print("Uso: resolve-prediction <id> <confirmed|refuted|inconclusive> [nota]")
        print("Las pendientes salen en 'status'.")
        return
    try:
        pid = int(sys.argv[2])
    except ValueError:
        print(f"Rechazado: '{sys.argv[2]}' no es un id numérico de predicción.")
        return
    outcome = sys.argv[3]
    rest = list(sys.argv[4:])
    # --force: cerrar aunque el instrumento haya cambiado (queda escrito en la nota).
    force = "--force" in rest
    if force:
        rest.remove("--force")
    note = " ".join(rest).strip()
    con = kstore.connect(str(config.DB_PATH))
    kstore.init(con)
    try:
        kstore.resolve_prediction(
            con,
            pid,
            outcome=outcome,
            note=note,
            current_instrument_version=_theme_instrument_version(),
            force=force,
        )
    except ValueError as exc:
        print(f"Rechazado: {exc}")
        con.close()
        return
    print(f"Predicción #{pid} -> {outcome}. La calibración del kernel acumula.")
    cal = kstore.calibration(con)
    if cal:
        print("Calibración (confianza declarada vs acierto real):")
        for b in cal:
            print(f"  banda {b['band']:.1f}: {b['actual_rate']:.0%} real (n={b['n']})")
    con.close()


def cmd_backup() -> None:
    """Backup del MOAT (SQLite consistente + voces + JSONs) en un zip fechado. El dataset es el
    activo del proyecto y vive gitignored en un solo disco: sin esto, un fallo de disco lo borra."""
    out = db.backup_snapshot()
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"Backup creado: {out}  ({size_mb:.1f} MB)")
    print(
        "⚠ Está en el MISMO disco: cópialo a nube/USB. Un backup local solo protege de borrados."
    )


def _registrar_video(
    ref: str,
    video_id: str,
    publish_at: str | None = None,
    plataforma: str = "youtube",
    trial: str | None = None,
) -> None:
    """El video_id va a la BASE (viaja al repo de estado), no solo a data/publish_<ref>.json: una
    sesión nueva en la nube tiene que poder aprobar y medir un video que subió otra sesión."""
    from .creative import production_dna
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    production_dna.record_video(
        con, ref, video_id, platform=plataforma, publish_at=publish_at, trial=trial
    )
    con.close()


def _video_id(ref: str, plataforma: str = "youtube") -> str | None:
    from .creative import production_dna
    from .reasoning import store as kstore

    if not config.DB_PATH.exists():
        return None
    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    vid = production_dna.video_de(con, ref, plataforma)
    con.close()
    return vid


def _ya_publicado(ref: str, plataforma: str) -> bool:
    """Un reintento no puede duplicar: si la base ya tiene ese ref en esa red, no se sube otra vez.
    shortcut: si la subida termina pero falla el registro, el siguiente reintento sí duplica (no hay
    estado 'subiendo'); `subir_borrador` avisa con el `vincular` a mano. Ampliar si se ve en real."""
    vid = _video_id(ref, plataforma)
    if vid and "--forzar" not in sys.argv:
        print(
            f"Ya subido a {plataforma}: {vid}. No subo otra vez (--forzar si lo borraste a mano)."
        )
        return True
    return False


def _registrar_publicacion(ref: str, plataforma: str, result: dict) -> None:
    rid = result.get("media_id") or result.get("post_id") or result.get("video_id")
    if rid:
        _registrar_video(
            ref, str(rid), plataforma=plataforma, trial=result.get("trial")
        )
    else:
        print(
            f"⚠ {plataforma} no devolvió id: no quedó en la base, un reintento podría duplicar"
        )


def _anotar_subida(ref: str, plataforma: str, video_path: str) -> None:
    """Fingerprint of the MP4 each network received, so a later re-render cannot pass as already uploaded.
    shortcut: lives in data/publish_<ref>.json, not in the DB; a cloud session without that file sees no
    fingerprint and cannot detect a replacement. Move it to production_video if that ever happens."""
    import json
    from pathlib import Path

    from . import publish

    path = config.DATA_DIR / f"publish_{ref}.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    d.setdefault("subido", {})[plataforma] = publish.sha256_de(Path(video_path))
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def estado_red(d: dict, vid: str | None, red: str, sha: str) -> str:
    """falta | al dia | sin huella | reemplazado: has this network got THIS mp4?"""
    if not vid:
        return "falta"
    huella = (d.get("subido") or {}).get(red)
    return "sin huella" if not huella else "al dia" if huella == sha else "reemplazado"


def _correr(fn, ref: str, *args: str) -> None:
    """The publish commands read sys.argv: reuse them as they are, with their gates and idempotence."""
    antes = sys.argv
    sys.argv = ["omega.cli", fn.__name__, ref, *args]
    try:
        fn()
    finally:
        sys.argv = antes


def cmd_publicar() -> None:
    """Every network for one Short, after the critic passed. Without --publicar sends nothing: shows the plan.
    --publicar goes LIVE: the project rule requires the user's explicit confirmation in the chat first.
      publicar <ref> [--publicar] [--ahora] [--hora HH:MM] [--dias N] [--reemplazar youtube,facebook,instagram]
    A network holding an older render stops everything unless named in --reemplazar: this never deletes
    the old upload (done by hand), and replacing without deleting leaves both online."""
    import json
    from pathlib import Path

    from . import publish, publish_meta

    if len(sys.argv) < 3:
        raise SystemExit(cmd_publicar.__doc__)
    ref = sys.argv[2]
    d = _load_publish_json(ref)
    if not d:
        raise SystemExit(1)
    video = Path(d["video_path"])
    sha = publish.sha256_de(video)
    reemplazar = (
        set(sys.argv[sys.argv.index("--reemplazar") + 1].split(","))
        if "--reemplazar" in sys.argv
        else set()
    )
    estado = {
        red: estado_red(d, _video_id(ref, red), red, sha)
        for red in ("youtube", "facebook", "instagram")
    }
    motivo = publish.exigir_critico(ref, video)
    print(f"{ref} · crítico: {motivo or 'aprobado'}")
    for red, e in estado.items():
        print(f"  {red}: {e} {_video_id(ref, red) or ''}")
    serie = _plan_serie(ref, d)
    if "--publicar" not in sys.argv:
        print(
            "Plan: no se envió nada (--publicar, con confirmación en el chat). Instagram no programa: sale al momento."
        )
        return
    if motivo:
        raise SystemExit(f"✗ {motivo}")
    viejas = [
        r for r, e in estado.items() if e == "reemplazado" and r not in reemplazar
    ]
    if viejas:
        raise SystemExit(
            f"✗ {', '.join(viejas)} tiene(n) un render anterior. Bórralo a mano y corre: "
            f"python -m omega.cli publicar {ref} --publicar --reemplazar {','.join(viejas)}"
        )

    def subir(red: str) -> bool:
        return estado[red] == "falta" or red in reemplazar

    def forzar(red: str) -> list[str]:
        return ["--forzar"] if red in reemplazar else []

    if subir("youtube"):
        ruta = config.DATA_DIR / f"publish_{ref}.json"
        fresco = json.loads(ruta.read_text(encoding="utf-8"))
        # always up private first: the schedule below is what opens it
        fresco["privacy_status"] = "private"
        fresco.pop("publish_at", None)
        if serie and serie["vid_otra"]:  # Part 2 goes up already linking Part 1
            fresco["description"] = serie["mod"].enlazar(
                fresco["description"], serie["sr"], serie["vid_otra"]
            )
        ruta.write_text(
            json.dumps(fresco, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _correr(cmd_publish, ref, "--forzar")
    d = _load_publish_json(ref)
    # cmd_publish reports a failed upload without raising: scheduling now would open the old render
    if subir("youtube") and (d.get("subido") or {}).get("youtube") != sha:
        raise SystemExit("✗ YouTube no recibió este MP4: no programo nada")
    if serie and serie["vid_otra"] and serie["sr"].get("parte") == 2:
        _enlazar_parte1(serie, _video_id(ref))
    if (
        estado["youtube"] == "sin huella"
    ):  # may already be public: scheduling would hide it
        print("YouTube sin huella: no programo; usa `programar` si sigue privado")
    elif d.get("privacy_status") != "public" and not d.get("publish_at"):
        cuando = [
            a
            for i, a in enumerate(sys.argv)
            if a in ("--ahora", "--hora", "--dias")
            or sys.argv[i - 1] in ("--hora", "--dias")
        ]
        _correr(cmd_programar, ref, *cuando)
    d = _load_publish_json(ref)
    if subir("facebook"):
        modo = (
            "--programar"
            if d.get("publish_at") and "--ahora" not in sys.argv
            else "--publicar"
        )
        _correr(cmd_publish_fb, ref, modo, *forzar("facebook"))
    if subir("instagram"):
        trial = ["--trial"] if "--trial" in sys.argv else []
        _correr(cmd_publish_ig, ref, "--publicar", *forzar("instagram"), *trial)
    plan = publish_meta.plan_social(_proyecto_de(ref) / "social")
    if plan["carrusel"] or plan["historia"]:
        _correr(cmd_publish_social, ref, "--publicar")
    d = _load_publish_json(ref)
    final = {r: estado_red(d, _video_id(ref, r), r, sha) for r in estado}
    print("Final: " + " · ".join(f"{r} {e}" for r, e in final.items()))
    if any(e not in ("al dia", "sin huella") for e in final.values()):
        raise SystemExit(1)


def _plan_serie(ref: str, d: dict) -> dict | None:
    """The series part of the publish plan (title, playlist, links between parts, order, the 1-minute
    pin). Returns what the live run needs, None outside the series."""

    motor = config.ROOT / "video-v2" / "motor"
    if str(motor) not in sys.path:
        sys.path.insert(0, str(motor))
    import serie as ms

    try:
        proy = _proyecto_de(ref)
    except SystemExit:
        return None
    sr = ms.leer_sb(proy).get("serie")
    if not sr or sr.get("nombre") != ms.SERIE:
        return None

    def ref_de(p) -> str:
        return ms.leer_sb(p).get("ref") or p.name

    otra = ms.otra_parte(proy)
    ref_otra = ref_de(otra) if otra else None
    vid_otra = _video_id(ref_otra) if ref_otra else None
    pub = [
        o["ep"]
        for n, o in ms.historial(proy.parent, salvo=proy)
        if _video_id(ref_de(proy.parent / n))
    ]
    print(f"  serie: {ms.etiqueta(sr)} · título: {d['title']}")
    print(
        f"  lista «{sr['nombre']}»: se crea si falta y se añade al aprobar (programar)"
    )
    if pub and sr["ep"] > max(pub) + 1:
        print(f"  ⚠ orden: último episodio publicado #{max(pub)}, este es #{sr['ep']}")
    if sr.get("parte") == 2:
        print(
            f"  Parte 1 ({ref_otra}): "
            + (
                f"se enlaza https://youtu.be/{vid_otra} en esta descripción y, tras subir, "
                "la Parte 1 recibe «Part 2: <enlace>» (videos.update)"
                if vid_otra
                else "⚠ aún no está en YouTube: publícala antes (Part 2 la enlaza)"
            )
        )
    elif sr.get("parte") == 1:
        print(
            f"  Parte 2 ({ref_otra or 'sin producir'}): al publicarla, esta descripción recibe su enlace"
        )
    print(
        "  paso manual (1 min): tras publicar, fija el comentario en Studio (⋮ > Fijar)"
    )
    return {"mod": ms, "sr": sr, "ref_otra": ref_otra, "vid_otra": vid_otra}


def _enlazar_parte1(serie: dict, vid_parte2: str | None) -> None:
    """Part 2 is on YouTube: Part 1's description gets 'Part 2: <link>' (idempotent, never blocks)."""
    from . import publish

    if not vid_parte2:
        return
    sr1 = {**serie["sr"], "parte": 1}
    try:
        cambio = publish.cambiar_descripcion(
            serie["vid_otra"], lambda t: serie["mod"].enlazar(t, sr1, vid_parte2)
        )
        print(
            f"✓ Parte 1 ({serie['ref_otra']}): {'enlazada a la Parte 2' if cambio else 'ya enlazaba'}"
        )
    except Exception as e:  # noqa: BLE001 -- the link is a courtesy, never blocks publishing
        print(f"⚠ no se pudo enlazar la Parte 1: {e}")


def _proyecto_de(ref: str):
    """video-v2/<proyecto> cuyo storyboard tiene ese `ref` (o cuyo nombre de carpeta es ref)."""
    import json
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / "video-v2"
    for sb in raiz.glob("*/storyboard.json"):
        if (
            sb.parent.name == ref
            or json.loads(sb.read_text(encoding="utf-8")).get("ref") == ref
        ):
            return sb.parent
    raise SystemExit(f"✗ no hay proyecto en video-v2/ con ref {ref!r}")


def cmd_publish_social() -> None:
    """Carrusel + historia de un Short en Instagram y Facebook (generados por video-v2/motor/social.py).
    Sin --publicar NO envía nada: muestra el plan. Con --publicar publica EN VIVO — la regla del
    proyecto exige confirmación explícita del usuario en el chat antes de usarlo.
      publish-social <ref> [--publicar] [--solo carrusel|historia] [--red ig|fb]"""
    import json

    from . import publish_meta as pm

    if len(sys.argv) < 3:
        raise SystemExit(
            "Uso: python -m omega.cli publish-social <ref> [--publicar] [--solo carrusel|historia] [--red ig|fb]"
        )
    ref = sys.argv[
        2
    ]  # publish_<ref>.json and the log are keyed by ref; the folder may differ (lote)
    proy = _proyecto_de(ref)
    plan = pm.plan_social(proy / "social")
    solo = sys.argv[sys.argv.index("--solo") + 1] if "--solo" in sys.argv else None
    red = sys.argv[sys.argv.index("--red") + 1] if "--red" in sys.argv else None
    publicar = "--publicar" in sys.argv
    if publicar:
        path = config.DATA_DIR / f"publish_{ref}.json"
        d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not _critico_ok(d, ref):
            raise SystemExit(1)
    if not plan["carrusel"] and not plan["historia"]:
        raise SystemExit(
            f"✗ {proy.name}/social está vacío: genera antes con `python video-v2/motor/social.py video-v2/{proy.name}`"
        )
    tareas = [
        (n, r)
        for n in ("carrusel", "historia")
        for r in ("ig", "fb")
        if (not solo or solo == n) and (not red or red == r)
    ]
    print(
        f"{'PUBLICANDO EN VIVO' if publicar else 'PLAN (no se envía nada; --publicar para publicar)'} · {proy.name}"
    )
    for n, r in tareas:
        destino = {"ig": "Instagram", "fb": "Facebook"}[r]
        plataforma = f"{'instagram' if r == 'ig' else 'facebook'}_{n}"
        if n == "carrusel":
            if not plan["carrusel"]:
                continue
            print(f"  carrusel → {destino}: {len(plan['carrusel'])} imágenes")
            if publicar and not _ya_publicado(ref, plataforma):
                fn = (
                    pm.upload_instagram_carousel
                    if r == "ig"
                    else pm.upload_facebook_carousel
                )
                res = fn(
                    plan["carrusel"],
                    plan["caption_ig"] if r == "ig" else plan["caption_fb"],
                    publish=True,
                )
                print("    ✓", res)
                _registrar_publicacion(ref, plataforma, res)
        else:
            if not plan["historia"]:
                continue
            print(f"  historia → {destino}: {plan['historia'].name}")
            if publicar and not _ya_publicado(ref, plataforma):
                fn = (
                    pm.upload_instagram_story if r == "ig" else pm.upload_facebook_story
                )
                res = fn(plan["historia"], publish=True)
                print("    ✓", res)
                _registrar_publicacion(ref, plataforma, res)


def cmd_vincular() -> None:
    """Asocia un video YA subido a su ref (los #1-#6 se subieron a mano). Así analytics-sync lo mide."""
    if len(sys.argv) < 4:
        raise SystemExit(
            "Uso: python -m omega.cli vincular <ref> <video_id>   (el id de youtu.be/<id>)"
        )
    ref, vid = sys.argv[2], sys.argv[3].rstrip("/").split("/")[-1].split("?v=")[-1]
    _registrar_video(ref, vid)
    print(f"✓ {ref} -> https://youtu.be/{vid}")


def cmd_analytics_sync() -> None:
    """Analytics AUTOMÁTICO: por cada video publicado trae retención (curva entera), vistas, fuente
    de tráfico y términos de búsqueda de YouTube Analytics, lo guarda y recalcula el outcome."""
    from . import analytics_yt as ay
    from .creative import decisions, patterns, production_dna, scoring
    from .reasoning import store as kstore

    seco = "--dry-run" in sys.argv
    args = [a for a in sys.argv[2:] if not a.startswith("--")]
    con = kstore.connect(str(config.DB_PATH))
    for mod in (patterns, decisions, production_dna):
        mod.init(con)
    refs = args or ay.refs_publicados(con)
    if not refs:
        print(
            "No hay videos publicados vinculados. Usa `vincular <ref> <video_id>` para los antiguos."
        )
        con.close()
        return
    try:
        yt, yta = ay._clientes()
    except ay.AnalyticsError as e:
        con.close()
        raise SystemExit(f"✗ {e}")
    medidos = 0
    for ref in refs:
        vid = production_dna.video_de(con, ref)
        if not vid:
            vid = ay.video_desde_archivos(ref)
            if not vid:
                print(f"  {ref}: sin video_id (vincular {ref} <video_id>)")
                continue
            if not seco:
                production_dna.record_video(con, ref, vid)
        try:
            datos = ay.consultar(vid, yt, yta)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "insufficient" in msg.lower() or "403" in msg:
                msg += "  -> ¿token sin permiso de Analytics? repetir `youtube-auth`"
            print(f"  {ref}: ✗ {msg[:300]}")
            continue
        if datos["estado"] == "privado":
            cuando = (
                f" (programado {datos['publish_at']})"
                if datos.get("publish_at")
                else ""
            )
            print(f"  {ref}: aún privado{cuando}")
            continue
        if not seco:  # ya es público: su fecha real y su comentario aprobado, si falta
            if datos.get("published_at"):
                production_dna.record_video(
                    con, ref, vid, publish_at=datos["published_at"]
                )
            _comentar_pendiente(ref)
        if datos["estado"] == "sin_datos":
            print(f"  {ref}: sin datos aún (Analytics va con ~2-3 días de retraso)")
            continue
        b = datos["basicas"]
        if seco:
            print(
                f"  {ref}: {int(b['views'])} vistas, {b.get('averageViewPercentage')} % visto (dry-run)"
            )
            continue
        _asegurar_adn(
            con, ref
        )  # before guardar: retention_by_block reads the DNA blocks
        r = ay.guardar(con, ref, datos)
        puntuado = _repuntuar(con, ref)
        medidos += 1
        pc = " → ".join(f"{k} {v:.0%}" for k, v in r["puntos_control"].items())
        eng = (
            f" ({r['engaged_views']} comprometidas)"
            if r.get("engaged_views") is not None
            else ""
        )
        if r.get("subs_gained") is not None:
            eng += f" · +{r['subs_gained']} subs"
        bus = ", ".join(f"'{t}' {n}" for t, n in r["busquedas"]) or "—"
        print(
            f"  {ref}: {r['views']} vistas{eng} · visto {r['avg_view_pct_raw']:.0%} · {pc}\n"
            f"      tráfico: {r['traffic_source']} · autopsia: {ay.autopsia(r['views'], r['traffic_breakdown'], r['avg_view_pct_raw'])} · búsquedas: {bus} · {f'score {puntuado[0]:.3f} ({scoring.SCORE_VERSION})' if puntuado else f'sin score (< {scoring.MIN_VISTAS} vistas)'}"
        )
    con.close()
    if medidos:
        print(
            f"\n{medidos} medidos y re-puntuados. Curvas en production_retention; búsquedas en "
            "production_search_terms (demanda real: úsala al elegir el próximo tema)."
        )


def cmd_meta_sync() -> None:
    """Guarda las métricas actuales de los reels de Facebook e Instagram en production_social."""
    from . import publish_meta
    from .creative import decisions, production_dna
    from .reasoning import store as kstore

    if not publish_meta.TOKEN_PATH.exists():
        raise SystemExit("✗ no hay data/meta_token.json: correr `meta-auth`")
    token = publish_meta._get_page_token()["page_access_token"]
    refs = sys.argv[2:]
    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    filas = con.execute(
        "SELECT production_ref, platform, video_id, trial FROM production_video "
        "WHERE platform IN ('facebook', 'instagram') ORDER BY recorded_at"
    ).fetchall()
    medidos = 0
    puntuar = set()
    for ref, plataforma, media_id, trial in filas:
        if refs and ref not in refs:
            continue
        try:
            m = publish_meta.metricas_reel(plataforma, media_id, token)
        except publish_meta.PublishError as e:  # a failed reel must not stop the others
            print(f"  {ref} {plataforma}: ✗ {str(e)[:300]}")
            continue
        production_dna.record_social(con, ref, plataforma, {**m, "trial": trial})
        medidos += 1
        puntuar.add(ref)
        print(
            f"  {ref} {plataforma}: {m['views']} vistas · {m['avg_watch_s']} s de media · "
            f"{m['likes']} likes · {m['comments']} comentarios"
        )
    decisions.init(con)
    for ref in sorted(puntuar):
        puntuado = _repuntuar(con, ref)
        print(
            f"  {ref}: score {puntuado[0]:.3f}" if puntuado else f"  {ref}: sin score"
        )
    con.close()
    print(f"{medidos} reels medidos (production_social).")


def cmd_programar() -> None:
    """APROBAR un Short ya subido como privado: lo programa a la hora pico de EE. UU. (12:00 de Nueva
    York por defecto, --hora HH:MM) o lo hace público ya (--ahora). Lee el video_id de
    data/publish_<ref>.json (lo deja ahí `publish` / producir.py). Nunca re-sube el vídeo."""
    import json
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from . import publish

    if len(sys.argv) < 3:
        raise SystemExit(
            "Uso: python -m omega.cli programar <ref> [--hora 12:00] [--dias N] [--ahora]"
        )
    ref = sys.argv[2]
    path = config.DATA_DIR / f"publish_{ref}.json"
    d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    vid = _video_id(ref) or d.get("video_id")
    if not vid:
        raise SystemExit(
            f"✗ {ref} no tiene video_id (ni en la base ni en {path.name}): súbelo primero "
            f"como privado (`publish {ref}`) o vincúlalo (`vincular {ref} <video_id>`)."
        )
    if not _critico_ok(d, ref):
        raise SystemExit(1)
    try:
        if "--ahora" in sys.argv:
            publish.hacer_publico(vid)
            print(f"✓ PÚBLICO ya: https://youtu.be/{vid}")
            d["privacy_status"] = "public"
        else:
            hora = (
                sys.argv[sys.argv.index("--hora") + 1]
                if "--hora" in sys.argv
                else publish.HORA_PICO
            )
            dias = (
                int(sys.argv[sys.argv.index("--dias") + 1])
                if "--dias" in sys.argv
                else 0
            )
            t = publish.proximo_slot(datetime.now(UTC), hora, dias=dias)
            publish.programar(vid, t)
            ny = t.astimezone(ZoneInfo(publish.ZONA_AUDIENCIA)).strftime(
                "%a %d %b %H:%M"
            )
            co = t.astimezone(ZoneInfo("America/Bogota")).strftime("%H:%M")
            print(
                f"✓ programado: {ny} Nueva York ({co} Colombia) · https://youtu.be/{vid}"
            )
            d["publish_at"] = t.strftime("%Y-%m-%dT%H:%M:%SZ")
    except publish.PublishError as e:
        raise SystemExit(f"✗ {e}")
    _registrar_video(ref, vid, publish_at=d.get("publish_at"))
    sr = d.get("serie")
    if sr:  # la serie como LISTA: el espectador encadena episodios
        try:
            pl = publish.asegurar_playlist(
                sr["nombre"], f"{sr['nombre']} — a Net Worthy series."
            )
            nuevo = publish.agregar_a_playlist(vid, pl)
            print(
                f"✓ lista '{sr['nombre']}': {'añadido' if nuevo else 'ya estaba'} (https://youtube.com/playlist?list={pl})"
            )
        except Exception as e:  # noqa: BLE001 - la lista no bloquea la aprobación
            print(f"⚠ no se pudo añadir a la lista de la serie: {e}")
    if d.get("comentario_fijado"):
        # Aprobar el Short aprueba su comentario (se muestra aquí). Se publica cuando el vídeo ya es
        # público: `comentar <ref>` o solo en `analytics-sync`. Fijarlo es a mano (la API no fija).
        d["comentario_aprobado"] = True
        print(
            "✓ comentario aprobado (se publica cuando el vídeo sea público; fíjalo a mano en Studio):\n  "
            + d["comentario_fijado"].replace("\n", "\n  ")
        )
        if d.get("privacy_status") == "public":
            _comentar(ref, d)
    if path.exists():
        path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def _comentar(ref: str, d: dict) -> str:
    """Publica el comentario aprobado si el vídeo ya es público. Idempotente (guarda comment_id)."""
    from . import publish

    if d.get("comment_id"):
        return "ya publicado"
    if not (d.get("comentario_aprobado") and d.get("comentario_fijado")):
        return "sin comentario aprobado"
    vid = _video_id(ref) or d.get("video_id")
    if not vid or publish.estado_privacidad(vid) != "public":
        return "el vídeo aún no es público"
    d["comment_id"] = publish.comentar(vid, d["comentario_fijado"])
    return f"publicado ({d['comment_id']}) — fíjalo en Studio: ⋮ > Fijar"


def _comentar_pendiente(ref: str) -> None:
    import json

    path = config.DATA_DIR / f"publish_{ref}.json"
    if not path.exists():
        return
    d = json.loads(path.read_text(encoding="utf-8"))
    if d.get("comment_id") or not d.get("comentario_aprobado"):
        return
    try:
        print(f"  {ref}: comentario {_comentar(ref, d)}")
        path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - el comentario no frena la medición
        print(f"  {ref}: ⚠ comentario sin publicar: {str(e)[:200]}")


def cmd_comentar() -> None:
    """Publica el comentario preparado (y aprobado con `programar`) de un Short ya público."""
    import json

    from . import publish

    if len(sys.argv) < 3:
        raise SystemExit("Uso: python -m omega.cli comentar <ref>")
    ref = sys.argv[2]
    path = config.DATA_DIR / f"publish_{ref}.json"
    if not path.exists():
        raise SystemExit(f"✗ no existe {path.name}")
    d = json.loads(path.read_text(encoding="utf-8"))
    try:
        print(f"{ref}: {_comentar(ref, d)}")
    except publish.PublishError as e:
        raise SystemExit(f"✗ {e}")
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd_youtube_auth() -> None:
    """Solo el login OAuth de YouTube (abre el navegador) -> data/youtube_token.json, y confirma a
    qué canal quedó conectado. Sin subir nada. Para la nube: copiar el contenido de ese archivo a
    la variable de entorno YOUTUBE_TOKEN_JSON (tools/setup_nube.sh lo vuelve a escribir allí)."""
    from . import publish

    try:
        creds = publish._get_credentials(relogin=True)
    except publish.PublishError as e:
        raise SystemExit(f"✗ {e}")
    from googleapiclient.discovery import build

    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    canal = items[0]["snippet"]["title"] if items else "(sin canal)"
    print(f"✓ token guardado en {publish.TOKEN_PATH} · canal: {canal}")
    print(f"  scopes: {', '.join(publish.SCOPES)}")
    if not creds.refresh_token:
        print(
            "  ⚠ sin refresh_token: la nube no podrá renovarlo. Revoca el acceso en tu cuenta Google y repite."
        )


def cmd_estado_bajar() -> None:
    """Repo PRIVADO de estado -> data/omega.sqlite (no pisa una base local sin --forzar)."""
    from . import estado

    try:
        print(estado.bajar(forzar="--forzar" in sys.argv))
    except estado.EstadoError as e:
        raise SystemExit(f"✗ {e}")


def cmd_cola() -> None:
    """Topic queue the cloud prepared (cola/actual.json of the state repo, brought by estado-bajar)."""
    import json

    from . import cola

    raiz = config.DATA_DIR / ".estado" / "cola"
    if not (raiz / "actual.json").exists():
        raise SystemExit(
            "sin cola: corre `estado-bajar` (o la nube aún no la preparó: nube/cola.yml)"
        )
    import sqlite3

    banco = config.ROOT / "video-v2" / "personajes.json"
    con = sqlite3.connect(config.DB_PATH)
    try:
        t = cola.turno(con, json.loads(banco.read_text(encoding="utf-8")))
    finally:
        con.close()
    print(
        cola.mostrar(
            json.loads((raiz / "actual.json").read_text(encoding="utf-8")),
            raiz / "medios",
            t,
        )
    )


def cmd_cola_preparar() -> None:
    """Cloud job (nube/cola.yml): ingest, scan, analytics, decide, media -> cola/ in the state repo."""
    from . import cola, estado

    try:
        print(cola.preparar())
    except estado.EstadoError as e:
        raise SystemExit(f"✗ {e}")


def cmd_produccion_guardar() -> None:
    """Guarda un proyecto v2 (sin MP4 ni assets regenerables) en el repo PRIVADO de estado."""
    from pathlib import Path

    from . import estado

    if len(sys.argv) < 3:
        raise SystemExit(
            "Uso: python -m omega.cli produccion-guardar video-v2/<proyecto>"
        )
    try:
        print(estado.guardar_produccion(Path(sys.argv[2])))
    except estado.EstadoError as e:
        raise SystemExit(f"✗ {e}")


def cmd_estado_subir() -> None:
    """data/omega.sqlite -> repo PRIVADO de estado (commit + push; no sube una base recortada)."""
    from . import estado

    try:
        print(estado.subir(forzar="--forzar" in sys.argv))
    except estado.EstadoError as e:
        raise SystemExit(f"✗ {e}")


def cmd_fotos() -> None:
    """Hourly public counters of videos published in the last week (docs/OBSERVATORIO.md P0)."""
    from . import analytics_yt as ay
    from .creative import production_dna
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    yt, _ = ay._clientes()
    n = ay.fotos(con, yt)
    con.close()
    print(f"{n} fotos guardadas en production_snapshot.")


def cmd_autopsia() -> None:
    """Why each published Short did or did not spread (needs analytics-sync data, ~72 h)."""
    from collections import Counter

    from . import analytics_yt as ay
    from .creative import production_dna
    from .reasoning import store as kstore

    con = kstore.connect(str(config.DB_PATH))
    production_dna.init(con)
    filas = con.execute(
        "SELECT production_ref, views, traffic_breakdown, avg_view_pct_raw "
        "FROM production_analytics ORDER BY views DESC"
    ).fetchall()
    con.close()
    causas = Counter()
    sin_desglose = 0
    for ref, views, traf, avp in filas:
        if traf is None:
            sin_desglose += 1
            continue
        t = json.loads(traf)
        c = ay.autopsia(views, t, avp)
        causas[c] += 1
        visto = "—" if avp is None else f"{avp:.0%}"
        print(
            f"  {ref:22} {c:17} feed {t.get('SHORTS', 0):>5} / {views or 0:>5} · visto {visto}"
        )
    print()
    print(" · ".join(f"{k} {v}" for k, v in causas.most_common()))
    if sin_desglose:
        print(
            f"{sin_desglose} sin desglose de tráfico: correr analytics-sync para rellenarlo."
        )


def main(argv: list[str]) -> int:
    cmds = {
        "ingest": cmd_ingest,
        "trends": cmd_trends,
        "youtube": cmd_youtube,
        "youtube-scan": cmd_youtube_scan,
        "youtube-evergreen": cmd_youtube_evergreen,
        "outliers": cmd_outliers,
        "related": cmd_related,
        "signals": cmd_signals,
        "decide": cmd_decide,
        "patterns": cmd_patterns,
        "combine": cmd_combine,
        "think": cmd_think,
        "record-think": cmd_record_think,
        "record-dna": cmd_record_dna,
        "record-analytics": cmd_record_analytics,
        "record-cost": cmd_record_cost,
        "publish": cmd_publish,
        "meta-auth": cmd_meta_auth,
        "publish-fb": cmd_publish_fb,
        "publish-ig": cmd_publish_ig,
        "dna": cmd_dna,
        "record-outcome": cmd_record_outcome,
        "rescore": cmd_rescore,
        "learnings": cmd_learnings,
        "hypotheses": cmd_hypotheses,
        "resolve-prediction": cmd_resolve_prediction,
        "backup": cmd_backup,
        "youtube-auth": cmd_youtube_auth,
        "programar": cmd_programar,
        "publicar": cmd_publicar,
        "comentar": cmd_comentar,
        "vincular": cmd_vincular,
        "publish-social": cmd_publish_social,
        "analytics-sync": cmd_analytics_sync,
        "meta-sync": cmd_meta_sync,
        "fotos": cmd_fotos,
        "autopsia": cmd_autopsia,
        "estado-bajar": cmd_estado_bajar,
        "cola": cmd_cola,
        "cola-preparar": cmd_cola_preparar,
        "estado-subir": cmd_estado_subir,
        "produccion-guardar": cmd_produccion_guardar,
        "status": cmd_status,
    }
    from . import canales

    try:
        canal, argv = canales.de_argv(argv)
        c = canales.cargar(canal)  # None -> CANAL env -> networthy
        if c["id"] != canales.DEFECTO:  # networthy: config untouched, as before
            if argv and argv[0].startswith("estado-"):
                # shortcut: the state repo holds one database, per-channel state comes later
                raise canales.CanalError(
                    "estado-bajar/subir solo existen para networthy"
                )
            canales.activar(c)
    except canales.CanalError as e:
        print(f"✗ {e}")
        return 1
    if canal:  # the commands parse sys.argv positionally: drop `--canal <id>` there too
        sys.argv = [sys.argv[0], *argv]
    if len(argv) < 1 or argv[0] not in cmds:
        print(__doc__)
        return 1
    cmds[argv[0]]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

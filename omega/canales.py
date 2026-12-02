"""Channels: one account = one niche = one `canales/<id>.json` (docs/MULTICUENTA.md §4.1).

The CLI and the motor pick the channel with `--canal <id>` (or the CANAL environment variable, which
`activar` sets so child processes inherit it). Without either, `networthy`: today's behaviour.
Each channel has its own YouTube token, Meta token and database, so a command run for one channel
can never upload to another channel's account.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import config

DIR = config.ROOT / "canales"
DEFECTO = "networthy"
VOCES = {"kokoro", "piper"}
_DATOS = (("base",), ("youtube", "token"), ("meta", "token"))  # one per channel, never shared


class CanalError(Exception):
    pass


def validar(c: dict, nombre: str) -> list[str]:
    """Problems of one channel config (empty = valid). Pure except for existence checks of files."""
    err = []
    if c.get("id") != nombre:
        err.append(f"`id` {c.get('id')!r} no coincide con el archivo {nombre}.json")
    for k in ("nombre", "nicho", "idioma"):
        if not str(c.get(k) or "").strip():
            err.append(f"falta `{k}`")
    if c.get("made_for_kids") is not False:
        err.append(
            "`made_for_kids` debe ser false (RPM bajo, COPPA: docs/MULTICUENTA.md §2)"
        )
    if not isinstance(c.get("aviso_ymyl"), bool):
        err.append("`aviso_ymyl` debe ser true o false")
    if (c.get("voz") or {}).get("motor") not in VOCES or not (c.get("voz") or {}).get(
        "nombre"
    ):
        err.append(f"`voz` = {{motor: {sorted(VOCES)}, nombre}}")
    if not isinstance(c.get("paleta"), dict) or not c["paleta"]:
        err.append("falta `paleta`")
    if not isinstance((c.get("cadencia") or {}).get("shorts_por_semana"), int):
        err.append("`cadencia.shorts_por_semana` debe ser entero")
    fd = c.get("fuentes_demanda") or {}
    if not (config.ROOT / str(fd.get("feeds") or "-")).is_file():
        err.append(f"`fuentes_demanda.feeds` no existe: {fd.get('feeds')!r}")
    for k in ("youtube_queries", "outlier_queries"):
        q = fd.get(k)
        if not (isinstance(q, list) and q and all(isinstance(x, str) for x in q)):
            err.append(f"`fuentes_demanda.{k}` debe ser lista de textos no vacía")
    if not (config.ROOT / str(c.get("rubrica") or "-")).is_file():
        err.append(f"`rubrica` no existe: {c.get('rubrica')!r}")
    for clave in _DATOS:
        v = c
        for k in clave:
            v = (v or {}).get(k) if isinstance(v, dict) else None
        if not (isinstance(v, str) and v.startswith("data/")):
            err.append(f"`{'.'.join(clave)}` debe ser una ruta bajo data/ (gitignored)")
    meta = c.get("meta") or {}
    for k in ("pagina_fb", "cuenta_ig"):
        if k not in meta:
            err.append(f"falta `meta.{k}` (null si aún no existe)")
    return err


def cargar(canal: str | None = None) -> dict:
    """Loads and validates `canales/<id>.json`. `canal` None -> CANAL env -> networthy."""
    canal = canal or os.environ.get("CANAL") or DEFECTO
    ruta = DIR / f"{canal}.json"
    if not ruta.is_file():
        disponibles = ", ".join(sorted(p.stem for p in DIR.glob("*.json")))
        raise CanalError(f"no existe el canal {canal!r} (hay: {disponibles})")
    c = json.loads(ruta.read_text(encoding="utf-8"))
    if err := validar(c, canal):
        raise CanalError(f"canal {canal}: " + "; ".join(err))
    return c


def todos() -> dict[str, dict]:
    """Every channel, validated, and no two sharing a token or a database (never cross-upload)."""
    cs = {p.stem: cargar(p.stem) for p in sorted(DIR.glob("*.json"))}
    for clave in _DATOS:
        vistos: dict[str, str] = {}
        for cid, c in cs.items():
            v = str(ruta(c, *clave))
            if v in vistos:
                raise CanalError(
                    f"{cid} y {vistos[v]} comparten `{'.'.join(clave)}` = {v}"
                )
            vistos[v] = cid
    return cs


def ruta(c: dict, *clave: str) -> Path:
    """Absolute path of a channel file field, e.g. ruta(c, "youtube", "token")."""
    v = c
    for k in clave:
        v = v[k]
    return config.ROOT / str(v)


def de_argv(argv: list[str]) -> tuple[str | None, list[str]]:
    """Takes `--canal <id>` out of argv (the commands parse sys.argv positionally)."""
    if "--canal" not in argv:
        return None, list(argv)
    i = argv.index("--canal")
    if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
        raise CanalError("--canal necesita un id (p. ej. --canal networthy)")
    return argv[i + 1], argv[:i] + argv[i + 2 :]


def activar(c: dict) -> None:
    """Points config, the YouTube uploader and the Meta uploader at this channel's files."""
    from . import publish, publish_meta

    fd = c["fuentes_demanda"]
    config.DB_PATH = ruta(c, "base")
    config.FEEDS_PATH = ruta(c, "fuentes_demanda", "feeds")
    config.YOUTUBE_NICHE_QUERIES = list(fd["youtube_queries"])
    config.YOUTUBE_OUTLIER_QUERIES = list(fd["outlier_queries"])
    publish.TOKEN_PATH = ruta(c, "youtube", "token")
    publish_meta.TOKEN_PATH = ruta(c, "meta", "token")
    os.environ["CANAL"] = c["id"]

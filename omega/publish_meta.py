"""Subida de un Short ya renderizado a Facebook (Página) e Instagram (Reels), Graph API de Meta.

Excepción deliberada a "sin dependencias" (ver requirements.txt), mismo criterio que
omega/publish.py: Meta no ofrece un SDK oficial de Python mantenido, así que se habla el
protocolo HTTP directo con `requests` en vez de reinventar multipart/resumable con urllib.

Credenciales (gitignored, en DATA_DIR):
  .env: META_APP_ID, META_APP_SECRET       — de la app creada en Meta for Developers
  meta_token.json                          — generado por _authorize() en el primer run:
                                              {page_id, page_name, page_access_token, ig_user_id}

El Page Access Token sale de un token de usuario de LARGA duración (60 días) vía /me/accounts:
no caduca por sí solo mientras el usuario no revoque el permiso ni cambie su contraseña.

SEGURIDAD POR DEFECTO (mismo espíritu que privacy_status="private" en publish.py):
  - upload_facebook_reel(..., published=False)  -> sube en BORRADOR salvo que se pida lo contrario.
  - upload_instagram_reel(..., publish=False)   -> sube y valida el contenedor pero NO llama a
    media_publish. Instagram no tiene borrador vía API: una vez publicado, es público al instante.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode

from . import config

API_VERSION = "v25.0"
GRAPH = f"https://graph.facebook.com/{API_VERSION}"
TOKEN_PATH = config.DATA_DIR / "meta_token.json"

SCOPES = [
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "business_management",
    "instagram_basic",
    "instagram_content_publish",
    "read_insights",
    "pages_read_user_content",
    "instagram_manage_insights",
]
REDIRECT_URI = "https://localhost/"

# Errores transitorios: vale la pena reintentar (caída momentánea de red/servidor).
_RETRIABLE_STATUS = {500, 502, 503, 504}
_MAX_RETRIES = 5
_POLL_INTERVAL_S = 3
_POLL_TIMEOUT_S = 180
_UPLOAD_ATTEMPTS = 4  # subida a rupload de IG (ver _ig_contenedor_subido)
_UPLOAD_TIMEOUT_S = 900  # binary upload of a ~50 MB MP4 timed out at the 120 s default


class PublishError(Exception):
    """Fallo fatal al subir/publicar (credenciales inválidas, contenedor rechazado). No reintentar."""


def _app_credentials() -> tuple[str, str]:
    import os

    app_id, app_secret = (
        os.environ.get("META_APP_ID"),
        os.environ.get("META_APP_SECRET"),
    )
    if not app_id or not app_secret:
        raise PublishError(
            "Faltan META_APP_ID/META_APP_SECRET en .env. Créalos en Meta for Developers "
            "(developers.facebook.com) y agrégalos al .env del proyecto."
        )
    return app_id, app_secret


def _request(
    method: str, url: str, *, retriable: bool = True, timeout: int = 120, **kwargs
) -> dict:
    """POST/GET con reintento SOLO en 500-504 (fallo transitorio). Cualquier otro código -> PublishError."""
    import requests

    attempt = 0
    while True:
        resp = requests.request(method, url, timeout=timeout, **kwargs)
        if resp.ok:
            return resp.json() if resp.content else {}
        if (
            retriable
            and resp.status_code in _RETRIABLE_STATUS
            and attempt < _MAX_RETRIES
        ):
            attempt += 1
            time.sleep(2**attempt)
            continue
        try:
            detail = resp.json()
        except (
            ValueError
        ):  # cuerpo no-JSON (requests.JSONDecodeError hereda de ValueError)
            detail = resp.text
        raise PublishError(
            f"Meta rechazó la llamada (HTTP {resp.status_code}) a {url}: {detail}"
        )


def _authorize() -> dict:
    """Flujo de un solo uso, interactivo por terminal: Meta no tiene equivalente al
    run_local_server() de Google, así que el usuario pega a mano la URL de redirección."""

    app_id, app_secret = _app_credentials()
    auth_url = (
        "https://www.facebook.com/"
        + API_VERSION
        + "/dialog/oauth?"
        + urlencode(
            {
                "client_id": app_id,
                "redirect_uri": REDIRECT_URI,
                "scope": ",".join(SCOPES),
                "response_type": "code",
            }
        )
    )
    print("1. Abre esta URL, inicia sesión y aprueba los permisos:\n")
    print(f"   {auth_url}\n")
    print(
        "2. El navegador caerá en una página que NO carga (https://localhost/?code=...) "
        "— es normal, no hay nada escuchando ahí. Copia la URL COMPLETA de la barra de "
        "direcciones y pégala aquí.\n"
    )
    pasted = input("URL pegada: ").strip()

    if "code=" not in pasted:
        raise PublishError("Esa URL no trae un parámetro 'code'. Repite el paso 1.")
    code = pasted.split("code=", 1)[1].split("&", 1)[0]

    short = _request(
        "GET",
        f"{GRAPH}/oauth/access_token",
        params={
            "client_id": app_id,
            "redirect_uri": REDIRECT_URI,
            "client_secret": app_secret,
            "code": code,
        },
    )
    long_lived = _request(
        "GET",
        f"{GRAPH}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short["access_token"],
        },
    )
    user_token = long_lived["access_token"]

    accounts = _request(
        "GET", f"{GRAPH}/me/accounts", params={"access_token": user_token}
    )
    pages = accounts.get("data", [])
    if not pages:
        raise PublishError("Tu usuario no administra ninguna Página de Facebook.")
    if len(pages) == 1:
        page = pages[0]
    else:
        print("\nTenés varias Páginas — elegí una:")
        for i, p in enumerate(pages):
            print(f"  [{i}] {p['name']}")
        idx = int(input("Índice: ").strip())
        page = pages[idx]

    page_id, page_token = page["id"], page["access_token"]
    ig = _request(
        "GET",
        f"{GRAPH}/{page_id}",
        params={
            "fields": "instagram_business_account",
            "access_token": page_token,
        },
    )
    ig_user_id = (ig.get("instagram_business_account") or {}).get("id")
    if not ig_user_id:
        print(
            f"⚠ La Página '{page['name']}' no tiene una cuenta de Instagram Business vinculada "
            "— publish-ig no funcionará hasta que la vincules desde Meta Business Suite."
        )

    data = {
        "page_id": page_id,
        "page_name": page["name"],
        "page_access_token": page_token,
        "ig_user_id": ig_user_id,
    }
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    import json

    TOKEN_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\nListo: {TOKEN_PATH.name} guardado (Página '{page['name']}'"
        f"{', IG vinculado' if ig_user_id else ', SIN Instagram vinculado'})."
    )
    return data


def metricas_reel(platform: str, media_id: str, token: str) -> dict:
    """Current metrics of a published reel. Metrics the platform does not report stay out (NULL)."""

    def leer(ruta: str, **params) -> dict:
        return _request(
            "GET", f"{GRAPH}/{ruta}", params={**params, "access_token": token}
        )

    def insights(respuesta: dict) -> dict:
        return {f["name"]: f["values"][0]["value"] for f in respuesta.get("data", [])}

    if platform == "facebook":
        b = leer(
            media_id,
            fields="views,likes.summary(true).limit(0),comments.summary(true).limit(0)",
        )
        i = insights(leer(f"{media_id}/video_insights"))
        return {
            "views": b.get("views"),
            "likes": b.get("likes", {}).get("summary", {}).get("total_count"),
            "comments": b.get("comments", {}).get("summary", {}).get("total_count"),
            "replays": i.get("fb_reels_replay_count"),
            "avg_watch_s": i.get("post_video_avg_time_watched", 0) / 1000 or None,
        }
    b = leer(media_id, fields="like_count,comments_count")
    i = insights(
        leer(
            f"{media_id}/insights",
            metric="views,reach,saved,shares,ig_reels_avg_watch_time",
        )
    )
    return {
        "views": i.get("views"),
        "reach": i.get("reach"),
        "likes": b.get("like_count"),
        "comments": b.get("comments_count"),
        "saved": i.get("saved"),
        "shares": i.get("shares"),
        "avg_watch_s": i.get("ig_reels_avg_watch_time", 0) / 1000 or None,
    }


def _get_page_token() -> dict:
    import json

    if not TOKEN_PATH.exists():
        return _authorize()
    return json.loads(TOKEN_PATH.read_text(encoding="utf-8"))


def upload_facebook_reel(
    video_path: Path,
    title: str,
    description: str,
    *,
    published: bool = False,
    programar: int | None = None,
) -> dict:
    """Sube video_path como Reel de la Página (endpoint /video_reels). Devuelve
    {"video_id": ..., "url": ...}.

    published=False por defecto (video_state=DRAFT): nunca público sin que alguien lo pida
    explícitamente. programar=<unix> lo deja SCHEDULED: Facebook lo publica solo a esa hora.

    ⚠ NO usar el endpoint genérico /{page-id}/videos para contenido vertical (probado en real,
    2026-07-31): la subida y el "published:true" se aceptan (HTTP 200, devuelve un id), pero el
    video queda con video_status:"error" y publishing_phase:"not_started" -- sube "bien" y nunca
    se ve, sin que la API avise. El endpoint dedicado de Reels es el que de verdad procesa
    contenido 9:16.
    """
    if not video_path.exists():
        raise PublishError(f"No existe el video: {video_path}")
    creds = _get_page_token()
    page_id, page_token = creds["page_id"], creds["page_access_token"]
    size = video_path.stat().st_size

    start = _request(
        "POST",
        f"{GRAPH}/{page_id}/video_reels",
        data={
            "upload_phase": "start",
            "access_token": page_token,
        },
    )
    video_id, upload_url = start["video_id"], start["upload_url"]

    with video_path.open("rb") as f:
        binary = f.read()
    _request(
        "POST",
        upload_url,
        headers={
            "Authorization": f"OAuth {page_token}",
            "offset": "0",
            "file_size": str(size),
        },
        data=binary,
        retriable=False,
        timeout=_UPLOAD_TIMEOUT_S,
    )

    finish = {
        "video_id": video_id,
        "upload_phase": "finish",
        "video_state": "PUBLISHED" if published else "DRAFT",
        "title": title,
        "description": description,
        "access_token": page_token,
    }
    if programar:
        finish |= {"video_state": "SCHEDULED", "scheduled_publish_time": programar}
    _request("POST", f"{GRAPH}/{page_id}/video_reels", data=finish, retriable=False)
    return {"video_id": video_id, "url": f"https://www.facebook.com/reel/{video_id}/"}


def _ig_contenedor_subido(
    ig_user_id: str, token: str, video_path: Path, campos: dict
) -> str:
    """Crea un contenedor reanudable y sube el MP4 a rupload. Devuelve el container_id.

    rupload da 400 ProcessingFailedError "retriable": false de forma INTERMITENTE (medido
    2026-10-29: el mismo MP4 falló y pasó con segundos de diferencia). Los docs de Meta piden
    reintentar con una sesión nueva, así que cada intento crea su propio contenedor; los que
    quedan a medias nunca se publican y Meta los descarta solo."""
    binary = video_path.read_bytes()
    for intento in range(1, _UPLOAD_ATTEMPTS + 1):
        cid = _request(
            "POST",
            f"{GRAPH}/{ig_user_id}/media",
            data={**campos, "access_token": token},
        )["id"]
        try:
            _request(
                "POST",
                f"https://rupload.facebook.com/ig-api-upload/{API_VERSION}/{cid}",
                headers={
                    "Authorization": f"OAuth {token}",
                    "offset": "0",
                    "file_size": str(len(binary)),
                },
                data=binary,
                retriable=False,
                timeout=_UPLOAD_TIMEOUT_S,
            )
            return cid
        except PublishError as exc:
            if "ProcessingFailedError" not in str(exc) or intento == _UPLOAD_ATTEMPTS:
                raise
            time.sleep(2**intento)
    raise AssertionError("unreachable")


def upload_instagram_reel(
    video_path: Path, caption: str, *, publish: bool = False, trial: str | None = None
) -> dict:
    """Sube video_path como Reel de Instagram. Devuelve el estado del contenedor, o si
    publish=True, {"media_id": ..., "url": ...} tras publicarlo.

    publish=False por defecto: Instagram NO tiene borrador vía API — media_publish es
    inmediato e irreversible, así que solo se llama si se pide explícitamente.
    trial: graduation strategy (MANUAL | SS_PERFORMANCE) to publish as a Trial Reel, shown only to
    non-followers (IG User Media reference, `trial_params`). None = normal reel.
    """
    if not video_path.exists():
        raise PublishError(f"No existe el video: {video_path}")
    creds = _get_page_token()
    ig_user_id, page_token = creds.get("ig_user_id"), creds["page_access_token"]
    if not ig_user_id:
        raise PublishError(
            "No hay una cuenta de Instagram Business vinculada a la Página (meta_token.json "
            "sin ig_user_id). Vincúlala en Meta Business Suite y corre 'meta-auth' de nuevo."
        )
    campos = {"media_type": "REELS", "upload_type": "resumable", "caption": caption}
    if trial:
        # shortcut: Meta documents trial_params on the standard upload example only; untested with
        # upload_type=resumable until the first real trial publish. If rejected, switch to video_url.
        campos["trial_params"] = json.dumps({"graduation_strategy": trial})
    container_id = _ig_contenedor_subido(ig_user_id, page_token, video_path, campos)

    deadline = time.time() + _POLL_TIMEOUT_S
    status = None
    while time.time() < deadline:
        status_resp = _request(
            "GET",
            f"{GRAPH}/{container_id}",
            params={
                "fields": "status_code",
                "access_token": page_token,
            },
        )
        status = status_resp.get("status_code")
        if status == "FINISHED":
            break
        if status == "ERROR":
            raise PublishError(
                f"Instagram rechazó el video subido (contenedor {container_id})."
            )
        time.sleep(_POLL_INTERVAL_S)
    else:
        raise PublishError(
            f"Timeout ({_POLL_TIMEOUT_S}s) esperando a que Instagram procese el video "
            f"(contenedor {container_id}, último estado: {status})."
        )

    if not publish:
        return {"container_id": container_id, "status": "listo, sin publicar"}

    published = _request(
        "POST",
        f"{GRAPH}/{ig_user_id}/media_publish",
        data={
            "creation_id": container_id,
            "access_token": page_token,
        },
        retriable=False,
    )
    media_id = published["id"]
    # El permalink real usa un shortcode (ej. /reel/DbdyTKJkoe2/), NO el media_id numérico --
    # armarlo a mano con el id da una URL rota (probado en real, 2026-07-31). Se pide a la API.
    media = _request(
        "GET",
        f"{GRAPH}/{media_id}",
        params={
            "fields": "permalink",
            "access_token": page_token,
        },
    )
    return {"media_id": media_id, "url": media["permalink"]}


# ── Páginas vivas (26-sep): historias y carruseles, derivados de cada Short ─────────────────────
# Todo lo de aquí PUBLICA al llamarse con publish=True, y la regla del proyecto exige confirmación
# explícita en el chat antes de hacerlo (Meta nunca se automatiza en vivo). Sin publish=True no se
# envía nada: `plan_social` solo describe lo que se haría.


def _ig_user() -> tuple[str, str]:
    creds = _get_page_token()
    ig_user_id = creds.get("ig_user_id")
    if not ig_user_id:
        raise PublishError(
            "No hay cuenta de Instagram Business vinculada (meta_token.json sin ig_user_id)."
        )
    return ig_user_id, creds["page_access_token"]


def _esperar_contenedor(container_id: str, token: str) -> None:
    deadline, status = time.time() + _POLL_TIMEOUT_S, None
    while time.time() < deadline:
        status = _request(
            "GET",
            f"{GRAPH}/{container_id}",
            params={"fields": "status_code", "access_token": token},
        ).get("status_code")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise PublishError(f"Instagram rechazó el contenedor {container_id}.")
        time.sleep(_POLL_INTERVAL_S)
    raise PublishError(
        f"Timeout esperando el contenedor {container_id} (último estado: {status})."
    )


def _ig_publicar(ig_user_id: str, container_id: str, token: str) -> dict:
    try:
        media_id = _request(
            "POST",
            f"{GRAPH}/{ig_user_id}/media_publish",
            data={"creation_id": container_id, "access_token": token},
            retriable=False,
        )["id"]
    except PublishError:
        # Measured 5-nov-2026: HTTP 500 here and the carousel went live anyway; a retry duplicates.
        estado = _request(
            "GET",
            f"{GRAPH}/{container_id}",
            params={"fields": "status_code", "access_token": token},
        ).get("status_code")
        if estado != "PUBLISHED":
            raise
        media_id = _request(
            "GET",
            f"{GRAPH}/{ig_user_id}/media",
            params={"fields": "id", "limit": 1, "access_token": token},
        )["data"][0]["id"]
    media = _request(
        "GET",
        f"{GRAPH}/{media_id}",
        params={"fields": "permalink", "access_token": token},
    )
    return {"media_id": media_id, "url": media.get("permalink")}


def upload_instagram_story(video_path: Path, *, publish: bool = False) -> dict:
    """Historia de Instagram desde un MP4 LOCAL (subida reanudable, media_type=STORIES).
    Las historias no admiten texto de pie ni borrador: con publish=False no se envía nada."""
    if not video_path.exists():
        raise PublishError(f"No existe el video: {video_path}")
    if not publish:
        return {"status": "sin enviar (publish=False)"}
    ig_user_id, token = _ig_user()
    cid = _ig_contenedor_subido(
        ig_user_id,
        token,
        video_path,
        {"media_type": "STORIES", "upload_type": "resumable"},
    )
    _esperar_contenedor(cid, token)
    return _ig_publicar(ig_user_id, cid, token)


def upload_facebook_story(video_path: Path, *, publish: bool = False) -> dict:
    """Historia de la Página de Facebook (/video_stories: start -> subida -> finish). Facebook no
    tiene borrador de historias: finish la publica, así que solo se llama con publish=True."""
    if not video_path.exists():
        raise PublishError(f"No existe el video: {video_path}")
    if not publish:
        return {"status": "sin enviar (publish=False)"}
    creds = _get_page_token()
    page_id, token = creds["page_id"], creds["page_access_token"]
    start = _request(
        "POST",
        f"{GRAPH}/{page_id}/video_stories",
        data={"upload_phase": "start", "access_token": token},
    )
    _request(
        "POST",
        start["upload_url"],
        headers={
            "Authorization": f"OAuth {token}",
            "offset": "0",
            "file_size": str(video_path.stat().st_size),
        },
        data=video_path.read_bytes(),
        retriable=False,
        timeout=_UPLOAD_TIMEOUT_S,
    )
    fin = _request(
        "POST",
        f"{GRAPH}/{page_id}/video_stories",
        data={
            "upload_phase": "finish",
            "video_id": start["video_id"],
            "access_token": token,
        },
        retriable=False,
    )
    return {"post_id": fin.get("post_id"), "video_id": start["video_id"]}


def _foto_sin_publicar(page_id: str, token: str, img: Path) -> str:
    """Sube una imagen a la Página SIN publicarla (published=false) y devuelve su id. Es también
    la forma de tener una URL pública para Instagram, que no acepta imágenes locales."""
    with img.open("rb") as f:
        return _request(
            "POST",
            f"{GRAPH}/{page_id}/photos",
            data={"published": "false", "access_token": token},
            files={"source": (img.name, f, "image/jpeg")},
            retriable=False,
        )["id"]


def upload_facebook_carousel(
    images: list[Path], message: str, *, publish: bool = False
) -> dict:
    """Publicación de la Página con varias fotos (fotos sin publicar + /feed con attached_media)."""
    faltan = [str(p) for p in images if not p.exists()]
    if faltan:
        raise PublishError(f"No existen: {faltan}")
    if not publish:
        return {"status": "sin enviar (publish=False)"}
    creds = _get_page_token()
    page_id, token = creds["page_id"], creds["page_access_token"]
    ids = [_foto_sin_publicar(page_id, token, p) for p in images]
    import json as _json

    post = _request(
        "POST",
        f"{GRAPH}/{page_id}/feed",
        data={
            "message": message,
            "access_token": token,
            "attached_media": _json.dumps([{"media_fbid": i} for i in ids]),
        },
        retriable=False,
    )
    return {"post_id": post["id"], "url": f"https://www.facebook.com/{post['id']}"}


def upload_instagram_carousel(
    images: list[Path], caption: str, *, publish: bool = False
) -> dict:
    """Carrusel de Instagram (2-10 imágenes JPEG). Instagram solo acepta imágenes por URL pública:
    se suben a la Página sin publicar y se usa la URL de su CDN (campo `images`)."""
    if not 2 <= len(images) <= 10:
        raise PublishError(f"Un carrusel lleva 2-10 imágenes (hay {len(images)})")
    faltan = [str(p) for p in images if not p.exists()]
    if faltan:
        raise PublishError(f"No existen: {faltan}")
    if not publish:
        return {"status": "sin enviar (publish=False)"}
    creds = _get_page_token()
    page_id, token = creds["page_id"], creds["page_access_token"]
    ig_user_id, _ = _ig_user()
    hijos = []
    for p in images:
        fid = _foto_sin_publicar(page_id, token, p)
        urls = (
            _request(
                "GET",
                f"{GRAPH}/{fid}",
                params={"fields": "images", "access_token": token},
            ).get("images")
            or []
        )
        if not urls:
            raise PublishError(f"Facebook no devolvió URL para {p.name}")
        mayor = max(urls, key=lambda u: u.get("width", 0))["source"]
        hijos.append(
            _request(
                "POST",
                f"{GRAPH}/{ig_user_id}/media",
                data={
                    "image_url": mayor,
                    "is_carousel_item": "true",
                    "access_token": token,
                },
            )["id"]
        )
    cid = _request(
        "POST",
        f"{GRAPH}/{ig_user_id}/media",
        data={
            "media_type": "CAROUSEL",
            "children": ",".join(hijos),
            "caption": caption,
            "access_token": token,
        },
    )["id"]
    _esperar_contenedor(cid, token)
    return _ig_publicar(ig_user_id, cid, token)


def plan_social(social_dir: Path) -> dict:
    """Qué se publicaría desde video-v2/<proyecto>/social (sin enviar nada). Función pura sobre disco."""
    import json as _json

    car = sorted((social_dir / "carrusel").glob("*.jpg"))
    textos = (
        _json.loads((social_dir / "textos.json").read_text(encoding="utf-8"))
        if (social_dir / "textos.json").exists()
        else {}
    )
    hist = social_dir / "historia.mp4"
    return {
        "carrusel": car,
        "historia": hist if hist.exists() else None,
        "caption_ig": textos.get("caption_ig", ""),
        "caption_fb": textos.get("caption_fb", ""),
    }


IG_CAPTION_MAX = 2200  # Instagram rejects longer captions (error 2207010)


def caption_ig(desc: str, limite: int = IG_CAPTION_MAX) -> str:
    """YouTube description -> Instagram caption. Keeps text, disclaimer, hashtags and sources; the
    credit lists ("Images:\n- file · author · license (url) · url") collapse to one line of
    "author (license)" — CC BY still needs the author and license, not the URLs."""
    if len(desc) <= limite:
        return desc
    bloques = re.findall(
        r"\n(Images|Footage|Music|Sound effects):\n((?:- .*(?:\n|$))+)", desc
    )
    cuerpo = re.sub(
        r"\n(Images|Footage|Music|Sound effects):\n(?:- .*(?:\n|$))+", "\n", desc
    ).strip()
    partes = []
    for nombre, lista in bloques:
        items = []
        for linea in lista.strip().splitlines():
            campos = [c.strip() for c in re.split(r"\s[·—–]\s", linea[2:])]
            lic = (
                re.sub(r"\s*\(https?://[^)]*\)", "", campos[2])
                if len(campos) > 2
                else ""
            )
            items.append(f"{campos[1]} ({lic})" if len(campos) > 2 else linea[2:])
        partes.append(f"{nombre}: " + "; ".join(dict.fromkeys(items)))
    cap = cuerpo + ("\n\nCredits — " + " | ".join(partes) if partes else "")
    return cap if len(cap) <= limite else cap[: limite - 1].rstrip() + "…"

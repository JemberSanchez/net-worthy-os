"""Subida de un Short ya renderizado a YouTube (YouTube Data API v3, videos.insert).

Excepción deliberada a "sin dependencias" (ver requirements.txt): OAuth2 + resumable upload a
mano con urllib es alto riesgo de error/baneo. Usa las librerías oficiales de Google.

Credenciales (gitignored, en DATA_DIR):
  youtube_client_secret.json  — descargado una vez de Google Cloud Console (OAuth client, Desktop app)
  youtube_token.json          — generado por _get_credentials() en el primer run, se refresca solo

Scope: youtube (gestión completa del canal) -- youtube.upload solo alcanzaba para subir, no para
editar título/descripción después (videos.update pedía más permiso). Sigue siendo tu propio canal,
no accede a nada de terceros.
Cuota: videos.insert cuesta 1600 unidades de las 10.000/día gratis -> 6 subidas/día de margen.
No usar este comando como sandbox de pruebas repetidas sin necesidad.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
import webbrowser
from datetime import UTC
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import config

RAIZ_PROYECTO = Path(__file__).resolve().parents[1]


def sha256_de(ruta: Path) -> str:
    with open(ruta, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def exigir_critico(ref: str, video: Path, raiz: Path | None = None) -> str | None:
    """Why this exact file cannot go live, or None. Written by video-v2/motor/critico.py: a pass on
    another render proves nothing (average-401k went out unwatched on 6-nov-2026)."""
    f = (
        video.parent / "critica" / "aprobacion.json"
    )  # the folder may not be named after the ref (lote)
    if not f.exists():
        f = (
            (raiz or RAIZ_PROYECTO)
            / "video-v2"
            / ref
            / "renders"
            / "critica"
            / "aprobacion.json"
        )
    if not f.exists():
        return f"no hay crítico de {ref}: python video-v2/motor/critico.py video-v2/{ref} --mp4 {video} --solo-revisar"
    v = json.loads(f.read_text(encoding="utf-8")).get(sha256_de(video))
    if v is None:
        return f"el crítico revisó otro archivo, no {video}: vuelve a correrlo con --mp4 sobre este"
    return None if v["aprobado"] else f"crítico no aprobado: {v['motivo']}"


# youtube: subir y editar (videos.update). yt-analytics.readonly: retención por segundo y términos
# de búsqueda (analítica automática). Se piden JUNTOS para autorizar una sola vez: cambiar los
# scopes invalida el token y obliga a repetir el login.
# youtube.force-ssl: publicar el comentario preparado (commentThreads.insert solo acepta ese scope).
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
SCOPE_COMENTARIOS = SCOPES[2]
CLIENT_SECRET_PATH = config.DATA_DIR / "youtube_client_secret.json"
TOKEN_PATH = config.DATA_DIR / "youtube_token.json"

# Errores transitorios: vale la pena reintentar (caída momentánea de red/servidor).
_RETRIABLE_STATUS = {500, 502, 503, 504}
_MAX_RETRIES = 5


class PublishError(Exception):
    """Fallo fatal al subir (credenciales inválidas, cuota agotada, body rechazado). No reintentar."""


def _get_credentials(relogin: bool = False):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if TOKEN_PATH.exists():
        # Con los scopes QUE TIENE el token (no SCOPES): un token anterior a un scope nuevo sigue
        # sirviendo para lo que ya autorizaba; pedir más al refrescar da invalid_scope y lo rompe todo.
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH))

    necesita_login = not creds or not creds.valid
    if creds and creds.expired and creds.refresh_token:
        necesita_login = False
        try:
            creds.refresh(Request())
        except RefreshError as e:
            # Only `youtube-auth` may open a browser: a scheduled upload would hang on it.
            if not relogin:
                raise PublishError(
                    f"Token de YouTube inválido: repetir `youtube-auth` ({e})"
                ) from e
            necesita_login = True
    if necesita_login:
        if not CLIENT_SECRET_PATH.exists():
            raise PublishError(
                f"No existe {CLIENT_SECRET_PATH}. Descárgalo de Google Cloud Console "
                "(OAuth client ID, tipo 'Desktop app') y guárdalo con ese nombre."
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(CLIENT_SECRET_PATH), SCOPES
        )
        creds = _login_navegador(flow)

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return creds


def _login_navegador(flow):
    """OAuth redirect listener that survives empty or idle connections. run_local_server() handles a
    single connection, so one without a request makes it fail with WSGITimeoutError."""
    recibido = {}
    listo = threading.Event()

    class Redireccion(BaseHTTPRequestHandler):
        def do_GET(self):
            query = urlsplit(self.path).query
            es_redireccion = "code=" in query or "error=" in query
            self.send_response(200 if es_redireccion else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            if es_redireccion:
                self.wfile.write(b"Listo: ya puedes cerrar esta ventana.")
                recibido["ruta"] = self.path
                listo.set()

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Redireccion) as servidor:
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        flow.redirect_uri = f"http://127.0.0.1:{servidor.server_port}/"
        # prompt=consent: without it Google may omit the refresh_token on a repeat login.
        url, _ = flow.authorization_url(access_type="offline", prompt="consent")
        print(f"Abre esta URL si el navegador no se abre solo:\n{url}")
        webbrowser.open(url)
        while not listo.wait(1):  # a timeout keeps Ctrl-C working on Windows
            pass
        servidor.shutdown()
    # oauthlib demands https even on loopback; the state and PKCE checks happen in fetch_token.
    flow.fetch_token(
        authorization_response=f"https://127.0.0.1:{servidor.server_port}{recibido['ruta']}"
    )
    return flow.credentials


def upload_video(
    video_path: Path,
    title: str,
    description: str,
    *,
    tags: list[str] | None = None,
    category_id: str = "27",
    privacy_status: str = "private",
    made_for_kids: bool = False,
) -> dict:
    """Sube video_path a YouTube. Devuelve {"video_id": ..., "url": ...}.

    category_id default "27" (Education): no existe categoría "Finance" en la taxonomía de
    YouTube; Education encaja mejor con el tono explicativo del canal que "25" (News & Politics).
    privacy_status default "private": nunca publicar en público por accidente.
    """
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    if not video_path.exists():
        raise PublishError(f"No existe el video: {video_path}")

    creds = _get_credentials()
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": made_for_kids,
        },
    }
    media = MediaFileUpload(
        str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4"
    )
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=media
    )

    response = None
    attempt = 0
    while response is None:
        try:
            _status, response = request.next_chunk()
        except HttpError as exc:
            status = exc.resp.status if exc.resp is not None else None
            if status in _RETRIABLE_STATUS and attempt < _MAX_RETRIES:
                attempt += 1
                time.sleep(2**attempt)
                continue
            raise PublishError(
                f"Subida rechazada por YouTube (HTTP {status}): {exc}"
            ) from exc

    video_id = response["id"]
    return {"video_id": video_id, "url": f"https://youtu.be/{video_id}"}


# ── Borrador privado + publicación programada (tarea 8b) ─────────────────────────────────────────
# La rutina diaria sube el Short como PRIVADO en cuanto pasa el QA (así no se pierde si el
# contenedor de la nube se recicla antes de que el usuario apruebe). Aprobar = programarlo a la
# hora pico de la audiencia (EE. UU.) o hacerlo público ya. Motivo del horario: el S3 salió a las
# 02:00 hora local con audiencia EN/US, confounder anotado en CLAUDE.md.
HORA_PICO = "12:00"  # hora de Nueva York; ajustable con --hora
ZONA_AUDIENCIA = "America/New_York"


def proximo_slot(
    ahora_utc,
    hora: str = HORA_PICO,
    zona: str = ZONA_AUDIENCIA,
    margen_min: int = 20,
    dias: int = 0,
):
    """Próximo instante `hora` en `zona` que caiga al menos `margen_min` después de ahora, más
    `dias` días (para escalonar: uno al día rinde más que dos a la vez). Devuelve un datetime en
    UTC. Función pura (horario de verano incluido vía zoneinfo: se suma en calendario LOCAL)."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(zona)
    h, m = (int(x) for x in hora.split(":"))
    local = ahora_utc.astimezone(tz)
    cand = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if cand < local + timedelta(minutes=margen_min):
        cand = (local + timedelta(days=1)).replace(
            hour=h, minute=m, second=0, microsecond=0
        )
        cand = datetime(
            cand.year, cand.month, cand.day, h, m, tzinfo=tz
        )  # re-normaliza DST
    if dias:
        d = cand.date() + timedelta(days=dias)
        cand = datetime(d.year, d.month, d.day, h, m, tzinfo=tz)
    return cand.astimezone(UTC)


def _actualizar_status(video_id: str, cambios: dict, youtube=None) -> dict:
    """videos.update REEMPLAZA el bloque status entero: se lee el actual y se modifica encima, para
    no perder selfDeclaredMadeForKids, licencia, etc."""
    if youtube is None:
        from googleapiclient.discovery import build

        youtube = build("youtube", "v3", credentials=_get_credentials())
    items = youtube.videos().list(part="status", id=video_id).execute().get("items", [])
    if not items:
        raise PublishError(
            f"YouTube no encuentra el video {video_id} (¿borrado o de otro canal?)"
        )
    status = {
        k: v
        for k, v in items[0]["status"].items()
        if k
        in (
            "privacyStatus",
            "publishAt",
            "selfDeclaredMadeForKids",
            "license",
            "embeddable",
            "publicStatsViewable",
            "containsSyntheticMedia",
        )
    }
    status.update(cambios)
    status = {k: v for k, v in status.items() if v is not None}
    return (
        youtube.videos()
        .update(part="status", body={"id": video_id, "status": status})
        .execute()
    )


def programar(video_id: str, publish_at_utc, youtube=None) -> dict:
    """Programa la publicación: YouTube exige privacyStatus=private + publishAt en el futuro."""
    iso = publish_at_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    return _actualizar_status(
        video_id, {"privacyStatus": "private", "publishAt": iso}, youtube
    )


def hacer_publico(video_id: str, youtube=None) -> dict:
    return _actualizar_status(
        video_id, {"privacyStatus": "public", "publishAt": None}, youtube
    )


def _yt(youtube=None):
    if youtube is None:
        from googleapiclient.discovery import build

        youtube = build("youtube", "v3", credentials=_get_credentials())
    return youtube


def asegurar_playlist(nombre: str, descripcion: str = "", youtube=None) -> str:
    """La lista de la SERIE (la crea pública si no existe). Idempotente por título exacto."""
    yt = _yt(youtube)
    token = None
    while True:
        r = (
            yt.playlists()
            .list(part="snippet", mine=True, maxResults=50, pageToken=token)
            .execute()
        )
        for it in r.get("items", []):
            if it["snippet"]["title"].strip().lower() == nombre.strip().lower():
                return it["id"]
        token = r.get("nextPageToken")
        if not token:
            break
    r = (
        yt.playlists()
        .insert(
            part="snippet,status",
            body={
                "snippet": {"title": nombre, "description": descripcion},
                "status": {"privacyStatus": "public"},
            },
        )
        .execute()
    )
    return r["id"]


def agregar_a_playlist(video_id: str, playlist_id: str, youtube=None) -> bool:
    """Añade el vídeo a la lista si no está. Devuelve True si lo añadió."""
    yt = _yt(youtube)
    ya = (
        yt.playlistItems()
        .list(part="id", playlistId=playlist_id, videoId=video_id, maxResults=1)
        .execute()
    )
    if ya.get("items"):
        return False
    yt.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()
    return True


def cambiar_descripcion(video_id: str, cambiar, youtube=None) -> bool:
    """Description = cambiar(current). videos.update REPLACES the whole snippet: title, category and
    tags are carried over. Returns True if it changed anything."""
    yt = _yt(youtube)
    items = yt.videos().list(part="snippet", id=video_id).execute().get("items", [])
    if not items:
        raise PublishError(f"YouTube no encuentra el video {video_id}")
    sn = items[0]["snippet"]
    nueva = cambiar(sn.get("description", ""))
    if nueva == sn.get("description", ""):
        return False
    keep = ("title", "categoryId", "tags", "defaultLanguage", "defaultAudioLanguage")
    body = {k: sn[k] for k in keep if k in sn} | {"description": nueva}
    yt.videos().update(part="snippet", body={"id": video_id, "snippet": body}).execute()
    return True


def comentar(video_id: str, texto: str, youtube=None) -> str:
    """Publica el comentario del canal (commentThreads.insert). FIJARLO es manual: la API de YouTube
    no tiene método para fijar comentarios. Devuelve el id del comentario."""
    if youtube is None:
        creds = _get_credentials()
        if SCOPE_COMENTARIOS not in (creds.scopes or []):
            raise PublishError(
                "el token no tiene permiso de comentarios: repite `youtube-auth` (una vez)"
            )
        from googleapiclient.discovery import build

        youtube = build("youtube", "v3", credentials=creds)
    r = (
        youtube.commentThreads()
        .insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": texto}},
                }
            },
        )
        .execute()
    )
    return r["id"]


def estado_privacidad(video_id: str, youtube=None) -> str | None:
    items = (
        _yt(youtube)
        .videos()
        .list(part="status", id=video_id)
        .execute()
        .get("items", [])
    )
    return items[0]["status"].get("privacyStatus") if items else None

"""Measures the OPENING of a final MP4 against the niche floor (docs/INVESTIGACION-VISTAS-MASIVAS.md §2.4, §4.1).

    python tools/medir_apertura.py video-v2/<ref>/renders/<ref>-final.mp4 [...]

Same instrument as the 9-dec study (84 niche videos + our 14): frame at 0.1 s -> luma (grey mean) and
Hasler-Suesstrunk colourfulness; mean consecutive difference of the first second of `medir_ritmo.leer_frames`
(5 fps, blurred 34x60 grey); PySceneDetect ContentDetector (default threshold) cuts at <= 3 s.
Floor = the niche's FLOPS' medians (73 / 31 / 11.1 / 1), rounded to 75 / 30 / 8 / 1. Our 14 measured 57 / 16 / 3.3 / 0.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from medir_ritmo import FPS_MUESTREO, leer_frames

T_CUADRO = 0.1
CORTES_HASTA_S = 3.0
SUELO = {  # same as motor/rubrica.json G3, for the CLI
    "apertura_luma_min": 75.0,
    "apertura_colorido_min": 30.0,
    "apertura_mov_1s_min": 8.0,
    "apertura_cortes_3s_min": 1,
}


def colorido(bgr: np.ndarray) -> float:
    """Hasler & Suesstrunk (2003) colourfulness of a BGR frame."""
    b, g, r = (bgr[..., i].astype(float) for i in range(3))
    rg, yb = r - g, 0.5 * (r + g) - b
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


def luma(bgr: np.ndarray) -> float:
    """Mean of OpenCV's BGR->GRAY (BT.601 weights), as in the study."""
    b, g, r = (bgr[..., i].astype(float) for i in range(3))
    return float((0.114 * b + 0.587 * g + 0.299 * r).mean())


def movimiento_1s(frames: list[np.ndarray], fps: int = FPS_MUESTREO) -> float:
    """Mean |frame_i - frame_{i-1}| over the first second of sampled grey frames."""
    d = [
        np.abs(frames[i].astype(int) - frames[i - 1].astype(int)).mean()
        for i in range(1, min(len(frames), fps + 1))
    ]
    return float(np.mean(d)) if d else 0.0


def escena_min(fps: float) -> int:
    """ContentDetector's default min_scene_len is 15 FRAMES: 0.5 s at the study's 30 fps, but 1.5 s on the
    critic's 10 fps draft, which hid the cover's cut at 0.9 s (E41). Same 0.5 s at any fps."""
    return max(1, round(0.5 * fps))


def cortes_hasta(cortes_s: list[float], hasta: float = CORTES_HASTA_S) -> int:
    return sum(0 < c <= hasta for c in cortes_s)


def bajo_suelo(m: dict, u: dict = SUELO) -> list[tuple[str, float, float]]:
    """(measure, value, floor) for every measure under the floor; [] = the opening passes.
    `u` carries the rubric's flat `apertura_<measure>_min` keys (motor/rubrica.json G3)."""
    return [
        (k, m[k], u[f"apertura_{k}_min"])
        for k in ("luma", "colorido", "mov_1s", "cortes_3s")
        if m[k] < u[f"apertura_{k}_min"]
    ]


def medir(mp4: Path | str) -> dict:
    import cv2
    from scenedetect import ContentDetector, detect

    cap = cv2.VideoCapture(str(mp4))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.set(cv2.CAP_PROP_POS_MSEC, T_CUADRO * 1000)
    ok, fr0 = cap.read()
    cap.release()
    if not ok:
        raise ValueError(f"No pude leer {mp4} a {T_CUADRO}s")
    escenas = detect(
        str(mp4),
        ContentDetector(min_scene_len=escena_min(fps)),
        end_time=CORTES_HASTA_S + 0.5,
    )
    return {
        "luma": round(luma(fr0), 1),
        "colorido": round(colorido(fr0), 1),
        "mov_1s": round(movimiento_1s(leer_frames(str(mp4), hasta_s=1.2)), 2),
        "cortes_3s": cortes_hasta([e[0].seconds for e in escenas[1:]]),
    }


def main() -> int:
    malos = 0
    for f in sys.argv[1:]:
        m = medir(f)
        b = bajo_suelo(m)
        malos += bool(b)
        print(json.dumps({"mp4": f, **m, "bajo_suelo": [x[0] for x in b]}))
    return 1 if malos else 0


if __name__ == "__main__":
    raise SystemExit(main())

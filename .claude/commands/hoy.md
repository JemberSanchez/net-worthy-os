---
description: "Haz lo de hoy": enseña el paquete ya producido por el lote (Short + carrusel + historia; con --largo también el largo) para aprobar. NO publica sin aprobación.
---

Objetivo: < 15 min del usuario. Nada se produce aquí: lo hizo `python video-v2/motor/lote.py [--dias N]`.

1. `python video-v2/motor/lote.py --hoy` da el resumen (`video-v2/lote/<nombre>.md`) del paquete más antiguo sin revisar.
   Si no hay, dilo y sugiere lanzar el lote. PARA.
2. Mándale ese `.md` al usuario (SendUserFile) y nada más: tema y por qué, finales, crítico, pendientes.
   Un pendiente se arregla en el storyboard y se repite `producir.py <proy> --sin-subir` solo si el usuario lo pide.
3. Solo con aprobación explícita en el chat: `python -m omega.cli publicar <ref>` (plan) y, con confirmación para
   Meta, `--publicar` (paso 13-14 de `.claude/commands/producir.md`) para cada proyecto aprobado.
4. Paso manual del usuario (1 min) cuando el Short ya es público: fijar el comentario de la serie en Studio
   (⋮ > Fijar). Lo publica `python -m omega.cli comentar <ref>` (o `analytics-sync`); la API no fija.
5. `python video-v2/motor/lote.py --revisado <nombre>` (aprobado o descartado: el siguiente `--hoy` pasa al otro).

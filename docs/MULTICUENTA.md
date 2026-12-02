# MULTICUENTA — varias cuentas, un nicho masivo por cuenta (diseño, 2-dic-2026)

> Pedido del usuario (2-dic): ganar dinero; cada cuenta un nicho distinto de vistas masivas
> (personajes, contenido tipo infantil); YouTube + FB/IG (TikTok fuera: no paga en su región); Claude lo hace todo, incluido
> publicar desde su Chrome. Solo se le pide lo que Claude no puede hacer.

## 1. Hechos medidos (2-dic)

| hecho                                                                                                                                             | evidencia                    |
| ------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| Net Worthy: 21 Shorts, 1.797 vistas YT, 39 % se quedaron, 2 subs                                                                                  | `data/omega.sqlite`          |
| TikTok `dashsanz`: 0 seguidores, sesión abierta en Chrome                                                                                         | TikTok Studio                |
| TikTok Creator Rewards **no aparece** en "Programas para ti" (solo Suscripción, Marketplace, Artistas, Regalos, LIVE, Servicio+: todos "No apto") | TikTok Studio → Monetización |
| tiktok.com (web principal) da página de error en el Chrome del agente; Studio sí carga                                                            | navegación del agente        |
| No hay generación de imagen/vídeo IA en el repo ni claves para ello                                                                               | `rg`, `.env`                 |
| El motor ya tiene 3D (`video-v2/motor/motor3d.js`, three.js)                                                                                      | repo                         |

## 2. Decisiones y por qué

**Infantil "made for kids": NO.** YouTube lo paga con anuncios no personalizados (RPM ~$1-3 en
largo, casi nada en Shorts), quita comentarios, campana y pantallas finales; en 2026 sacó canales IA
infantiles del YPP tras una investigación del NYT y la aplicación es por canal entero. Multas COPPA
(FTC) por vídeo. **Sí:** personajes originales para público general / familiar (13+), sin dirigirse a
niños: misma tracción visual, sin el castigo de "made for kids".

**TikTok: FUERA por ahora (decisión del usuario, 2-dic).** Creator Rewards no está ofrecido a esta
cuenta (§1). Plataformas: **YouTube (YPP) + Facebook (Content Monetization) + Instagram** (alcance y
seguidores; IG casi no paga directo). Se retoma TikTok solo si Creator Rewards aparece disponible.
Si vuelve: subir por TikTok Studio web a ritmo humano, nunca bots (violan sus términos).

**Una cuenta = un nicho = un "canal" de configuración.** Nada de subir el mismo vídeo a dos cuentas
(política de contenido reutilizado de YouTube; Meta desmonetiza lo no original).

## 3. Cartera de nichos (cada uno se mantiene o se cierra por datos, regla en §5)

| cuenta       | nicho                                                         | formato                          | producción                                                       |
| ------------ | ------------------------------------------------------------- | -------------------------------- | ---------------------------------------------------------------- |
| A Net Worthy | historias de dinero (personajes reales)                       | Short 30-45 s + largo semanal    | motor v2 actual                                                  |
| B            | "¿qué pasa si…?" / curiosidades del cuerpo y la ciencia       | Short 3D 20-40 s, imagen primero | motor v2 + `motor3d.js`                                          |
| C            | personajes originales (serie de humor familiar, mismo elenco) | Short 15-40 s, gag visual + giro | personajes 3D procedurales (gratis) o generador IA (de pago, §6) |
| D            | historia y misterios reales                                   | Short 40-60 s + largo            | motor v2 (fotos de archivo PD)                                   |

Idiomas: EN primero (RPM); la versión ES de los ganadores es una cuenta aparte, no el mismo archivo.

## 4. Lo que le falta al sistema (orden de construcción)

1. **`canales/<id>.json`**: nicho, voz, paleta, fuentes de demanda, cuentas por plataforma, cadencia.
   `producir`, `decide` y `publicar` leen el canal en vez de asumir finanzas (YMYL, rúbrica, feeds).
2. **Publicación multicuenta**: `publish` (YouTube) y `publish_meta.py` (FB/IG) eligen token y
   canal/página según `canales/<id>.json` (un token OAuth por canal de YouTube, una página FB + cuenta
   IG por canal). Hoy asumen una sola cuenta.
3. **Modo rápido de producción** (< 15 min/Short): sin rondas del crítico salvo puertas duras.
4. **Formato B y C** en el motor: escenas 3D con personaje fijo (modelo reutilizable por canal).
5. **Tablero** semanal por cuenta: vistas/vídeo, % se quedaron, seguidores, $ (YouTube Analytics +
   `meta-sync`, ya existen por vídeo).
6. **Facebook primero en reparto**: hoy da 5-10× más vistas que YouTube con los mismos vídeos
   (`production_social`); cada canal nuevo nace con su página de FB.

## 5. Regla de cartera (sin opinión)

Cada cuenta: 30 vídeos o 3 semanas. Se mantiene si la mediana de % que se quedaron ≥ 60 % o algún
vídeo ≥ 50.000 vistas; si no, cambia de formato una vez y luego se cierra. Las que ganan suben a 2-3
vídeos/día y suman versión ES.

## 6. Lo que solo puede hacer el usuario

- Iniciar sesión en cada cuenta (YouTube, FB/IG) y autorizar el OAuth de cada canal en su Chrome: contraseñas y CAPTCHAs.
- Crear canales/páginas nuevos si hacen falta (verificación por teléfono/correo).
- Pagar un generador de vídeo IA si se elige para el nicho C (si no, personajes 3D gratis).
- Confirmar publicaciones en vivo de Meta (regla del proyecto, CLAUDE.md).

## Fuentes

- YouTube contenido inauténtico (jul-2026): https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/
- Made for kids y COPPA: https://www.techtimes.com/articles/320340/20260713/ai-kids-cartoon-gold-rush-has-hidden-tax-coppa-cuts-revenue-80.htm , https://channelterminated.com/channel-types/kids-content/
- TikTok automatización: https://developers.tiktok.com/doc/content-sharing-guidelines , https://openhosst.com/blog/tiktok-automation
- Content Rewards: https://contentrewards.com/articles/how-much-do-clippers-make

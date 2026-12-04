# RoyalBet — Arreglos aplicados (rama Node-Royalbet)

Fecha: 1-4 de diciembre de 2026 · Base: commit `f715176` ("Actualizacion 12/03-0.1", tu repo)

## 🔴 Por qué el deploy anterior "no cambió nada" (LEER PRIMERO)

Verifiqué tu repositorio (Holows97/RoyalBet, rama Node-Royalbet): el commit
`f715176` **ya contiene TODOS los arreglos** (píldora única, posiciones,
cartas móviles con bottom dinámico, banner, guía de mano). El problema está
en el VPS:

- El zip que me subiste ("Poker VPS.zip") tiene el **código VIEJO** (sin
  ninguna corrección: 0 coincidencias de `panelH`, `createPortal`, etc.) y un
  **`frontend/dist/` compilado viejo**.
- Tu `deploy.sh` compila con `npm run build` y copia `dist/*` a
  `/var/www/royalbet-frontend`. Si actualizas el código pero no ejecutas el
  build, Apache sigue sirviendo el `dist` antiguo → "no vi ningún cambio".

**Solución**: en el zip nuevo (`Poker-VPS-actualizado.zip`) incluyo el código
completo del repo **y el `dist/` ya compilado con el diseño nuevo**. Sigue
`INSTRUCCIONES-DEPLOY.txt` (incluye el plan B si `npm run build` falla en el
VPS: copiar el dist incluido directo a Apache).

## 🆕 Entrega 6 — Rediseño móvil estilo ClubGG + pulido escritorio (4 dic)

Según tus 2 referencias de WhatsApp (mesas ClubGG):

### Móvil (360×800 verificado)
- **Mi asiento pasa a ABAJO-IZQUIERDA**: sin avatar (como ClubGG), solo la
  caja de nombre/fichas a la derecha del holder; mis cartas viven en un
  **holder/bandeja oscura en abanico** fijado a la esquina inferior-izquierda
  (portal al body, siempre encima del panel de acciones).
- Los rivales se re-distribuyen en el **arco superior y laterales**, dejando
  libre mi esquina; el rival de abajo-centro pasó a abajo-derecha.
- **Pot estilo ClubGG**: píldora vertical "Bote total / monto" (sin fichas
  dentro) en móvil; escritorio conserva fichas + "Pot: X".
- **Apuestas re-mapeadas** a los nuevos asientos: fichas + UNA píldora, sin
  caer tras cajas de nombre, avatares ni abanicos (verificado captura por
  captura).
- **Figura central de las cartas** un punto más grande en móvil (como las
  refs: 8♦ 6♠ 4♣ con pip dominante).

### Escritorio
- **Mi asiento sube al paño**: avatar + nombre + cartas ahora quedan sobre el
  borde inferior del paño (solapan el borde de madera, como en los clientes
  reales), en vez de colgar en el vacío negro de abajo.
- Insignia de mano ("Pareja"/"Trío" + mini-cartas) intacta junto al avatar.

### Confirmación de las cartas
El estilo de cartas ya coincide con tus referencias: **rank+palo arriba-
izquierda con su color + figura central grande**, sin pip inferior — tanto en
comunidad como en cartas de jugador, escritorio y móvil.

---

## 🆕 Entrega 5 — Correcciones desde tus capturas en producción (3 dic)

Analizadas tus 5 capturas reales (escritorio Firefox + móvil Trebuchet,
royalbet.duckdns.org). El estilo GoP ya estaba vivo; estos son los fallos que
mostraban y su arreglo (todo en `frontend/src/PokerTable.jsx`):

### 1. Monto de apuesta DUPLICADO ("10 / 10", "12.5 / 12.5", "6.25 / 6.25")
- Causa: la píldora nueva que añadí en la Entrega 4 se SUMABA a la etiqueta
  que el componente `ChipStack` ya pintaba bajo las fichas.
- Arreglo: se eliminó la píldora extra; la apuesta vuelve a ser **fichas +
  UNA píldora con el monto** (la integrada de ChipStack, estilo GoP).

### 2. Píldoras de apuesta ocultas tras cajas de nombre / avatares / cartas
- Causa: la apuesta (z-index 15) caía bajo los elementos del asiento
  (z-index 20). Tu captura de escritorio lo mostró en tu propio asiento
  (fichas visibles, monto desaparecido tras el avatar).
- Arreglo:
  - Escritorio: la apuesta del asiento 0 (abajo-centro) ahora va
    arriba-izquierda del avatar (`bottom 26% / left 38%`), despejada.
  - Móvil: las 9 posiciones de apuesta se re-mapearon medidas desde la
    captura real (360×800) para no caer tras nombre, avatar ni abanico de
    cartas; la tuya va a la izquierda de tu caja de nombre, entre tu asiento
    y el pot. También se separaron las laterales del pot (antes lo rozaban).

### 3. 🔴 TUS CARTAS INVISIBLES EN EL MÓVIL (el fallo grave)
- En tu teléfono las cartas propias y la insignia de mano NO aparecían: el
  `bottom` fijo (172px) las dejaba exactamente DETRÁS del panel de acciones,
  que en tu teléfono es más alto que en mis pruebas.
- Arreglo: el panel de acciones ahora se mide con un `ref` +
  `ResizeObserver` y las cartas se colocan en `bottom = alturaDelPanel + 32`
  (+80 en tu turno). Funciona con cualquier altura de panel y cualquier
  teléfono. Verificado a 360×800: cartas + insignia siempre encima.

### 4. Banner "🏆 Ganó: ..." solapado por la caja de información (móvil)
- Causa: las alertas centrales vivían a `top: 80px`, la caja de info móvil
  llega hasta ~185px.
- Arreglo: en móvil las alertas bajan a `top: 196px` (escritorio igual).

### Nota de la captura 4 (turno)
Se ve el anillo verde en Gildarts mientras tus botones estaban activos. Si te
vuelve a pasar (anillo en otro jugador cuando te toca actuar), mándame otra
captura: puede ser el indicador del turno anterior sin limpiarse — lo
aislaría, pero no quiero tocarlo a ciegas con una sola imagen.

---

## 🆕 Entrega 4 — Estilo de cartas y apuestas "Governor of Poker" + guía de mano (3 dic)


Según tus 4 capturas de referencia (GoP + ClubGG móvil):

### 🃏 Cartas estilo GoP (escritorio Y móvil)
(`frontend/src/PokerTable.jsx` — componente `PlayingCard`)
- **Fuera el pip inferior rotado**: ahora cada carta muestra solo la esquina
  superior-izquierda (rank + palo con su color) y la **figura central grande**
  — exactamente como en tus capturas de Governor of Poker.
- La figura central ahora también se pinta en cartas pequeñas (móvil):
  comunidad 44px y tus cartas 40px muestran el palo centrado, no solo la esquina.
- Las mini-cartas (tooltip/insignia, ≤20px) conservan solo la esquina.

### 💰 Apuestas estilo GoP
- Cada apuesta sobre el paño ahora es **fichas + píldora oscura con el monto
  en dorado** (como los "50,000" de la referencia), en escritorio y móvil.

### 📋 Guía de mano junto al jugador (el "ranking" de tus capturas)
- El evaluador de mano del frontend ahora devuelve también el **nombre de la
  jugada** ("Pareja", "Doble Pareja", "Color", "Escalera Real"...).
- **Escritorio**: el panel junto a cada jugador muestra el nombre en dorado +
  las 5 mini-cartas que forman la jugada (tú y los rivales revelados en el
  showdown).
- **Móvil**: insignia con nombre + mini-cartas **siempre encima de tus cartas
  fijas** desde el flop. Se monta con un **portal al `document.body`** para
  que ningún solape de asientes la tape (antes un stacking context la
  ponía detrás de los avatares).
- La guía es tu referencia de lo que tienes **en mano + mesa** (mejor mano
  posible con 5 cartas; en Omaha usa exactamente 2 de mano + 3 de mesa).

---

## 🆕 Entrega 3 — Login bloqueado, regla del all-in y pulido visual (2 dic)

Corrige todo lo reportado en tu captura/mensaje:

### 🔐 CRÍTICO: "Demasiados intentos de autenticación" al iniciar sesión
(`backend/middlewares/rateLimiter.js`, `backend/routes/auth.js`, `backend/routes/games.js`)
- **Causa**: login, registro, códigos y recuperación compartían UN solo cubo
  de 10 fallos por IP cada 15 min, y los errores 400 de validación (campos
  vacíos, formato) TAMBIÉN contaban como fallo. Unas pocas pruebas → bloqueo.
- **Arreglo**: cubos separados por ruta (login 15 fallos/15min, registro
  10/hora, códigos 8/15min, reset 6/hora) y los validadores ahora corren
  ANTES del limiter: solo los fallos reales de credenciales queman intentos.
  `skipSuccessfulRequests` se mantiene (aciertos no cuentan).
- Nota: el contador es en memoria — reiniciar el backend lo limpia ya mismo.

### ♠ CRÍTICO: el motor volvía a preguntarte tras igualar un all-in
(`backend/pokerGame.js`, `backend/tests/test-allin.js` NUEVO)
- **Causa**: al cerrar la ronda con todos igualados, `nextPhase()` repartía la
  siguiente calle y le daba la palabra al único jugador con fichas sobrantes,
  aunque ya nadie podía igualarle.
- **Arreglo (2 reglas)**: 1) si tras cerrar la ronda solo queda un jugador
  capaz de apostar (los demás all-in), el board se corre completo hasta el
  showdown sin más preguntas; 2) postflop, si tras un fold solo queda un
  jugador que no debe nada, la ronda también se cierra. En preflop se respeta
  la opción de la ciega grande y con 3+ jugadores el bote paralelo sigue vivo
  (quienes igualaron pueden seguir apostando entre ellos — poker real).
- `tests/test-allin.js`: **34 comprobaciones** (HU all-in+call, all-in corto,
  opción de la ciega, 3 jugadores con bote paralelo, conservación de fichas).
  Regresión: las 3 suites anteriores siguen 100% verdes (41+13+15).
- El CI ahora ejecuta esta suite también.

### 🃏 Cartas: el contenido se salía de la carta
(`frontend/src/PokerTable.jsx` — componente `PlayingCard`)
- Los tamaños se decidían comparando STRINGS ("35px", "45px"...), así que una
  carta de 18px (tooltip) o 32px (showdown) recibía tipografía de carta
  grande y los caracteres se salían. Ahora los niveles son numéricos
  (tiny ≤20px, small ≤50px, grande) con tipografía y pips escalados.

### 💰 Pot unificado (lo que tapaba las cartas)
- Antes: marcador "Pot" arriba + torre de fichas debajo que invadía las cartas.
  Ahora: `PotDisplay` — las fichas van EN FILA (hasta 2 filas de 6) dentro del
  mismo marcador, nada cubre el board.

### 🖥️ Escritorio: ya no necesitas quitar zoom (pantallas ~1366×734)
- La mesa ahora mide `min(550px, calc(100vh - 230px))`: se encoge sola en
  pantallas bajas y tus cartas/mesa caben completas al 100% de zoom.
- Tooltip de la mejor mano y botón de emojis reubicados (más margen del panel).

### 📱 Móvil: mesa más alta y sin solapes
- Mesa `min(58vh, 440px)` (antes 340px cuasi-circular): ovalada, aprovecha la
  altura del teléfono.
- Rivales repartidos sin superposición (columnas laterales más separadas).
- El rival de abajo-centro muestra su nombre/fichas ENCIMA del avatar para que
  tus cartas no los tapen; y durante TU turno tus cartas se alinean a la
  IZQUIERDA para liberar esa zona.

### 🧪 Demo: "dos 5 de diamantes" en las vistas previas
- Era un artefacto del MOCK de la demo (cartas aleatorias independientes), NO
  del juego real (el motor reparte de un mazo barajado sin reemplazo).
  El mock ahora usa una baraja única por mano, igual que el motor.

---

## 🆕 Entrega 2 — Visual de mesas, Omaha, rendimiento y CI (1 dic)

Se añade a la entrega anterior:

### Visual de la mesa (`frontend/src/PokerTable.jsx`) — verificado con capturas
- **Layout móvil renovado**: TU asiento pasa a ARRIBA-CENTRO (como las apps de
  poker móviles); las cartas fijas y el panel de acciones viven abajo y ya no
  se tapan entre sí. Rivales completando el círculo con la franja inferior libre.
- **Chat móvil**: arranca CERRADO (antes abría el cajón a pantalla completa y
  tapaba la mesa al entrar).
- **Tus cartas siempre visibles en móvil** (antes desaparecían justo cuando
  llegaba tu turno); el offset se adapta a la altura del panel.
- **Feedback táctil** en los botones de acción (escala al pulsar, sin zoom por
  doble tap), objetivos de 48 px, fichas de apuesta compactas en móvil.
- **Escritorio**: mis cartas ya no se cortan con el borde inferior (asiento 0
  subido), el tooltip de la mejor mano pasó al lado libre del paño, el botón de
  emojis ya no tapa el All-In, halo suave detrás de las cartas comunitarias.
- **Paño por variante**: verde (Hold'em), azul (Omaha), púrpura (Short Deck) +
  badge de variante en el cuadro de info (`OMAHA · 4 cartas` / `SHORT DECK 6+`).
- **Cartas rivales correctas por variante**: 2 bocas abajo en Hold'em/Short
  Deck y **4 en Omaha**; revelado de showdown en abanico simétrico (2 o 4).

### Reglas de Omaha explicadas (tu duda)
- En **Hold'em y Short Deck**: 2 cartas EN MANO + 5 en la mesa, usas las 5
  mejores combinando libremente.
- En **Omaha**: recibes **4 cartas EN MANO** (y siguen habiendo 5 en la mesa),
  pero la regla obliga a usar **exactamente 2 de tus 4 + exactamente 3 de la
  mesa**. Por eso el motor ahora reparte 4 cartas y la UI las muestra: el
  backend ya lo implementó en la entrega 1 (`getBestHandOmaha`) y ahora el
  frontend también evalúa así (tooltip de la mejor mano correcto en Omaha).

### Rendimiento (`frontend/src/App.jsx`, `frontend/vite.config.js`)
- **Code-splitting con React.lazy**: las 14 páginas pesadas (Wallet,
  AdminPanel, Tienda, Club, torneos, ajustes...) se descargan solo al
  visitarlas. Bundle inicial: **674 kB → 406 kB (−40%)**, gzip 118 kB, y 15
  chunks por página. Pantalla de carga dorada mientras llega el chunk.

### CI (`.github/workflows/ci.yml` — archivo NUEVO)
- En cada push/PR: backend `npm ci` + las 3 suites de tests, y frontend
  `npm ci` + build con resumen de chunks.

### Harness de preview (carpeta `preview-harness/`, solo desarrollo)
- Mock de socket con partida scriptada para probar el visual de la mesa sin
  backend ni BD: `npx vite --config vite.preview.config.js` y abrir
  `preview.html?game=omaha&freeze=preflop&turn=me` (instrucciones en su LEEME).

### Capturas de las vistas (carpeta `vistas_previas/`)
- Escritorio Hold'em (flop, panel activo), escritorio Omaha (river, 4+4 cartas),
  escritorio showdown (confeti + manos reveladas) y móvil Omaha (mi asiento
  arriba, cartas fijas abajo).

---

## Entrega 1 — Arreglos del informe (íntegro, verificado)

## Qué contiene esta carpeta

- `royalbet-fixes/` — los **23 archivos cambiados o nuevos**, con la misma estructura
  de carpetas del repo. Cópialos sobre tu repo (o revisa el patch) y haz commit.
- `royalbet-fixes.patch` — el diff completo en formato git, por si prefieres
  revisarlos línea a línea (`git apply royalbet-fixes.patch`).
- `CAMBIOS.md` — este documento.

## Verificación realizada antes de entregar

| Verificación | Resultado |
|---|---|
| `node --check` en todos los .js del backend | OK |
| Tests originales (test-engine, test-funds, test-shop-clubs) | 41 + 13 + 15 = **69/69** |
| Verificaciones nuevas (Omaha, Short Deck, MTT 2 mesas, códigos) | **21/21** |
| Arranque de server.js en producción (fail-fast de secretos) | OK |
| Arranque de pokerServer.js | OK |
| Endpoint interno consume-buy-in (402 sin pago / 403 token malo) | OK |
| `/wallet/transfer` legacy eliminado (404) | OK |
| `/wallet/admin-details` sin auth (401) | OK |
| Build del frontend (vite) | OK |

## Cambios por hallazgo

### P0-1 — Fichas gratis por el socket sitDown (CRÍTICO)
- **Nuevo endpoint interno** `POST /api/poker/internal/consume-buy-in`
  (`backend/routes/games.js`): consume EXACTAMENTE un registro `poker_buys`
  (status `paid`) que coincida en usuario + mesa + monto, y lo marca `seated`.
  Con `action: 'revert'` revierte un consumo fallido (`seated` → `refunded`) y
  devuelve el dinero. Valida también los límites min/max de la mesa.
- **`backend/pokerServer.js`**: `sitDown` ya NO acepta un monto por defecto ni
  confía en el cliente: rechaza montos inválidos, valida min/max de la mesa y
  **consume un buy-in pagado antes de sentar o de recargar (rebuy)**. Si el
  asiento/rebuy falla después de consumir, revierte el pago por el mismo canal.

> **Nota importante:** el flujo correcto del frontend ya es
> `POST /poker/buy-in` (paga) → `sitDown` (mismo monto). Si el frontend envía
> un monto distinto al pagado, ahora será rechazado con un mensaje claro.

### P0-2 — Transferencia legacy sin PIN (CRÍTICO)
- `backend/routes/wallet.js`: eliminado `POST /wallet/transfer`. El único canal
  es `transfer/request` + `transfer/verify` (PIN + código por correo).

### P0-3 — Datos bancarios del superadmin expuestos (CRÍTICO)
- `backend/routes/wallet.js`: `GET /wallet/admin-details` devuelve solo banco,
  titular y tarjeta/teléfono **enmascarados** (`**** 1234`). El frontend
  (`Wallet.jsx`) solo muestra el texto, no requiere cambio.

### P0-4 — Motor MTT (CRÍTICO)
- `backend/pokerGame.js`: nuevas callbacks `onTableFinished` y
  `onPlayerEliminated` (la mesa solo informa; no paga). El callback legacy
  `onTournamentEnd` se conserva para compatibilidad.
- `backend/services/mtt-tournaments.js`:
  - El torneo se paga **UNA sola vez, cuando TODAS las mesas terminaron**.
    Podio global: sobrevivientes ordenados por fichas + orden global de
    eliminación.
  - **Recuperación al arrancar**: `recoverOrphanRegistrations()` reembolsa
    automáticamente las inscripciones `paid` de `tournament_registrations`
    (torneos que murieron con el reinicio del proceso) y notifica al jugador.
  - `refundGame` (`futures.js`) marca las inscripciones como `refunded`.
- `backend/server.js`: llama a la recuperación al arrancar.

### Reglas de poker (mejora pedida)
- `backend/pokerEngine.js`:
  - **Omaha (PLO)**: `getBestHandOmaha` — obligación de usar exactamente 2
    cartas del hoyo + 3 del tablero (60 combinaciones por jugador).
  - **Short Deck 6+**: ranking propio (Color > Full, Trío > Escalera), escalera
    baja A-6-5-4-3 y evaluación por modo; Hold'em sin cambios (regresión
    verificada).
- `backend/pokerGame.js`: `gameType` por mesa ('holdem' | 'omaha' | 'shortdeck'),
  **Omaha reparte 4 cartas**, Short Deck usa mazo de 36 (sin 2-5). El `gameType`
  viaja en el estado público para el frontend.
- `backend/pokerServer.js`: las mesas `omaha-05-1` y `shortdeck-10-20` usan su
  `gameType` real.
- **Baraja criptográfica**: Fisher-Yates con `crypto.randomInt` (antes
  `Math.random`).

### P1 — Seguridad de cuentas y códigos
- **Códigos criptográficos** (`utils/codes.js`, nuevo): 6 dígitos con
  `crypto.randomInt` en login, reset, retiro, transferencia, ID único y código
  de club.
- **Límite de intentos**: al 3.er fallo se BORRA el código de la BD en
  `verify-login-code`, `withdraw/verify`, `transfer/verify` y `reset-password`.
- **Logs del 2FA eliminados** (auth.js): el código ya no se imprime en consola
  ni se consultan todos los códigos del usuario para "debug".
- **IP real** (`utils/ip.js`): usa `req.ip` (respeta `trust proxy`), no el
  primer valor de `X-Forwarded-For` que el cliente puede falsificar.
- **Token interno sin fallback público** (`middlewares/internalAuth.js`):
  en producción el proceso NO arranca sin `INTERNAL_API_TOKEN` (fail-fast).
  Fuera de producción usa un valor derivado del JWT_SECRET.
- **UTC en toda la BD**: `NOW()` → `UTC_TIMESTAMP()` en wallet, clubs, user
  (pin/email_changed_at), games (reembolsos) y limpieza de sesiones.
- **Sesiones**: bloquear usuario / eliminar usuario / cambiar contraseña
  invalidan la sesión; `verifyToken` además comprueba `is_blocked` (JOIN).
- **PIN de pago**: cambiar el PIN exige el PIN actual; el frontend pide primero
  el actual (`Security.jsx` + `App.jsx`).
- **Secretos fuera del navegador**: `GET /admin/smtp-config` y
  `GET /admin/server-config` ya no devuelven `smtp_pass` ni
  `discord_client_secret` (devuelven `pass_configured` / `secret_configured`);
  el PUT interpreta campo vacío como "mantener el actual". `GET /clubs/my-club`,
  `/clubs/create` y `/clubs/join` ya no filtran `discord_client_secret`
  (columnas explícitas). `ServerConfig.jsx` muestra el aviso "dejar vacío para
  mantener".

### P2 — Calidad y repo
- **Mojibake normalizado** en `auth.js`, `wallet.js`, `admin.js` (110+ cadenas:
  "C¨®digo" → "Código", "contrase?a" → "contraseña", "ê" → "í"...).
- `.gitignore`: `node_modules/` activado, añade `*.rar`, `*BACKUP*`,
  `Nuevo documento de texto.txt` y excluye `.env` (conserva `.env.example`).
- **`backend/.env.example`** nuevo: documentación de TODAS las variables,
  incluidas las nuevas obligatorias `JWT_SECRET` e `INTERNAL_API_TOKEN`.
- Moderador ya no puede auto-otorgarse fichas de club (`clubs.js`).
- Mensajes de error sin detalles internos (system-status, Discord callback,
  register distingue duplicado 409 de error 500).
- Login ya no revela si el usuario existe (mensaje único "Credenciales invalidas").
- Bono de depósito: lectura de `wallet_settings` con `FOR UPDATE` (sin carrera).
- Anuncios por correo: título y mensaje escapados en HTML.
- `DELETE /admin/users/:id`: borrado en cascada de todas las tablas del usuario,
  corta su sesión y rechaza eliminar a un dueño de club sin gestionarlo antes.
- `internalPost` (motor → API) reintenta el cash-out 1 vez tras 5 s si la API
  estaba caída.

### Esquema de BD
- `backend/init_db.sql`: añadidas las tablas que **faltaban** y que el código
  usa: `shop_items`, `user_items`, `user_preferences`, `club_chip_tx`, más la
  semilla del estilo Clásico (gratis). Sin ellas, una instalación fresca
  fallaba en tienda y fichas de club.

## Pasos para aplicar en tu repo

1. Copia el contenido de `royalbet-fixes/` sobre la raíz del repo
   (o aplica `royalbet-fixes.patch`).
2. **Añade al .env del VPS** (obligatorio):
   ```
   INTERNAL_API_TOKEN=<valor aleatorio distinto de JWT_SECRET>
   ```
   Sin esta variable, en producción el proceso no arrancará.
3. Si tu BD de producción ya tiene las tablas de la tienda, no pasa nada:
   los CREATE son `IF NOT EXISTS`.
4. `npm ci` en backend y frontend, corre las 3 suites de tests, y despliega
   primero `server.js` y después `pokerServer.js` (ambos deben reiniciarse
   juntos: comparten el token interno y el nuevo endpoint).

## Pendiente recomendado (no incluido aquí)

- Code-splitting del bundle de 674 kB del frontend.
- UI de Omaha: el frontend ya recibe 4 cartas por jugador (los cuadritos de
  `PokerTable.jsx` las muestran, pero conviene ajustar el layout a 4 cartas).
- CI (GitHub Actions): `npm ci` + 3 suites + `vite build` en cada push.

# RoyalBet — Arreglos aplicados (rama Node-Royalbet)

Fecha: 1 de diciembre de 2026 · Base: commit `9496c4f` (tras tu limpieza de node_modules)

## 🆕 Entrega 2 — Visual de mesas, Omaha, rendimiento y CI (mismo día)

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

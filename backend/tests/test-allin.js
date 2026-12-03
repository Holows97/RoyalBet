// ============================================================
// TESTS DEL MOTOR: rondas cerradas por ALL-IN (sin re-preguntar)
// Escenario reportado: 2 jugadores, uno va all-in, el otro iguala
// con más fichas → el board debe correrse completo SIN volver a
// preguntarle (pasar/subir) al jugador con fichas sobrantes.
// Ejecutar: node tests/test-allin.js
// ============================================================
process.env.JWT_SECRET = 'test';

const path = require('path');

// ---------- Stub de la base de datos (antes de cargar servicios) ----------
const fakePool = {
  async query() { return [[]]; },
  async getConnection() {
    return {
      async query() { return [[]]; },
      async beginTransaction() {}, async commit() {}, async rollback() {},
      release() {},
    };
  },
};
const dbPath = path.resolve(__dirname, '../db.js');
require.cache[dbPath] = { id: dbPath, filename: dbPath, loaded: true, exports: fakePool };

// ---------- Mock de Socket.IO ----------
function makeMockIO() {
  return {
    to() { return { emit() {} }; },
    emit() {},
  };
}

const PokerTable = require('../pokerGame');

let passed = 0, failed = 0;
function check(name, cond) {
  if (cond) { passed++; console.log(`  ✅ ${name}`); }
  else { failed++; console.log(`  ❌ ${name}`); }
}

// Helper: conservación de fichas. En 'showdown' el bote YA se repartió entre
// los asientos (el reset del bote llega con el timer de la siguiente mano),
// así que ahí se suman solo los asientos; en el resto, asientos + bote.
function totalChips(t, expected, label) {
  const seated = t.seats.filter(Boolean).reduce((a, p) => a + p.chips, 0);
  const total = t.phase === 'showdown' ? seated : seated + t.pot;
  check(`${label}: fichas conservadas ${total} = ${expected}`, total === expected);
}

// ============================================================
console.log('\n=== TEST A: HU — all-in + igualación → el board corre sin más preguntas ===');
{
  const io = makeMockIO();
  const t = new PokerTable(io, { smallBlind: 5, bigBlind: 10, maxPlayers: 9, tableId: 't-allin-hu', isPractice: true });
  t.seat('sock-A', 1, 'Alice', 50, 0);   // dealer/SB
  t.seat('sock-B', 2, 'Bob', 500, 1);    // BB con más fichas

  check('Fase preflop', t.phase === 'preflop');
  check('Primer actor preflop es el SB (Alice)', t.currentTurn === 'sock-A');
  const r1 = t.action('sock-A', 'raise', 50);        // Alice all-in con 50
  check('Alice all-in (50)', r1.ok && t.seats[0].status === 'all-in' && t.seats[0].chips === 0);
  check('Turno en Bob para responder', t.currentTurn === 'sock-B');

  const r2 = t.action('sock-B', 'call', 0);          // Bob iguala (le sobran fichas)
  check('Bob iguala el all-in', r2.ok);
  // 🔥 EL ARREGLO: tras igualar, NO se le vuelve a preguntar a Bob;
  // el board se corre completo hasta el showdown de una vez.
  check('Fase = showdown inmediato (sin re-pregunta)', t.phase === 'showdown');
  check('currentTurn = null (nadie con la palabra)', t.currentTurn === null);
  check('Board completo (5 cartas)', t.communityCards.length === 5);
  totalChips(t, 550, 'HU all-in igualado');
}

// ============================================================
console.log('\n=== TEST B: HU — all-in por CALL (apuesta menor) → board corre ===');
{
  const io = makeMockIO();
  const t = new PokerTable(io, { smallBlind: 5, bigBlind: 10, maxPlayers: 9, tableId: 't-allin-call', isPractice: true });
  t.seat('sock-A', 1, 'Alice', 200, 0);  // dealer/SB (rica)
  t.seat('sock-B', 2, 'Bob', 30, 1);     // BB (corta)

  check('Primer actor preflop es el SB (Alice)', t.currentTurn === 'sock-A');
  let r = t.action('sock-A', 'call', 0);           // Alice iguala la ciega (10, quedan 190)
  check('Alice (SB) iguala', r.ok && t.seats[0].chips === 190);
  r = t.action('sock-B', 'check');                 // Bob (BB) checkea → flop
  check('Flop dealt', r.ok && t.phase === 'flop' && t.communityCards.length === 3);
  check('En el flop tiene la palabra Bob (BB)', t.currentTurn === 'sock-B');

  r = t.action('sock-B', 'raise', 20);             // Bob all-in con sus 20 restantes
  check('Bob all-in 20 en el flop', r.ok && t.seats[1].status === 'all-in' && t.seats[1].chips === 0);
  r = t.action('sock-A', 'call', 0);               // Alice (más fichas) iguala
  check('Alice iguala', r.ok);
  check('Showdown inmediato, sin re-preguntas', t.phase === 'showdown' && t.communityCards.length === 5);
  check('currentTurn = null', t.currentTurn === null);
  totalChips(t, 230, 'HU all-in por call');
}

// ============================================================
console.log('\n=== TEST C: 3 jugadores — el que NO actuó aún sí debe ser preguntado ===');
{
  const io = makeMockIO();
  const t = new PokerTable(io, { smallBlind: 5, bigBlind: 10, maxPlayers: 9, tableId: 't-allin-3p', isPractice: true });
  t.seat('sock-A', 1, 'Alice', 50, 0);
  t.seat('sock-B', 2, 'Bob', 500, 1);
  // La mano arranca con 2 (Alice/Bob): Alice (SB) foldea y Bob cobra el bote
  t.action('sock-A', 'fold');
  // Carol se sienta en plena mano → juega desde la próxima (como en el juego real)
  t.seat('sock-C', 3, 'Carol', 500, 2);
  t.resetAfterHand();          // (en producción lo hace el timer de la siguiente mano)
  t.startHand();               // mano de 3: dealer rota a 1 (Bob) → SB=Carol, BB=Alice

  check('Mano de 3 jugadores en preflop', t.phase === 'preflop');
  check('Primer actor es Bob (después de la ciega grande)', t.currentTurn === 'sock-B');
  let r = t.action('sock-B', 'raise', 100);
  check('Bob sube a 100', r.ok && t.currentBet === 100);
  const rBad = t.action('sock-A', 'raise', 110);   // además no es su turno aún
  check('Actuar fuera de turno se rechaza', !rBad.ok);
  // La acción sigue el orden horario desde quien subió: primero Carol, luego Alice
  check('Turno de Carol (horario)', t.currentTurn === 'sock-C');
  r = t.action('sock-C', 'call', 0);
  check('Carol iguala', r.ok);
  check('Turno de Alice (aún debe completar su ciega)', t.currentTurn === 'sock-A');
  r = t.action('sock-A', 'call', 0);               // Alice iguala all-in (50 en total)
  check('Alice all-in por call (50)', r.ok && t.seats[0].status === 'all-in');
  // 🔥 POKER REAL: Bob y Carol pueden SEGUIR apostando entre ellos (bote
  // paralelo) aunque Alice esté all-in — solo cuando quede UN jugador capaz
  // de apostar se corre el board sin más preguntas.
  check('Flop con acción para el bote paralelo (Carol primero)', t.phase === 'flop' && t.currentTurn === 'sock-C');
  r = t.action('sock-C', 'fold');
  check('Carol foldea → solo queda Bob con fichas → board corre a showdown', t.phase === 'showdown' && t.currentTurn === null && t.communityCards.length === 5);
  totalChips(t, 1050, '3 jugadores');
}

// ============================================================
console.log('\n=== TEST D: HU — all-in corto por call (la ciega conserva su opción) ===');
{
  const io = makeMockIO();
  const t = new PokerTable(io, { smallBlind: 5, bigBlind: 10, maxPlayers: 9, tableId: 't-allin-blind', isPractice: true });
  t.seat('sock-A', 1, 'Alice', 8, 0);    // dealer/SB con 8 fichas
  t.seat('sock-B', 2, 'Bob', 500, 1);    // BB

  check('Fase preflop y Alice tiene turno', t.phase === 'preflop' && t.currentTurn === 'sock-A');
  let r = t.action('sock-A', 'call', 0);      // Alice iguala all-in (5+3=8)
  check('Alice all-in por call (8)', r.ok && t.seats[0].status === 'all-in' && t.seats[0].chips === 0);
  // Bob (BB) aún tiene la OPCIÓN de la ciega (check o subir) — correcto en poker
  check('Bob recibe la opción de la ciega', t.currentTurn === 'sock-B');
  r = t.action('sock-B', 'check');
  check('Bob checkea → board corre → showdown', r.ok && t.phase === 'showdown' && t.communityCards.length === 5);
  totalChips(t, 508, 'all-in corto por call');
}

console.log(`\nResultado: ${passed} pasados, ${failed} fallados`);
process.exit(failed > 0 ? 1 : 0);

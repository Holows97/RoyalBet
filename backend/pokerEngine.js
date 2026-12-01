// pokerEngine.js — Evaluador de manos (Hold'em · Omaha · Short Deck 6+)
const VALUE_MAP = {
  '2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8, '9': 9,
  '10': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14
};

function parseCard(card) {
  const suit = card.slice(-1);
  const valueStr = card.slice(0, -1);
  return { value: VALUE_MAP[valueStr], suit, valueStr };
}

// 🔥 REGLAS: modo 'holdem' (ranking clásico) y 'shortdeck' (Short Deck 6+):
//   - En Short Deck el COLOR (flush) gana al FULL y el TRÍO gana a la ESCALERA.
//   - La escalera más baja es A-6-5-4-3 (el As juega bajo con el 6 alto de la escalera).
const RANK_NAMES_HOLDEM = {
  10: 'Escalera Real', 9: 'Escalera de Color', 8: 'Póker', 7: 'Full House',
  6: 'Color', 5: 'Escalera', 4: 'Trío', 3: 'Doble Pareja', 2: 'Pareja', 1: 'Carta Alta',
};
const RANK_NAMES_SHORTDECK = {
  10: 'Escalera Real', 9: 'Escalera de Color', 8: 'Póker', 7: 'Color',
  6: 'Full House', 5: 'Trío', 4: 'Escalera', 3: 'Doble Pareja', 2: 'Pareja', 1: 'Carta Alta',
};

function evaluate5(cards, mode = 'holdem') {
  const values = cards.map(c => c.value).sort((a, b) => b - a);
  const suits = cards.map(c => c.suit);
  const isFlush = suits.every(s => s === suits[0]);

  const uniqueVals = [...new Set(values)];
  let isStraight = false, straightHigh = 0;
  if (uniqueVals.length === 5) {
    if (uniqueVals[0] - uniqueVals[4] === 4) { isStraight = true; straightHigh = uniqueVals[0]; }
    else if (uniqueVals[0] === 14 && uniqueVals[1] === 5 && uniqueVals[4] === 2) { isStraight = true; straightHigh = 5; }
    // 🔥 SHORT DECK: escalera baja A-6-5-4-3 (no existe 5-high porque no hay 2-5)
    else if (mode === 'shortdeck' && uniqueVals[0] === 14 && uniqueVals[1] === 6 && uniqueVals[4] === 3) {
      isStraight = true; straightHigh = 6;
    }
  }

  const counts = {};
  values.forEach(v => (counts[v] = (counts[v] || 0) + 1));
  const groups = Object.entries(counts)
    .map(([v, c]) => ({ v: Number(v), c }))
    .sort((a, b) => b.c - a.c || b.v - a.v);

  const isRoyal = isFlush && isStraight && straightHigh === 14;
  const isStraightFlush = isFlush && isStraight;
  const isQuads = groups[0].c === 4;
  const isFullHouse = groups[0].c === 3 && groups[1].c === 2;
  const isTrips = groups[0].c === 3;
  const isTwoPair = groups[0].c === 2 && groups[1].c === 2;
  const isPair = groups[0].c === 2;

  const names = mode === 'shortdeck' ? RANK_NAMES_SHORTDECK : RANK_NAMES_HOLDEM;
  const mk = (rank, tiebreak) => ({ rank, name: names[rank], tiebreak });

  if (isRoyal) return mk(10, [14]);
  if (isStraightFlush) return mk(9, [straightHigh]);
  if (isQuads) return mk(8, [groups[0].v, groups[1].v]);

  if (mode === 'shortdeck') {
    // 🔥 SHORT DECK: Color > Full > Trío > Escalera
    if (isFlush) return mk(7, values);
    if (isFullHouse) return mk(6, [groups[0].v, groups[1].v]);
    if (isTrips) return mk(5, [groups[0].v, ...groups.slice(1).map(g => g.v)]);
    if (isStraight) return mk(4, [straightHigh]);
  } else {
    // 🔥 HOLD'EM: Full > Color > Escalera > Trío
    if (isFullHouse) return mk(7, [groups[0].v, groups[1].v]);
    if (isFlush) return mk(6, values);
    if (isStraight) return mk(5, [straightHigh]);
    if (isTrips) return mk(4, [groups[0].v, ...groups.slice(1).map(g => g.v)]);
  }

  if (isTwoPair) return mk(3, [groups[0].v, groups[1].v, groups[2].v]);
  if (isPair) return mk(2, [groups[0].v, ...groups.slice(1).map(g => g.v)]);
  return mk(1, values);
}

function compareHands(a, b) {
  if (a.rank !== b.rank) return a.rank - b.rank;
  const len = Math.max(a.tiebreak.length, b.tiebreak.length);
  for (let i = 0; i < len; i++) {
    const av = a.tiebreak[i] || 0, bv = b.tiebreak[i] || 0;
    if (av !== bv) return av - bv;
  }
  return 0;
}

function combinations(arr, k) {
  const res = [], combo = [];
  function helper(start) {
    if (combo.length === k) { res.push([...combo]); return; }
    for (let i = start; i < arr.length; i++) { combo.push(arr[i]); helper(i + 1); combo.pop(); }
  }
  helper(0);
  return res;
}

// 🔥 FIX #1: sentinel fresco (no compartido) para manos inválidas.
// Si se retornara el MISMO objeto en múltiples llamadas, mutar `.cards`
// de una llamada afectaría a todas las demás.
function makeNoHand() {
  return { rank: 0, name: 'Sin jugada', tiebreak: [], cards: [] };
}

function getBestHand(cards7, mode = 'holdem') {
  // 🔥 FIX #2: guard defensivo. Antes: si llegaba con < 5 cartas (o no-array),
  // combinations(parsed, 5) devolvía [], best quedaba null, y CUALQUIER acceso
  // posterior a best.cards / best.rank lanzaba TypeError y tumbaba el proceso
  // (sobre todo en showdown() cuando un jugador tenía cartas corruptas).
  if (!Array.isArray(cards7) || cards7.length < 5) {
    return makeNoHand();
  }

  const parsed = cards7.map(parseCard);
  let best = null;
  let bestCombo = null;
  for (const c of combinations(parsed, 5)) {
    const e = evaluate5(c, mode);
    if (!best || compareHands(e, best) > 0) {
      best = e;
      bestCombo = c;
    }
  }

  if (!best || !bestCombo) {
    return makeNoHand();
  }

  // 🔥 Guardamos las 5 cartas exactas que forman esta jugada
  best.cards = bestCombo.map(c => c.valueStr + c.suit);
  return best;
}

// 🔥 OMAHA (PLO): la mano DEBE usar exactamente 2 cartas del jugador y
// exactamente 3 de la comunidad. El evaluador de Hold'em mezcla libremente,
// así que Omaha necesita su propio recorrido: C(4,2) hoyos × C(5,3) tablero = 60
// combinaciones por jugador.
function getBestHandOmaha(holeCards, communityCards) {
  if (!Array.isArray(holeCards) || holeCards.length < 2 ||
      !Array.isArray(communityCards) || communityCards.length < 3) {
    return makeNoHand();
  }
  const hole = holeCards.map(parseCard);
  const community = communityCards.map(parseCard);
  let best = null;
  let bestCombo = null;
  for (const h of combinations(hole, 2)) {
    for (const c of combinations(community, 3)) {
      const e = evaluate5([...h, ...c], 'holdem');
      if (!best || compareHands(e, best) > 0) {
        best = e;
        bestCombo = [...h, ...c];
      }
    }
  }
  if (!best || !bestCombo) return makeNoHand();
  best.cards = bestCombo.map(c => c.valueStr + c.suit);
  return best;
}

function determineWinners(players, gameType = 'holdem') {
  // 🔥 FIX #3: guard para entrada vacía. Antes, evaluated[0].hand explotaba
  // si players venía vacío (race condition: todos foldearon justo cuando se
  // disparó showdown, o un leave() dejó active en 0 por un tick).
  if (!Array.isArray(players) || players.length === 0) {
    return { winners: [], all: [] };
  }

  const evaluated = players.map(p => {
    // 🔥 FIX #4: aceptar tanto `communityCards` (plural, lo que manda
    // pokerGame.js en showdown) como `communityCard` (singular, typo heredado).
    // Cualquier call-site externo (admin, replay, tests) con el singular también
    // funciona ahora en vez de crashear con "Cannot read properties of undefined".
    const community = Array.isArray(p.communityCards)
      ? p.communityCards
      : (Array.isArray(p.communityCard) ? p.communityCard : []);
    const holeCards = Array.isArray(p.cards) ? p.cards : [];

    // 🔥 REGLAS: Omaha usa exactamente 2 hoyos + 3 de la comunidad.
    let hand;
    if (gameType === 'omaha') {
      hand = getBestHandOmaha(holeCards, community);
    } else if (gameType === 'shortdeck') {
      hand = getBestHand([...holeCards, ...community], 'shortdeck');
    } else {
      hand = getBestHand([...holeCards, ...community], 'holdem');
    }

    return {
      ...p,
      hand
    };
  });

  evaluated.sort((a, b) => compareHands(b.hand, a.hand));
  const best = evaluated[0].hand;
  const winners = evaluated.filter(e => compareHands(e.hand, best) === 0);
  return { winners, all: evaluated };
}

module.exports = { getBestHand, getBestHandOmaha, determineWinners, compareHands, evaluate5 };

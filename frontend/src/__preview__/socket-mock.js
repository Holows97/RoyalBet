// 🔥 SOLO PREVIEW (fuera del repo entregado): reemplaza socket.io-client por un
// mock con una partida scriptada, para poder verificar el visual de la mesa
// sin backend ni base de datos.
// Parámetros por URL (los lee preview-main.jsx y los escribe en window.__PREVIEW__):
//   game=holdem|omaha|shortdeck   variante (define nº de cartas en mano)
//   freeze=waiting|preflop|flop|turn|river|showdown  congela la demo en esa fase
//   turn=me|other                 quién tiene el turno en preflop
//   seats=2..9                    jugadores sentados

const random = (arr) => arr[Math.floor(Math.random() * arr.length)];
// Pasos ordenados de la demo para poder congelarse en cualquiera de ellos
const STEPS = ['waiting', 'preflop', 'flop', 'turn', 'river', 'showdown'];

class MockSocket {
  constructor() {
    this.id = 'mock-socket-YO';
    this.connected = false;
    this._handlers = {};
    this._hand = 0;
    this._timers = [];
    this._state = null;
  }

  on(evt, cb) { (this._handlers[evt] = this._handlers[evt] || []).push(cb); return this; }
  _fire(evt, data) { (this._handlers[evt] || []).forEach(cb => cb(data)); }

  connect() {
    this.connected = true;
    setTimeout(() => this._fire('connect'), 250);
  }

  disconnect() { this._timers.forEach(clearTimeout); this._timers = []; }

  // 🔥 FIX (cartas duplicadas en el demo — el "doble 5 de diamantes"): BARAJA
  // ÚNICA POR MANO, igual que el motor real: el mazo se crea al iniciar la mano
  // y las cartas se REPARTEN (splice) sin reemplazo.
  _newDeck(opts) {
    const vals = opts.gameType === 'shortdeck' ? ['6','7','8','9','10','J','Q','K','A'] : ['2','3','4','5','6','7','8','9','10','J','Q','K','A'];
    const suits = ['♠','♥','♦','♣'];
    const deck = [];
    for (const v of vals) for (const s of suits) deck.push(v + s);
    for (let i = deck.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [deck[i], deck[j]] = [deck[j], deck[i]];
    }
    return deck;
  }
  _cards(opts, count) {
    if (!this._deck || this._deck.length < count) this._deck = this._newDeck(opts);
    return this._deck.splice(0, count);
  }

  _emitState(phase, extra = {}) {
    const s = { ...this._state, phase, ...extra };
    this._state = s;
    this._fire('tableUpdate', s);
  }

  _makeSeats(opts) {
    const names = ['Danyer97', 'LaProfe', 'ElCharcón', 'Majito_99', 'TonyCJ', 'Ruta45', 'ElFaraón', 'Pinina'];
    const n = Math.max(2, Math.min(9, opts.seats || 6));
    const seats = Array(9).fill(null);
    seats[0] = { socketId: this.id, userId: 1, username: opts.username || 'MiJugador', chips: 400, status: 'playing', currentBet: 0, avatar_url: '' };
    for (let i = 1; i < n; i++) {
      seats[i] = { socketId: `mock-socket-${i}`, userId: i + 1, username: names[i - 1], chips: 100 + ((i * 83) % 320), status: 'playing', currentBet: 0, avatar_url: '' };
    }
    return seats;
  }

  _frozen() { const o = window.__PREVIEW__ || {}; return o.freeze || ''; }
  _reached(step) {
    const fz = this._frozen();
    if (!fz) return true;
    return STEPS.indexOf(step) <= STEPS.indexOf(fz);
  }

  _startWaiting(opts) {
    // Limpiar timers de manos anteriores (evita doble fuego si el componente
    // se re-monta o llega un segundo join)
    this._timers.forEach(clearTimeout);
    this._timers = [];
    this._state = {
      seats: this._makeSeats(opts),
      communityCards: [], pot: 0, phase: 'waiting', currentTurn: null,
      currentBet: 0, minRaise: opts.gameType === 'shortdeck' ? 40 : 1, smallBlind: opts.gameType === 'shortdeck' ? 20 : 0.25,
      bigBlind: opts.gameType === 'shortdeck' ? 40 : 0.5, dealerIndex: 1,
      gameType: opts.gameType || 'holdem',
    };
    this._emitState('waiting');
    if (!this._frozen() || this._frozen() !== 'waiting') this._scheduleHand();
  }

  _scheduleHand() {
    this._timers.push(setTimeout(() => this._startHand(), 700));
  }

  _startHand() {
    const opts = window.__PREVIEW__ || {};
    this._deck = null; // baraja nueva en cada mano
    const holeCount = opts.gameType === 'omaha' ? 4 : 2;
    this._hand++;

    const seats0 = this._state.seats.map(p => p ? { ...p, status: 'playing', currentBet: 0 } : p);
    this._state = { ...this._state, seats: seats0, communityCards: [], pot: 0, currentBet: 0 };
    this._emitState('waiting', { dealerIndex: this._hand % 6 });

    // PREFLOP: reparto + ciegas
    this._timers.push(setTimeout(() => {
      if (!this._reached('preflop')) return;
      this._fire('yourCards', { cards: this._cards(opts, holeCount) });
      const sb = this._state.smallBlind, bb = this._state.bigBlind;
      const seats2 = this._state.seats.map(p => p ? { ...p, currentBet: 0 } : p);
      if (seats2[1]) seats2[1] = { ...seats2[1], currentBet: sb, chips: seats2[1].chips - sb };
      if (seats2[2]) seats2[2] = { ...seats2[2], currentBet: bb, chips: seats2[2].chips - bb };
      const myTurn = (opts.turn || 'me') === 'me';
      const nextTurn = myTurn ? this.id : (seats2[2]?.socketId || seats2[1]?.socketId || this.id);
      this._emitState('preflop', {
        seats: seats2, pot: sb + bb, currentBet: bb, minRaise: bb, currentTurn: nextTurn,
      });
    }, 800));

    const streetMs = 2400;
    // FLOP
    this._timers.push(setTimeout(() => {
      if (!this._reached('flop')) return;
      this._emitState('flop', {
        communityCards: this._cards(opts, 3), pot: this._state.pot + 30, currentTurn: null, currentBet: 0,
        seats: this._state.seats.map(p => p ? { ...p, currentBet: 0 } : p),
      });
    }, 800 + streetMs));
    // TURN
    this._timers.push(setTimeout(() => {
      if (!this._reached('turn')) return;
      this._emitState('turn', {
        communityCards: [...this._state.communityCards, ...this._cards(opts, 1)], pot: this._state.pot + 45, currentTurn: null,
        seats: this._state.seats.map(p => p ? { ...p, currentBet: 0 } : p),
      });
    }, 800 + streetMs * 2));
    // RIVER
    this._timers.push(setTimeout(() => {
      if (!this._reached('river')) return;
      this._emitState('river', {
        communityCards: [...this._state.communityCards, ...this._cards(opts, 1)], pot: this._state.pot + 60, currentTurn: null,
        seats: this._state.seats.map(p => p ? { ...p, currentBet: 0 } : p),
      });
    }, 800 + streetMs * 3));
    // SHOWDOWN
    this._timers.push(setTimeout(() => {
      if (!this._reached('showdown')) return;
      const opts2 = window.__PREVIEW__ || {};
      const holeCount2 = opts2.gameType === 'omaha' ? 4 : 2;
      const seated = this._state.seats.filter(Boolean).slice(0, 3);
      const hands = {};
      seated.forEach(p => { hands[p.username] = this._cards(opts2, holeCount2); });
      const winners = [{ username: seated[0].username, cards: hands[seated[0].username] }];
      this._fire('showdownResult', { winners, all: seated.map(p => ({ username: p.username, cards: hands[p.username] })) });
      this._emitState('showdown', { currentTurn: null });
    }, 800 + streetMs * 4));

    // Siguiente mano solo si NO hay freeze
    this._timers.push(setTimeout(() => {
      if (!this._frozen()) this._startHand();
    }, 800 + streetMs * 4 + 3200));
  }

  emit(evt, data, ack) {
    const opts = window.__PREVIEW__ || {};
    if (evt === 'join_practice_table' || evt === 'joinTableRoom') {
      this._startWaiting(opts);
      if (ack) ack({ ok: true });
      return;
    }
    if (evt === 'playerAction') {
      if (data.action === 'fold') {
        const seats = this._state.seats.map(p => p && p.socketId === this.id ? { ...p, status: 'folded', currentBet: 0 } : p);
        this._emitState(this._state.phase, { seats, currentTurn: null });
      } else if (data.action === 'raise') {
        const seats = this._state.seats.map(p => p && p.socketId === this.id ? { ...p, currentBet: data.amount, chips: Math.max(0, p.chips - data.amount) } : p);
        this._emitState(this._state.phase, { seats, pot: this._state.pot + Number(data.amount || 0), currentTurn: null });
      } else {
        this._emitState(this._state.phase, { currentTurn: null });
      }
      return;
    }
    if (evt === 'chatMessage') {
      this._fire('chatMessage', { user: 'MiJugador', text: data.text, type: 'user' });
      return;
    }
    if (evt === 'table:emote') {
      this._fire('table:emote', { userId: 1, username: 'MiJugador', emote: data.emote, ts: Date.now() });
      return;
    }
  }
}

let instance = null;
export function io() {
  if (!instance) { instance = new MockSocket(); instance.connect(); }
  return instance;
}
export default { io };

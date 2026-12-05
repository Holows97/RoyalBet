import { useState, useEffect, useRef, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { io } from 'socket.io-client';
import { API_URL, SOCKET_PRACTICE_URL, SOCKET_REAL_URL } from './config';
import { getSoundPrefs, setSoundPref, subscribeSoundPrefs } from './soundPrefs';

// ============================================================
// 🔥 EVALUADOR DE MANOS PARA EL FRONTEND 🔥
// ============================================================
const VALUE_MAP = { '2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8, '9': 9, '10': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14 };
const parseCard = (card) => { const suit = card.slice(-1); const valueStr = card.slice(0, -1); return { value: VALUE_MAP[valueStr], suit, valueStr }; };
// 🔥 REGLAS: evaluate5 con modo 'shortdeck' (Color > Full, Trío > Escalera,
// escalera baja A-6-5-4-3). Igual que el evaluador del backend (pokerEngine.js).
const RANK_NAMES = {
  10: 'Escalera Real', 9: 'Escalera de Color', 8: 'Póker', 7: 'Full House',
  6: 'Color', 5: 'Escalera', 4: 'Trío', 3: 'Doble Pareja', 2: 'Pareja', 1: 'Carta Alta',
};
const RANK_NAMES_SHORTDECK = {
  10: 'Escalera Real', 9: 'Escalera de Color', 8: 'Póker', 7: 'Color',
  6: 'Full House', 5: 'Trío', 4: 'Escalera', 3: 'Doble Pareja', 2: 'Pareja', 1: 'Carta Alta',
};
const evaluate5 = (cards, mode = 'holdem') => {
  const values = cards.map(c => c.value).sort((a, b) => b - a);
  const suits = cards.map(c => c.suit);
  const isFlush = suits.every(s => s === suits[0]);
  const uniqueVals = [...new Set(values)];
  let isStraight = false, straightHigh = 0;
  if (uniqueVals.length === 5) {
    if (uniqueVals[0] - uniqueVals[4] === 4) { isStraight = true; straightHigh = uniqueVals[0]; }
    else if (uniqueVals[0] === 14 && uniqueVals[1] === 5 && uniqueVals[4] === 2) { isStraight = true; straightHigh = 5; }
    else if (mode === 'shortdeck' && uniqueVals[0] === 14 && uniqueVals[1] === 6 && uniqueVals[4] === 3) { isStraight = true; straightHigh = 6; }
  }
  const counts = {}; values.forEach(v => (counts[v] = (counts[v] || 0) + 1));
  const groups = Object.entries(counts).map(([v, c]) => ({ v: Number(v), c })).sort((a, b) => b.c - a.c || b.v - a.v);
  const names = mode === 'shortdeck' ? RANK_NAMES_SHORTDECK : RANK_NAMES;
  const mk = (rank, tiebreak) => ({ rank, tiebreak, name: names[rank] });
  const isRoyal = isFlush && isStraight && straightHigh === 14;
  const isStraightFlush = isFlush && isStraight;
  const isQuads = groups[0].c === 4;
  const isFullHouse = groups[0].c === 3 && groups[1].c === 2;
  const isTrips = groups[0].c === 3;
  const isTwoPair = groups[0].c === 2 && groups[1].c === 2;
  const isPair = groups[0].c === 2;
  if (isRoyal) return mk(10, [14]);
  if (isStraightFlush) return mk(9, [straightHigh]);
  if (isQuads) return mk(8, [groups[0].v, groups[1].v]);
  if (mode === 'shortdeck') {
    if (isFlush) return mk(7, values);
    if (isFullHouse) return mk(6, [groups[0].v, groups[1].v]);
    if (isTrips) return mk(5, [groups[0].v, ...groups.slice(1).map(g => g.v)]);
    if (isStraight) return mk(4, [straightHigh]);
  } else {
    if (isFullHouse) return mk(7, [groups[0].v, groups[1].v]);
    if (isFlush) return mk(6, values);
    if (isStraight) return mk(5, [straightHigh]);
    if (isTrips) return mk(4, [groups[0].v, ...groups.slice(1).map(g => g.v)]);
  }
  if (isTwoPair) return mk(3, [groups[0].v, groups[1].v, groups[2].v]);
  if (isPair) return mk(2, [groups[0].v, ...groups.slice(1).map(g => g.v)]);
  return mk(1, values);
};
const compareHands = (a, b) => {
  if (a.rank !== b.rank) return a.rank - b.rank;
  const len = Math.max(a.tiebreak.length, b.tiebreak.length);
  for (let i = 0; i < len; i++) {
    const av = a.tiebreak[i] || 0, bv = b.tiebreak[i] || 0;
    if (av !== bv) return av - bv;
  }
  return 0;
};
const combinations = (arr, k) => {
  const res = [], combo = [];
  const helper = (start) => {
    if (combo.length === k) { res.push([...combo]); return; }
    for (let i = start; i < arr.length; i++) { combo.push(arr[i]); helper(i + 1); combo.pop(); }
  };
  helper(0);
  return res;
};
const getBestHandFrontend = (holeCards, communityCards, gameType = 'holdem') => {
  if (!holeCards || holeCards.length === 0) return null;
  const community = communityCards || [];
  // 🔥 REGLAS: Omaha usa EXACTAMENTE 2 cartas del jugador + 3 de la mesa;
  // Hold'em/Short Deck mezclan libremente. El ranking de Short Deck es distinto
  // (Color > Full, Trío > Escalera).
  if (gameType === 'omaha' && holeCards.length >= 2 && community.length >= 3) {
    const holeParsed = holeCards.map(parseCard);
    const commParsed = community.map(parseCard);
    let best = null, bestCombo = null;
    for (const h of combinations(holeParsed, 2)) {
      for (const c of combinations(commParsed, 3)) {
        const e = evaluate5([...h, ...c], 'holdem');
        if (!best || compareHands(e, best) > 0) { best = e; bestCombo = [...h, ...c]; }
      }
    }
    // 🔥 GUÍA DE MANO: devuelve también el NOMBRE de la jugada (p. ej. "Pareja")
    return bestCombo ? { cards: bestCombo.map(c => c.valueStr + c.suit), name: best.name } : null;
  }
  const allCards = [...holeCards, ...community];
  if (allCards.length < 5) return null;
  const mode = gameType === 'shortdeck' ? 'shortdeck' : 'holdem';
  const parsed = allCards.map(parseCard);
  let best = null; let bestCombo = null;
  for (const c of combinations(parsed, 5)) {
    const e = evaluate5(c, mode);
    if (!best || compareHands(e, best) > 0) { best = e; bestCombo = c; }
  }
  return bestCombo ? { cards: bestCombo.map(c => c.valueStr + c.suit), name: best.name } : null;
};

// ============================================================
// 🔥 MOTOR DE SONIDO SINTETIZADO (Web Audio API) 🔥
// ============================================================
const createSoundEngine = () => {
  let ctx = null;
  let masterVolume = 1;
  const getCtx = () => {
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
    }
    if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    return ctx;
  };
  const tone = (freq, dur, type = 'sine', vol = 0.08, delay = 0) => {
    const c = getCtx(); if (!c) return;
    try {
      const osc = c.createOscillator();
      const gain = c.createGain();
      osc.type = type;
      osc.frequency.value = freq;
      const t0 = c.currentTime + delay;
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(Math.max(vol * masterVolume, 0.0001), t0 + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(gain); gain.connect(c.destination);
      osc.start(t0); osc.stop(t0 + dur + 0.05);
    } catch (e) {}
  };
  const noise = (dur = 0.12, vol = 0.12) => {
    const c = getCtx(); if (!c) return;
    try {
      const size = Math.floor(c.sampleRate * dur);
      const buffer = c.createBuffer(1, size, c.sampleRate);
      const data = buffer.getChannelData(0);
      for (let i = 0; i < size; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / size, 2);
      const src = c.createBufferSource(); src.buffer = buffer;
      const filter = c.createBiquadFilter();
      filter.type = 'highpass'; filter.frequency.value = 800;
      const gain = c.createGain(); gain.gain.value = vol * masterVolume;
      src.connect(filter); filter.connect(gain); gain.connect(c.destination);
      src.start();
    } catch (e) {}
  };
  return {
    setVolume: (v) => { masterVolume = Math.max(0, Math.min(1, v)); },
    cardDeal:   () => { noise(0.15, 0.15); tone(1200, 0.05, 'triangle', 0.05); },
    chipBet:    () => { tone(2200, 0.04, 'square', 0.05); tone(2600, 0.04, 'square', 0.05, 0.05); tone(2400, 0.05, 'square', 0.04, 0.10); },
    turnAlert:  () => { tone(880, 0.15, 'sine', 0.10); tone(1320, 0.20, 'sine', 0.08, 0.18); },
    win:        () => { [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => tone(f, 0.35, 'triangle', 0.10, i * 0.10)); },
    lose:       () => { tone(392, 0.25, 'sine', 0.07); tone(261.63, 0.4, 'sine', 0.07, 0.22); },
    fold:       () => { noise(0.08, 0.10); },
    check:      () => { tone(600, 0.08, 'sine', 0.06); },
    call:       () => { tone(900, 0.07, 'sine', 0.07); tone(700, 0.08, 'sine', 0.05, 0.07); },
    click:      () => { tone(1000, 0.04, 'square', 0.04); },
    allIn:      () => { [400, 500, 600, 700, 800, 900].forEach((f, i) => tone(f, 0.12, 'sawtooth', 0.07, i * 0.04)); },
    levelUp:    () => { [659.25, 783.99, 987.77].forEach((f, i) => tone(f, 0.22, 'triangle', 0.09, i * 0.12)); },
    timeWarn:   () => { tone(1400, 0.06, 'square', 0.07); },
    eliminated: () => { [440, 349.23, 261.63].forEach((f, i) => tone(f, 0.3, 'sawtooth', 0.08, i * 0.16)); },
  };
};

// ============================================================
// 💾 HELPERS DE PERSISTENCIA (COMPATIBLES CON Settings.jsx) 💾
// ============================================================
const readRoyalSettings = () => {
  try { return JSON.parse(localStorage.getItem('royalbet_settings') || '{}'); }
  catch { return {}; }
};
const writeRoyalSettings = (updates) => {
  try {
    const current = readRoyalSettings();
    localStorage.setItem('royalbet_settings', JSON.stringify({ ...current, ...updates }));
  } catch {}
};

// ============================================================
// 🎉 COMPONENTE CONFETTI (para cuando ganas el showdown) 🎉
// ============================================================
const Confetti = () => {
  const pieces = useMemo(() => Array.from({ length: 50 }).map((_, i) => ({
    id: i,
    left: Math.random() * 100,
    delay: Math.random() * 0.6,
    duration: 1.6 + Math.random() * 1.6,
    color: ['#fbbf24', '#ef4444', '#00e676', '#3b82f6', '#ec4899', '#f97316'][i % 6],
    rotate: Math.random() * 360,
    size: 6 + Math.random() * 8,
  })), []);
  return (
    <div style={{ position: 'fixed', inset: 0, pointerEvents: 'none', zIndex: 99998, overflow: 'hidden' }}>
      {pieces.map(p => (
        <div
          key={p.id}
          style={{
            position: 'absolute',
            left: `${p.left}%`,
            top: '-20px',
            width: `${p.size}px`,
            height: `${p.size}px`,
            background: p.color,
            borderRadius: '2px',
            animation: `confettiFall ${p.duration}s ease-in ${p.delay}s forwards`,
            transform: `rotate(${p.rotate}deg)`,
          }}
        />
      ))}
    </div>
  );
};

// ============================================================
// 🔥 COMPONENTE PARA DIBUJAR LAS CARTAS CON ANIMACIÓN 3D 🔥
// ============================================================
// 🔥 TIENDA: estilos de cartas comprables (1-3 NTX-20) — visual de las cartas
const CARD_STYLES = {
  clasico:   { name: 'Clásico',       face: 'linear-gradient(135deg, #ffffff 0%, #e0e0e0 100%)', back: 'repeating-linear-gradient(45deg, #1a202c, #1a202c 10px, #2d3748 10px, #2d3748 20px)', border: '#555', textColor: null, glow: 'none' },
  neon:      { name: 'Neón',          face: 'linear-gradient(135deg, #0f172a 0%, #1e293b 100%)', back: 'repeating-linear-gradient(45deg, #0f172a, #0f172a 10px, #164e63 10px, #164e63 20px)', border: '#22d3ee', textColor: '#22d3ee', glow: '0 0 12px rgba(34,211,238,0.55)' },
  vintage:   { name: 'Vintage',       face: 'linear-gradient(135deg, #f5e6c8 0%, #e3cb9a 100%)', back: 'repeating-linear-gradient(45deg, #4a3728, #4a3728 10px, #6b4f3a 10px, #6b4f3a 20px)', border: '#8b6f47', textColor: null, glow: '0 4px 10px rgba(139,111,71,0.5)' },
  esmeralda: { name: 'Esmeralda',     face: 'linear-gradient(135deg, #ecfdf5 0%, #a7f3d0 100%)', back: 'repeating-linear-gradient(45deg, #022c22, #022c22 10px, #065f46 10px, #065f46 20px)', border: '#10b981', textColor: '#065f46', glow: '0 0 12px rgba(16,185,129,0.45)' },
  dorado:    { name: 'Dorado',        face: 'linear-gradient(135deg, #fffbeb 0%, #fde68a 100%)', back: 'repeating-linear-gradient(45deg, #422006, #422006 10px, #b45309 10px, #b45309 20px)', border: '#f59e0b', textColor: '#b45309', glow: '0 0 14px rgba(245,158,11,0.6)' },
  royal:     { name: 'Real Púrpura',  face: 'linear-gradient(135deg, #faf5ff 0%, #e9d5ff 100%)', back: 'repeating-linear-gradient(45deg, #2e1065, #2e1065 10px, #6d28d9 10px, #6d28d9 20px)', border: '#a855f7', textColor: '#6b21a8', glow: '0 0 14px rgba(168,85,247,0.55)' },
};

// 🔥 TIENDA: estilo activo del jugador (personal, por cuenta; todas las cartas
// de la mesa se dibujan con el estilo equipado en la Tienda)
let ACTIVE_CARD_STYLE = (typeof localStorage !== 'undefined' && localStorage.getItem('royalbet_card_style')) || 'clasico';
const setGlobalCardStyle = (styleKey) => {
  ACTIVE_CARD_STYLE = CARD_STYLES[styleKey] ? styleKey : 'clasico';
  try { localStorage.setItem('royalbet_card_style', ACTIVE_CARD_STYLE); } catch (e) {}
};

const PlayingCard = ({ cardString, width = '100px', height = '140px', style = {}, hidden = false, animate = false, reveal = false, styleKey }) => {
  if (!cardString && !hidden) return null;

  // 🔥 FIX (desborde de cartas): niveles por TAMAÑO NUMÉRICO, no por strings.
  // Antes una carta de 18px/32px/40px no entraba en la lista de tamaños
  // pequeños y recibía tipografía de carta grande → los caracteres se salían.
  const wNum = parseInt(width, 10) || 100;
  const isTiny = wNum <= 20;   // tooltips (18px), rivales en móvil (20px)
  const isSmall = wNum <= 50;  // showdown (32px), mis cartas y comunidad en móvil
  const radius = isTiny ? '2px' : '6px';
  const skin = CARD_STYLES[styleKey || ACTIVE_CARD_STYLE] || CARD_STYLES.clasico;

  let suit = '', rank = '', color = '#111';
  if (cardString) {
    suit = cardString.slice(-1);
    rank = cardString.slice(0, -1);
    if (suit === 's') suit = '♠';
    if (suit === 'h') suit = '♥';
    if (suit === 'd') suit = '♦';
    if (suit === 'c') suit = '♣';
    const isRed = suit === '♥' || suit === '♦';
    color = skin.textColor || (isRed ? '#d32f2f' : '#111');
  }

  const fontSizeRank = isTiny ? '0.5rem' : (isSmall ? '0.72rem' : '1.3rem');
  const fontSizeSuit = isTiny ? '0.45rem' : (isSmall ? '0.58rem' : '1.05rem');
  const padding = isTiny ? '1px' : (isSmall ? '2px 3px' : '5px 7px');

  const backFaceStyle = {
    position: 'absolute', width: '100%', height: '100%',
    backfaceVisibility: 'hidden',
    WebkitBackfaceVisibility: 'hidden',
    transform: 'rotateY(0deg)',
    background: skin.back,
    borderRadius: radius,
    border: `1px solid ${skin.border}`,
    boxShadow: '0 6px 12px rgba(0,0,0,0.8)',
    display: 'flex', justifyContent: 'center', alignItems: 'center',
  };

  const frontFaceStyle = {
    position: 'absolute', width: '100%', height: '100%',
    backfaceVisibility: 'hidden',
    WebkitBackfaceVisibility: 'hidden',
    transform: 'rotateY(180deg)',
    background: skin.face,
    borderRadius: radius,
    boxShadow: `0 8px 16px rgba(0,0,0,0.7), inset 0 0 0 1px rgba(0,0,0,0.1)${skin.glow !== 'none' ? `, ${skin.glow}` : ''}`,
    border: `1px solid ${skin.border}`,
    display: 'flex', flexDirection: 'column', justifyContent: 'space-between',
    padding,
    fontFamily: '"Arial", sans-serif',
    color,
    userSelect: 'none',
    overflow: 'hidden',
    lineHeight: 0.95,
  };

  const outerStyle = { width, height, ...style };
  const middleStyle = { width: '100%', height: '100%', animation: animate ? 'dealCard 0.4s ease-out forwards' : undefined };
  const flipperStyle = {
    width: '100%', height: '100%',
    position: 'relative',
    transformStyle: 'preserve-3d',
    transform: `perspective(1000px) rotateY(${hidden ? 0 : 180}deg)`,
    animation: reveal ? 'flipReveal 0.6s ease-out both' : undefined,
  };

  return (
    <div style={outerStyle}>
      <div style={middleStyle}>
        <div style={flipperStyle}>
          <div style={backFaceStyle}>
            <div style={{ width: '80%', height: '80%', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '2px' }} />
          </div>
          <div style={frontFaceStyle}>
            {cardString && (
              <>
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', lineHeight: 1 }}>
                  <span style={{ fontSize: fontSizeRank, fontWeight: '900' }}>{rank}</span>
                  <span style={{ fontSize: fontSizeSuit }}>{suit}</span>
                </div>
                {/* pips inferiores ELIMINADOS: estilo GoP — solo rank+suit
                    arriba-izquierda + figura central */}
                {!isTiny && (
                  <div style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', fontSize: isSmall ? '1.15rem' : '2.9rem', opacity: 0.85 }}>{suit}</div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

// ============================================================
// 🔥 POT UNIFICADO: marcador del bote con las fichas EN FILA al lado
// (hasta 2 filas de 6 fichas). Reemplaza al par "pill arriba + torre
// de fichas abajo" que se tapaba con las cartas comunitarias.
// ============================================================
const PotDisplay = ({ amount, isMobile }) => {
  const chipCount = Math.min(12, Math.max(1, Math.floor(amount / 10)));
  const colors = ['#e53935', '#1e88e5', '#43a047', '#fdd835'];
  const rows = [];
  for (let start = 0; start < chipCount; start += 6) {
    rows.push(Array.from({ length: Math.min(6, chipCount - start) }, (_, k) => {
      const i = start + k;
      return (
        <div key={i} style={{
          width: '16px', height: '16px', borderRadius: '50%',
          background: colors[i % colors.length],
          border: '2px dashed #fff',
          boxShadow: '0 2px 4px rgba(0,0,0,0.8), inset 0 0 4px rgba(0,0,0,0.4)',
          marginLeft: k > 0 ? '-9px' : '0',
          zIndex: k, position: 'relative',
        }} />
      );
    }));
  }
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: isMobile ? '6px' : '10px',
      flexDirection: isMobile ? 'column' : 'row',
      background: 'linear-gradient(180deg, rgba(17,17,17,0.97), rgba(10,10,10,0.97))',
      padding: isMobile ? '4px 18px' : '5px 16px',
      borderRadius: isMobile ? '16px' : '18px', border: '1px solid rgba(245,230,99,0.45)',
      boxShadow: '0 4px 10px rgba(0,0,0,0.8)',
    }}>
      {/* 🔥 CLUBGG (refs 4-dic): en móvil el pot es una píldora vertical
          "Bote total / monto" sin fichas dentro; escritorio conserva fichas */}
      {chipCount > 0 && !isMobile && (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '2px' }}>
          {rows.map((row, r) => (
            <div key={r} style={{ display: 'flex', alignItems: 'center' }}>{row}</div>
          ))}
        </div>
      )}
      {isMobile ? (
        <>
          <span style={{ color: '#9fb3c8', fontWeight: 'bold', fontSize: '0.6rem', letterSpacing: '0.5px', whiteSpace: 'nowrap' }}>Bote total</span>
          <span style={{ color: '#F5E663', fontWeight: '900', fontSize: '0.95rem', whiteSpace: 'nowrap', marginTop: '-3px' }}>{amount}</span>
        </>
      ) : (
        <span style={{ color: '#F5E663', fontWeight: 'bold', fontSize: '1.2rem', whiteSpace: 'nowrap' }}>Pot: {amount}</span>
      )}
    </div>
  );
};

// ============================================================
// 🔥 COMPONENTE VISUAL PARA LAS FICHAS (ESTILO CASINO REAL) 🔥
// ============================================================
const ChipStack = ({ amount, small = false, showLabel = true }) => {
  if (amount <= 0) return null;

  const chipCount = Math.min(small ? 5 : 8, Math.max(1, Math.floor(amount / 10)));
  const colors = ['#e53935', '#1e88e5', '#43a047', '#fdd835'];
  const chipSize = small ? '20px' : '26px';

  const chips = [];
  for (let i = 0; i < chipCount; i++) {
    chips.push(
      <div key={i} style={{
        width: chipSize, height: chipSize,
        borderRadius: '50%',
        background: colors[i % colors.length],
        border: small ? '2px dashed #fff' : '3px dashed #fff',
        boxShadow: '0 4px 8px rgba(0,0,0,0.8), inset 0 0 6px rgba(0,0,0,0.4), 0 0 0 1px rgba(0,0,0,0.3)',
        marginTop: i > 0 ? `-${small ? '15px' : '20px'}` : '0',
        position: 'relative',
        zIndex: i
      }} />
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', pointerEvents: 'none', animation: 'popIn 0.3s ease-out' }}>
      <div style={{ display: 'flex', flexDirection: 'column-reverse', alignItems: 'center' }}>
        {chips}
      </div>
      {showLabel && (
        <div style={{
          background: 'linear-gradient(180deg, rgba(20,20,20,0.95), rgba(0,0,0,0.95))',
          color: '#fdd835',
          padding: small ? '1px 8px' : '2px 10px',
          borderRadius: '12px',
          fontSize: small ? '0.72rem' : '0.85rem',
          fontWeight: '900',
          marginTop: '5px',
          border: '1px solid #fdd835',
          boxShadow: '0 2px 6px rgba(0,0,0,0.9), inset 0 1px 0 rgba(255,255,255,0.1)',
          whiteSpace: 'nowrap'
        }}>
          {amount}
        </div>
      )}
    </div>
  );
};

// ============================================================
// 🔥 ICONOS SVG PARA EL MENÚ 🔥
// ============================================================
const Icons = {
  Back: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M19 12H5M12 19l-7-7 7-7"/></svg>,
  Exit: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>,
  Refresh: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M23 4v6h-6M1 20v-6h6"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/></svg>,
  Fullscreen: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>,
  Chip: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a0aec0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/></svg>,
  Keyboard: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a0aec0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M6 8h.01M10 8h.01M14 8h.01M18 8h.01M6 12h.01M10 12h.01M14 12h.01M18 12h.01M6 16h.01M10 16h.01M14 16h.01M18 16h.01"/></svg>,
  Document: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a0aec0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/><polyline points="10 9 9 9 8 9"/></svg>,
  Share: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a0aec0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><polyline points="16 6 12 2 8 6"/><line x1="12" y1="2" x2="12" y2="15"/></svg>,
  Sound: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a0aec0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>,
  Settings: () => <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a0aec0" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>,
  ChevronRight: () => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#718096" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="9 18 15 12 9 6"/></svg>
};

// ============================================================
// 🔥 CONFIGURACIÓN DE ASIENTOS: 9-max 🔥
// ============================================================
const SEAT_COUNT = 9;

const seatPositions = [
  // 🔥 VISUAL (4-dic PM): el asiento 0 (el mío) BAJA al borde inferior del paño
  // — las cartas cuelgan sobre el borde de madera, bien visibles (petición
  // del usuario: "bajar aún más las cartas")
  { bottom: '-2%', left: '50%', transform: 'translateX(-50%)' },
  { bottom: '0%',   right: '20%' },
  { bottom: '20%',  right: '0%' },
  { top: '20%',     right: '0%' },
  { top: '0%',      right: '20%' },
  { top: '-6%',     left: '50%', transform: 'translateX(-50%)' },
  { top: '0%',      left: '20%' },
  { top: '20%',     left: '0%' },
  { bottom: '20%',  left: '0%' },
];

const betPositions = [
  // 🔥 FIX: la apuesta del asiento 0 (YO, abajo-centro) estaba centrada sobre el
  // avatar y la píldora quedaba DETRÁS de él. Ahora va arriba-izquierda,
  // despejada del avatar y del board (como la de Gildarts en tus capturas).
  { bottom: '26%', left: '38%', transform: 'translateX(-50%)' },
  { bottom: '20%', right: '28%' },
  { bottom: '35%', right: '12%' },
  { top: '35%',    right: '12%' },
  { top: '20%',    right: '28%' },
  { top: '12%',    left: '50%', transform: 'translateX(-50%)' },
  { top: '20%',    left: '28%' },
  { top: '35%',    left: '12%' },
  { bottom: '35%', left: '12%' },
];

// 🔥 MÓVIL: posiciones propias de pantallas pequeñas. MI asiento (visualIndex 0)
// pasa a ARRIBA-CENTRO: las cartas fijas y el panel de acciones viven abajo,
// así mis cartas nunca tapan mi avatar ni mi nombre. Los rivales completan el
// círculo dejando libre la franja inferior.
const mobileSeatPositions = [
  // 🔥 CLUBGG (refs WhatsApp 4-dic): MI asiento pasa a ABAJO-IZQUIERDA (solo la
  // caja de nombre/fichas; mis cartas viven en el holder fijo junto al borde),
  // y los rivales ocupan el arco superior y los laterales dejando libre mi
  // esquina inferior-izquierda — como en las capturas de ClubGG.
  { bottom: '12%', left: '40%' },                                 // 0 · YO (sobre el panel, derecha del holder)
  { top: '0%',     right: '24%' },                                // 1
  { top: '20%',    right: '3%' },                                 // 2
  { top: '42%',    right: '3%' },                                 // 3
  { top: '64%',    right: '3%' },                                 // 4
  { bottom: '8%',  right: '22%' },                                // 5 (nombre sobre el avatar)
  { top: '64%',    left: '3%' },                                  // 6
  { top: '42%',    left: '3%' },                                  // 7
  { top: '10%',    left: '34%' },                                 // 8 (arco superior-izquierdo, junto a la insignia)
];
const mobileBetPositions = [
  // 🔥 CLUBGG: re-mapeadas a los nuevos asientos (ninguna cae tras caja de
  // nombre, avatar, abanico de cartas ni sobre el pot — verificado 360×800)
  { bottom: '30%', left: '26%' },                                 // apuesta del YO (v0, abajo-izquierda)
  { top: '12%',    right: '28%' },                                // v1: bajo su nombre ✓
  { top: '44%',    right: '34%' },                                // v2: hacia el centro ✓
  { top: '54%',    right: '26%' },                                // v3 ✓
  { top: '56%',    right: '30%' },                                // v4: entre su avatar y el centro
  { bottom: '30%', right: '34%' },                                // v5: sobre su avatar, hacia el centro
  { top: '56%',    left: '30%' },                                 // v6 (espejo de v4)
  { top: '54%',    left: '26%' },                                 // v7 (espejo de v3)
  { top: '44%',    left: '34%' },                                 // v8 (espejo de v2)
];

// 🔥 (4-dic PM): ABANICOS ORIENTADOS AL CENTRO — las cartas ocultas de cada
// rival se colocan ENTRE su avatar y el centro de la mesa (no encima), para
// que con 9 jugadores nunca se superpongan con el avatar del vecino.
const mobileFanOffsets = [
  { top: '-20px', left: '50%', transform: 'translateX(-50%)' },   // v0 (yo: sin abanico, por si acaso)
  { top: '80px',  left: '50%', transform: 'translateX(-50%)' },   // v1 (arriba) → hacia el centro, tras su nombre
  { right: '54px', top: '50%', transform: 'translateY(-50%)' },   // v2 (derecha) → hacia el centro
  { right: '54px', top: '50%', transform: 'translateY(-50%)' },   // v3 (derecha)
  { right: '54px', top: '50%', transform: 'translateY(-50%)' },   // v4 (derecha-baja)
  { top: '-46px', left: '50%', transform: 'translateX(-50%)' },   // v5 (abajo, nombre arriba) → por encima del nombre
  { left: '54px',  top: '50%', transform: 'translateY(-50%)' },   // v6 (izquierda-baja)
  { left: '54px',  top: '50%', transform: 'translateY(-50%)' },   // v7 (izquierda)
  { top: '80px',  left: '50%', transform: 'translateX(-50%)' },   // v8 (arco sup-izq) → hacia el centro, tras su nombre
];
const desktopFanOffsets = [
  { top: '-40px', left: '50%', transform: 'translateX(-50%)' },   // v0 (yo, abajo) → al centro
  { top: '-40px', left: '50%', transform: 'translateX(-50%)' },   // v1 (abajo-derecha)
  { right: '80px', top: '50%', transform: 'translateY(-50%)' },   // v2 (derecha)
  { right: '80px', top: '50%', transform: 'translateY(-50%)' },   // v3 (derecha-alta)
  { top: '110px', left: '50%', transform: 'translateX(-50%)' },   // v4 (arriba-derecha) → tras su nombre
  { top: '110px', left: '50%', transform: 'translateX(-50%)' },   // v5 (arriba-centro)
  { top: '110px', left: '50%', transform: 'translateX(-50%)' },   // v6 (arriba-izquierda)
  { left: '80px',  top: '50%', transform: 'translateY(-50%)' },   // v7 (izquierda-alta)
  { left: '80px',  top: '50%', transform: 'translateY(-50%)' },   // v8 (izquierda)
];

// ============================================================
// 🎯 COMPONENTE PRINCIPAL
// ============================================================
// 🔥 MULTIMESA: isFocused = esta mesa es la visible (sonido completo).
// Las mesas en segundo plano NO reproducen efectos, solo aviso de turno
// si "Alertas multimesa" está activado (Ajustes → Sonido).
export default function PokerTable({ user, onExit, tableConfig, onMinimize, isFocused = true, onTurnStatus }) {
  const socketRef = useRef(null);
  const table = tableConfig?.tableData ?? tableConfig ?? {};
  const isPractice = table.isPractice === true;
  // 🔥 MTT: soporte de mesas de torneo (multimesa)
  const isTournament = table.isTournament === true || table.isTournament === 1;
  const tournamentGameId = table.gameId || null;
  const tableName = table.name || "OMAHA";
  const tableId = table.id || 'omaha-05-1';
  const onExitRef = useRef(onExit);
  useEffect(() => { onExitRef.current = onExit; }, [onExit]);
  const isFocusedRef = useRef(isFocused);
  useEffect(() => { isFocusedRef.current = isFocused; }, [isFocused]);
  const onTurnStatusRef = useRef(onTurnStatus);
  useEffect(() => { onTurnStatusRef.current = onTurnStatus; }, [onTurnStatus]);

  // 🔥 MÓVIL: detección responsive para rediseñar la mesa en pantallas pequeñas
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== 'undefined' && window.matchMedia('(max-width: 820px)').matches
  );
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 820px)');
    const onChange = (e) => setIsMobile(e.matches);
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else mq.addListener(onChange);
    return () => {
      if (mq.removeEventListener) mq.removeEventListener('change', onChange);
      else mq.removeListener(onChange);
    };
  }, []);

  // ============================================================
  // 🎵 ESTADOS DE SONIDO Y EFECTOS (paso 1)
  // ============================================================
  const soundEngineRef = useRef(null);
  const soundStateRef = useRef({ communityCount: 0, currentTurn: null, totalBets: 0, phase: 'waiting' });
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);

  // 🔊 SONIDO: estado inicial desde la fuente única (soundPrefs)
  const [soundPrefs, setSoundPrefs] = useState(() => getSoundPrefs());
  const { efectosSonoros: soundEnabled, volume, alertasMultimesa } = soundPrefs;
  const [animationsEnabled, setAnimationsEnabled] = useState(() => getSoundPrefs().animations);
  const soundEnabledRef = useRef(soundEnabled);
  useEffect(() => { soundEnabledRef.current = soundEnabled; }, [soundEnabled]);
  const alertasMultimesaRef = useRef(alertasMultimesa);
  useEffect(() => { alertasMultimesaRef.current = alertasMultimesa; }, [alertasMultimesa]);

  const [state, setState] = useState({
    seats: Array(SEAT_COUNT).fill(null),
    communityCards: [], pot: 0, phase: 'waiting', currentTurn: null,
    currentBet: 0, minRaise: 10, smallBlind: 0.25, bigBlind: 0.5,
  });
  const [myCards, setMyCards] = useState([]);
  const [mySocketId, setMySocketId] = useState(null);

  // 🔥 REGLAS: tipo de juego de la mesa (holdem | omaha | shortdeck). Lo manda
  // el estado público del motor; Omaha reparte 4 cartas en mano y exige usar
  // exactamente 2 de ellas + 3 de la mesa.
  const gameType = ['holdem', 'omaha', 'shortdeck'].includes(state.gameType || table.gameType)
    ? (state.gameType || table.gameType) : 'holdem';
  const isOmaha = gameType === 'omaha';
  const isShortDeck = gameType === 'shortdeck';
  const holeCardsCount = isOmaha ? 4 : 2;
  const gameTypeLabel = isOmaha ? 'OMAHA · 4 cartas' : (isShortDeck ? 'SHORT DECK 6+' : "HOLD'EM");

  // 🔥 TIENDA: estilo de cartas equipado + emojis comprados para usar en la mesa
  const [cardStyleState, setCardStyleState] = useState(ACTIVE_CARD_STYLE);
  const [ownedEmotes, setOwnedEmotes] = useState([]);
  const [showEmotePicker, setShowEmotePicker] = useState(false);
  const [emoteBubbles, setEmoteBubbles] = useState([]);
  const sendEmote = (emote) => {
    setShowEmotePicker(false);
    socketRef.current?.emit('table:emote', { emote });
  };

  // 🔥 TIENDA: cargar el estilo de cartas equipado y el inventario de emojis
  useEffect(() => {
    const token = localStorage.getItem('token');
    if (!token) return;
    fetch(`${API_URL}/api/shop/equipped`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (d?.style) { setGlobalCardStyle(d.style); setCardStyleState(d.style); } })
      .catch(() => {});
    fetch(`${API_URL}/api/shop/inventory`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.ok ? r.json() : null)
      .then(items => { if (Array.isArray(items)) setOwnedEmotes(items.filter(i => i.item_type === 'emote')); })
      .catch(() => {});
  }, []);
  const [error, setError] = useState('');
  const [winnerMsg, setWinnerMsg] = useState('');
  const [blindMsg, setBlindMsg] = useState('');
  const [raiseAmount, setRaiseAmount] = useState(0.5);
  const [showManualBet, setShowManualBet] = useState(false);
  // 🔥 FIX (capturas 3-dic): altura REAL del panel de acciones para posicionar
  // las cartas fijas del móvil encima de él (el bottom fijo de 172px las dejaba
  // DETRÁS del panel en teléfonos con panel más alto → cartas invisibles)
  const [panelH, setPanelH] = useState(176);
  const actionPanelRef = useRef(null);
  useEffect(() => {
    const el = actionPanelRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => setPanelH(el.getBoundingClientRect().height || 176);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    window.addEventListener('resize', measure);
    return () => { ro.disconnect(); window.removeEventListener('resize', measure); };
  }, []);
  const [userBalance, setUserBalance] = useState(0);
  const [turnTime, setTurnTime] = useState(50);
  const [showdownData, setShowdownData] = useState(null);
  // 🔥 MÓVIL: el chat arranca CERRADO (antes abría el cajón a pantalla completa
  // tapando la mesa al entrar; en escritorio sí inicia abierto).
  const [isChatOpen, setIsChatOpen] = useState(!isMobile);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [chatMessages, setChatMessages] = useState([{ user: 'Sistema', text: 'Bienvenido a RoyalBET.', type: 'system' }]);
  const [chatInput, setChatInput] = useState('');
  const [handHistory, setHandHistory] = useState(null);
  // 🔥 (4-dic PM): HISTORIAL COMPLETO — lista acumulada de las manos terminadas
  const [handHistoryList, setHandHistoryList] = useState([]);
  const chatEndRef = useRef(null);
  const [showBuyInModal, setShowBuyInModal] = useState(false);
  const [selectedSeat, setSelectedSeat] = useState(null);
  const [buyInAmount, setBuyInAmount] = useState(0);

  const [isBuyingIn, setIsBuyingIn] = useState(false);

  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [showExitConfirm, setShowExitConfirm] = useState(false);

  const [showBustModal, setShowBustModal] = useState(false);
  const [isSpectatorMode, setIsSpectatorMode] = useState(false);
  // 🔥 MTT: podio final del torneo
  const [tournamentFinished, setTournamentFinished] = useState(null);
  const [mttInfo, setMttInfo] = useState({ blindLevel: 1, smallBlind: 25, bigBlind: 50 });

  const buyInLimits = table?.buyInLimit?.split(' - ') || ['20', '100'];
  const minBuyIn = isPractice ? 0 : Number(buyInLimits[0]);
  const maxBuyIn = isPractice ? 400 : Number(buyInLimits[1]);

  // ============================================================
  // 🎵 INICIALIZACIÓN DEL MOTOR DE SONIDO + DESBLOQUEO + PERSISTENCIA
  // ============================================================
  useEffect(() => {
    soundEngineRef.current = createSoundEngine();
  }, []);

  useEffect(() => {
    if (soundEngineRef.current) soundEngineRef.current.setVolume(soundEnabled ? volume : 0);
  }, [volume, soundEnabled]);

  // 🔊 SUSCRIPCIÓN a la fuente única de sonido: los cambios hechos en
  // Ajustes (o en otra mesa) se aplican al instante aquí, sin recargar.
  useEffect(() => {
    const unsub = subscribeSoundPrefs((prefs) => {
      setSoundPrefs(prefs);
      try { localStorage.setItem('poker_animations', String(prefs.animations)); } catch (e) {}
      setAnimationsEnabled(prefs.animations);
    });
    return unsub;
  }, []);

  // Desbloqueo del AudioContext en el primer gesto del usuario
  useEffect(() => {
    const unlock = () => {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (AC) {
          const c = new AC();
          if (c.state === 'suspended') c.resume();
          c.close();
        }
      } catch (e) {}
      document.removeEventListener('pointerdown', unlock);
      document.removeEventListener('keydown', unlock);
    };
    document.addEventListener('pointerdown', unlock, { once: true });
    document.addEventListener('keydown', unlock, { once: true });
    return () => {
      document.removeEventListener('pointerdown', unlock);
      document.removeEventListener('keydown', unlock);
    };
  }, []);

  // 🎯 Disparadores de sonido basados en cambios de estado
  // 🔥 MULTIMESA: solo la mesa ENFOCADA suena; una mesa en segundo plano
  // únicamente avisa con turnAlert si "Alertas multimesa" está activado.
  useEffect(() => {
    const totalBets = state.seats.reduce((s, p) => s + (p?.currentBet || 0), 0);
    const foldedCount = state.seats.filter(p => p?.status === 'folded').length;
    const allInCount = state.seats.filter(p => p?.status === 'all-in').length;
    const prev = soundStateRef.current;
    const eng = soundEngineRef.current;

    const myTurnStarted = state.currentTurn === mySocketId && prev.currentTurn !== mySocketId && state.currentTurn !== null;

    // Mesa en SEGUNDO PLANO: solo alerta de turno (si el usuario la tiene activada)
    if (!isFocusedRef.current) {
      if (myTurnStarted && soundEnabled && alertasMultimesa && eng) {
        try { eng.turnAlert(); } catch (e) {}
      }
      soundStateRef.current = {
        communityCount: state.communityCards.length,
        currentTurn: state.currentTurn,
        totalBets,
        phase: state.phase,
        foldedCount,
        allInCount,
      };
      return;
    }

    if (soundEnabled && eng) {
      // Cartas comunitarias nuevas
      if (state.communityCards.length > prev.communityCount) {
        const diff = state.communityCards.length - prev.communityCount;
        for (let i = 0; i < diff; i++) setTimeout(() => eng.cardDeal(), i * 120);
      }
      // Fichas apostadas
      if (totalBets > prev.totalBets + 0.01) eng.chipBet();
      // 🔊 NUEVO: alguien pasó (fold)
      if (foldedCount > prev.foldedCount) eng.fold();
      // 🔊 NUEVO: alguien se fue all-in
      if (allInCount > prev.allInCount) eng.allIn();
      // Es mi turno
      if (myTurnStarted) eng.turnAlert();
      // Showdown: fanfarria SI gano, tono descendente si no (🔥 FIX del bug que sonaba igual)
      if (state.phase === 'showdown' && prev.phase !== 'showdown') {
        const winners = showdownData?.winners || [];
        const iWin = winners.some(w => w.username === user.username);
        if (iWin) eng.win();
        else eng.lose();
      }
    }

    soundStateRef.current = {
      communityCount: state.communityCards.length,
      currentTurn: state.currentTurn,
      totalBets,
      phase: state.phase,
      foldedCount,
      allInCount,
    };
  }, [state, mySocketId, soundEnabled, showdownData, user.username]);

  // 🔊 NUEVO: sonido al subir las ciegas
  useEffect(() => {
    if (soundEnabled && state.blindLevel && state.blindLevel > (mttInfo.blindLevel || 1)) {
      soundEngineRef.current?.levelUp();
    }
    setMttInfo(prev => ({
      ...prev,
      blindLevel: state.blindLevel ?? prev.blindLevel,
      smallBlind: state.smallBlind ?? prev.smallBlind,
      bigBlind: state.bigBlind ?? prev.bigBlind,
    }));
  }, [state.blindLevel, state.smallBlind, state.bigBlind]);

  // Toggles y helpers — 🔊 ahora escriben en la fuente única (soundPrefs)
  // para que Ajustes y las demás mesas se sincronicen al instante.
  const toggleSound = () => {
    const next = !soundEnabled;
    setSoundPref('efectosSonoros', next);
    if (next && soundEngineRef.current) setTimeout(() => soundEngineRef.current.turnAlert(), 120);
  };
  const toggleAnimations = () => setSoundPref('animations', !animationsEnabled);
  const handleVolumeChange = (v) => {
    setSoundPref('volume', v);
    if (soundEngineRef.current) soundEngineRef.current.setVolume(soundEnabled ? v : 0);
  };
  const playSound = (key) => {
    if (soundEnabled && soundEngineRef.current && soundEngineRef.current[key]) {
      try { soundEngineRef.current[key](); } catch (e) {}
    }
  };

  // ============================================================
  // ⏱️ TEMPORIZADOR DE TURNO
  // ============================================================
  useEffect(() => {
    if (!state.currentTurn) { setTurnTime(50); return; }
    setTurnTime(50);
    const interval = setInterval(() => {
      setTurnTime(prev => { if (prev <= 1) { clearInterval(interval); return 0; } return prev - 1; });
    }, 1000);
    return () => clearInterval(interval);
  }, [state.currentTurn]);

  const mySeatIndex = state.seats.findIndex(p => p !== null && p.socketId === mySocketId);
  const me = mySeatIndex !== -1 ? state.seats[mySeatIndex] : null;
  const isMyTurn = state.currentTurn === mySocketId && me?.status === 'playing';
  const toCall = me ? Math.max(0, state.currentBet - me.currentBet) : 0;

  // 🔊 MULTIMESA: avisar a la barra multimesa cuando es (o deja de ser) mi turno
  useEffect(() => {
    onTurnStatusRef.current && onTurnStatusRef.current(isMyTurn);
  }, [isMyTurn]);

  const minValidRaise = Math.max(state.currentBet + state.minRaise, state.bigBlind);
  const actualRaiseAmount = Math.max(raiseAmount, minValidRaise);

  useEffect(() => { chatEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [chatMessages]);

  useEffect(() => {
    if (isMyTurn) {
      setShowManualBet(false);
      setRaiseAmount(minValidRaise);
    }
  }, [state.currentTurn, isMyTurn, minValidRaise]);

  // 🔊 NUEVO: aviso sonoro cuando quedan pocos segundos en mi turno
  useEffect(() => {
    if (isMyTurn && soundEnabled && turnTime > 0 && turnTime <= 5) {
      soundEngineRef.current?.timeWarn();
    }
  }, [turnTime, isMyTurn, soundEnabled]);

  // ============================================================
  // 🔌 SOCKET
  // ============================================================
  useEffect(() => {
    const isLocal = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
    // 🔥 MTT: las mesas de torneo viven en el SERVIDOR PRINCIPAL (misma conexión que la práctica)
    let socketUrl = (isPractice || isTournament) ? (isLocal ? 'http://localhost:3000' : '') : (isLocal ? 'http://localhost:3001' : '');
    let socketPath = (isPractice || isTournament) ? '/socket.io' : (isLocal ? '/socket.io' : '/poker/socket.io');

    const token = localStorage.getItem('token');
    const socket = io(socketUrl, {
      path: socketPath,
      auth: { token: token },
      query: { token: token }
    });

    socketRef.current = socket;

    socket.on('connect', () => {
      setMySocketId(socket.id);
      if (isTournament) {
        // 🔥 MTT: conectar a mi mesa de torneo asignada por el servidor
        // 🔥 MULTIMESA: enviamos también tableId para apuntar a la mesa correcta
        socket.emit('join_tournament_table', { gameId: tournamentGameId, tableId });
      } else {
        socket.emit('joinTableRoom', tableId);
        if (isPractice) {
          if (!isSpectatorMode) socket.emit('join_practice_table', { id: user.id, username: user.username, avatar_url: user.avatar_url });
        } else {
          socket.emit('reconnect_player', { userId: user.id, tableId, username: user.username });
        }
      }
    });

    socket.on('tableUpdate', (s) => {
      setState(s);
      if (s.lastHandHistory) setHandHistory(s.lastHandHistory);
      if (s.phase !== 'showdown') setShowdownData(null);

      // 🔥 MTT: detectar si fui ELIMINADO (la mesa ya no tiene mi silla)
      if (isTournament) {
        const stillSeated = s.seats?.some(p => p && p.userId === user.id);
        if (!stillSeated && !isSpectatorMode) {
          setIsSpectatorMode(true);
          setShowBustModal(true);
          if (soundEnabledRef.current && soundEngineRef.current) {
            try { soundEngineRef.current.eliminated(); } catch (e) {}
          }
        }
      }
    });

    socket.on('table_update', (data) => {
      const newSeats = Array(SEAT_COUNT).fill(null);
      data.players.forEach(p => { if (p.seat < SEAT_COUNT) newSeats[p.seat] = { socketId: p.socketId, username: p.username, chips: p.chips, status: 'playing', currentBet: 0 }; });
      setState(prev => ({ ...prev, seats: newSeats, phase: data.status === 'PLAYING' ? 'playing' : 'waiting' }));
    });

    socket.on('chatMessage', (msg) => {
      const normalized = typeof msg === 'string'
        ? { user: 'Jugador', text: msg, type: 'user' }
        : { user: msg.user || 'Jugador', text: msg.text || '', type: msg.type || 'user' };
      setChatMessages(prev => [...prev, normalized]);
    });

    // 🔥 TIENDA: emojis enviados por los jugadores de esta mesa
    socket.on('table:emote', (data) => {
      if (!data?.emote) return;
      const bubble = { id: `${data.userId}-${data.ts}`, username: data.username, emote: data.emote };
      setEmoteBubbles(prev => [...prev.slice(-4), bubble]);
      setTimeout(() => setEmoteBubbles(prev => prev.filter(b => b.id !== bubble.id)), 3500);
    });

    socket.on('yourCards', ({ cards }) => {
      setMyCards(cards || []);
      if (soundEnabledRef.current && soundEngineRef.current) {
        try { soundEngineRef.current.cardDeal(); } catch (e) {}
      }
    });

    socket.on('errorMsg', (msg) => { setError(msg); setTimeout(() => setError(''), 4000); });
    socket.on('blindIncreasePending', (data) => { setBlindMsg(data.message); setTimeout(() => setBlindMsg(''), 5000); });
    socket.on('blindLevelUp', (data) => { setBlindMsg(`¡Nuevo Nivel! Ciegas: ${data.smallBlind}/${data.bigBlind} NTX-20`); setTimeout(() => setBlindMsg(''), 5000); });
    socket.on('showdownResult', (r) => { setWinnerMsg(`🏆 Ganó: ${r.winners.map(x => x.username).join(', ')}`); setShowdownData(r); setHandHistoryList(prev => [{ num: prev.length + 1, pot: r.pot ?? state.pot, winners: r.winners, community: state.communityCards }, ...prev].slice(0, 50)); });
    socket.on('handWon', (r) => setWinnerMsg(`🏆 Ganó: ${r.winners.join(', ')}`));
    socket.on('countdown_start', (msg) => setError(msg));
    socket.on('countdown_cancel', (msg) => setError(msg));
    socket.on('game_started', () => setWinnerMsg('¡EL JUEGO HA COMENZADO!'));
    socket.on('error_mesa', (msg) => setError(msg));
    socket.on('leaveSuccess', () => onExitRef.current && onExitRef.current(tableId));

    // 🔥 MTT: podio final del torneo con premios
    socket.on('tournamentFinished', (data) => {
      setTournamentFinished(data);
      setWinnerMsg('');
    });
    socket.on('tournamentEnd', (podium) => {
      // La práctica emite solo el podio; el MTT emite tournamentFinished con premios
      if (!isTournament && podium) setTournamentFinished({ podium, practice: true });
    });

    if (!isPractice) {
      const fetchBalance = async () => {
        const token = localStorage.getItem('token');
        const apiBase = isLocal ? 'http://localhost:3000' : '';
        const res = await fetch(`${apiBase}/api/wallet`, { headers: { Authorization: `Bearer ${token}` } });
        const data = await res.json();
        if (res.ok) setUserBalance(data.balance_ntx);
      };
      fetchBalance();
    }
    return () => { socket.disconnect(); };
  }, [tableId, isPractice, isTournament, tournamentGameId, user.id, user.username, user.avatar_url]);

  // ============================================================
  // 🎮 ACCIONES
  // ============================================================
  const sendChatMessage = (e) => {
    e.preventDefault();
    if (chatInput.trim() && socketRef.current) {
      socketRef.current.emit('chatMessage', { user: user.username || 'Tú', text: chatInput, type: 'user' });
      setChatInput('');
    }
  };

  const executeLeaveTable = () => {
    setError('');
    setShowExitConfirm(false);
    // 🔥 MTT: salir del torneo = abandono (sin cash-out)
    if (isTournament) {
      socketRef.current?.emit('leave_tournament_table');
      onExitRef.current && onExitRef.current(tableId);
      return;
    }
    if (isPractice) { socketRef.current?.emit('leave_practice_table'); onExitRef.current && onExitRef.current(tableId); return; }
    if (state.phase === 'waiting' || state.phase === 'showdown') { onExitRef.current && onExitRef.current(tableId); return; }
    const seated = state.seats.findIndex(p => p !== null && p.socketId === mySocketId);
    if (seated === -1) onExitRef.current && onExitRef.current(tableId);
    else socketRef.current?.emit('leaveTable', { tableId });
  };

  const handleStandUp = () => {
    socketRef.current?.emit('standUp');
    setIsSpectatorMode(true);
    setWinnerMsg('');
  };

  const handleSpectatorPlus = () => {
    if (mySeatIndex !== -1) return;
    const emptySeatIndex = state.seats.findIndex(p => p === null);
    if (emptySeatIndex === -1) {
      setError('No hay sillas disponibles');
      setTimeout(() => setError(''), 3000);
      return;
    }
    handleSeatClick(emptySeatIndex);
  };

  const handleSeatClick = (index) => {
    if (mySeatIndex !== -1) return;
    if (state.seats[index] !== null) {
      setError('Esa silla ya está ocupada');
      setTimeout(() => setError(''), 3000);
      return;
    }

    if (isPractice) {
      if (socketRef.current && socketRef.current.connected) {
        setIsSpectatorMode(false);
        socketRef.current.emit('join_practice_table', { id: user.id, username: user.username, avatar_url: user.avatar_url });
        setError('Intentando tomar asiento...');
        setTimeout(() => setError(''), 3000);
      }
      return;
    }

    setSelectedSeat(index);
    setBuyInAmount(minBuyIn);
    setShowBuyInModal(true);
  };

  const confirmBuyIn = async () => {
    if (isBuyingIn) return;

    const occupyingPlayer = state.seats[selectedSeat];
    if (occupyingPlayer !== null && occupyingPlayer.socketId !== mySocketId) {
      setError('Esa silla ya está ocupada por otro jugador. Actualizando...');
      setShowBuyInModal(false);
      setSelectedSeat(null);
      setTimeout(() => setError(''), 3000);
      return;
    }

    if (buyInAmount < minBuyIn || buyInAmount > maxBuyIn) return setError(`Límite: ${minBuyIn} a ${maxBuyIn}`);
    if (buyInAmount > userBalance) return setError('¡Saldo insuficiente!');
    if (!socketRef.current || !socketRef.current.connected) return setError('El socket no está conectado.');

    setIsBuyingIn(true);

    try {
      const token = localStorage.getItem('token');
      const isLocal = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
      const apiBase = isLocal ? 'http://localhost:3000' : '';
      const response = await fetch(`${apiBase}/api/poker/buy-in`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
        body: JSON.stringify({ amount: buyInAmount, tableId }),
      });
      const text = await response.text();
      let data = JSON.parse(text);
      if (!response.ok) throw new Error(data.error || 'Error al procesar el pago');

      const ack = await new Promise((resolve) => {
        const timer = setTimeout(() => resolve({ ok: false, error: 'Timeout al sentarse' }), 3000);
        socketRef.current.emit('sitDown', {
          tableId,
          seatIndex: me ? mySeatIndex : selectedSeat,
          userId: user.id,
          username: user.username,
          avatar_url: user.avatar_url,
          buyInAmount,
        }, (response) => {
          clearTimeout(timer);
          resolve(response || { ok: true });
        });
      });

      if (!ack.ok) {
        await fetch(`${apiBase}/api/poker/cash-out`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
          body: JSON.stringify({ amount: buyInAmount }),
        }).catch(() => {});
        setUserBalance(prev => prev + buyInAmount);
        throw new Error(ack.error || 'No se pudo sentar. Buy-in reembolsado.');
      }

      setUserBalance(data.newBalance);
      setShowBuyInModal(false);
      setIsSpectatorMode(false);
    } catch (err) {
      setError(err.message);
      setTimeout(() => setError(''), 4000);
    } finally {
      setIsBuyingIn(false);
    }
  };

  const handleRebuy = () => {
    if (isTournament) return; // 🔥 MTT: sin recargas en torneo
    socketRef.current?.emit('rebuy_practice');
    setError('Re-entrando con 400 fichas...');
    setTimeout(() => setError(''), 3000);
  };

  const action = (a, amount = 0) => {
    setError(''); setWinnerMsg('');
    setShowManualBet(false);
    socketRef.current?.emit('playerAction', { tableId, action: a, amount });
  };

  const toggleFullScreen = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch((err) => console.log(err.message));
    } else {
      if (document.exitFullscreen) document.exitFullscreen();
    }
    setIsSidebarOpen(false);
  };

  const handleRefresh = () => window.location.reload();

  const isHandInProgress = state.phase !== 'waiting' && state.phase !== 'showdown';
  const isShowdown = state.phase === 'showdown' && showdownData !== null;
  const isBroke = me && me.chips === 0 && !isHandInProgress;
  const isBettingPhase = state.seats.some(p => p !== null && p.currentBet > 0);
  const offset = mySeatIndex !== -1 ? mySeatIndex : 0;
  const iAmWinner = isShowdown && showdownData?.winners?.some(w => w.username === user.username);

  useEffect(() => {
    if (isBroke && mySeatIndex !== -1 && !isSpectatorMode && !showBustModal) {
      setShowBustModal(true);
    }
  }, [isBroke, mySeatIndex, isSpectatorMode, showBustModal]);

  return (
    <div
      className={animationsEnabled ? '' : 'no-animations'}
      style={{ height: '100vh', width: '100vw', backgroundColor: '#0d0f14', display: 'flex', flexDirection: 'column', overflow: 'hidden', fontFamily: '"Segoe UI", Roboto, Helvetica, Arial, sans-serif', position: 'relative', backgroundImage: 'radial-gradient(circle at center, #1a1f2e 0%, #0d0f14 100%)' }}
    >

      {/* 🔥 BARRA DE TIEMPO EN EL BORDE SUPERIOR 🔥 */}
      {isMyTurn && (
        <div style={{
          position: 'fixed', top: 0, left: 0,
          height: '6px',
          width: `${(turnTime / 50) * 100}%`,
          background: turnTime > 15 ? '#00e676' : '#ef4444',
          boxShadow: turnTime > 15 ? '0 0 10px #00e676' : '0 0 10px #ef4444',
          zIndex: 99999,
          transition: 'width 1s linear, background-color 0.3s'
        }} />
      )}

      <style>{`
        @keyframes popIn { 0% { transform: scale(0.5); opacity: 0; } 100% { transform: scale(1); opacity: 1; } }
        @keyframes dealCard { 0% { transform: translateY(-50px) scale(0.5); opacity: 0; } 100% { transform: translateY(0) scale(1); opacity: 1; } }
        @keyframes flipReveal { 0% { transform: perspective(1000px) rotateY(0deg); } 100% { transform: perspective(1000px) rotateY(180deg); } }
        @keyframes pulse-ring { 0% { box-shadow: 0 0 15px #7CFF00, 0 0 30px #7CFF00; } 50% { box-shadow: 0 0 25px #7CFF00, 0 0 50px #7CFF00; } 100% { box-shadow: 0 0 15px #7CFF00, 0 0 30px #7CFF00; } }
        @keyframes confettiFall { 0% { transform: translateY(0) rotate(0deg); opacity: 1; } 100% { transform: translateY(105vh) rotate(720deg); opacity: 0; } }
        @keyframes settingsPop { 0% { transform: scale(0.85); opacity: 0; } 100% { transform: scale(1); opacity: 1; } }

        .no-animations * { animation: none !important; }

        .sidebar-item { display: flex; align-items: center; padding: 12px 20px; color: #e2e8f0; cursor: pointer; transition: background 0.2s; border-bottom: 1px solid rgba(255,255,255,0.05); font-size: 0.95rem; }
        .sidebar-item:hover { background-color: rgba(255,255,255,0.05); }
        .sidebar-item-icon { margin-right: 15px; display: flex; align-items: center; justify-content: center; width: 24px; }

        .sidebar-item-exit { border-bottom: 2px solid rgba(255,255,255,0.1); }
        .sidebar-item-back { border-bottom: 2px solid rgba(255,255,255,0.1); padding: 20px; font-weight: bold; }

        .settings-toggle { width: 50px; height: 28px; border-radius: 14px; position: relative; cursor: pointer; transition: background 0.2s; }
        .settings-toggle-circle { width: 22px; height: 22px; border-radius: 50%; background: #fff; position: absolute; top: 3px; transition: left 0.2s; box-shadow: 0 2px 4px rgba(0,0,0,0.4); }

        /* 🔥 MÓVIL: el panel de acciones queda FIJO al fondo (sin hacks de escala) */
        @media (max-width: 768px) {
          .action-panel {
            position: fixed !important;
            bottom: 0 !important;
            left: 0 !important;
            right: 0 !important;
            width: 100% !important;
          }
        }

        /* 🔥 VISUAL: feedback táctil en los botones de acción */
        .action-btn { touch-action: manipulation; transition: transform 0.08s ease, filter 0.15s ease; -webkit-tap-highlight-color: transparent; }
        .action-btn:active:not(:disabled) { transform: scale(0.96); filter: brightness(1.15); }
        .action-btn:disabled { cursor: not-allowed; }

        /* 🔥 VISUAL: brillo del jugador en turno sobre el nombre */
        .seat-name-turn { text-shadow: 0 0 8px rgba(124, 255, 0, 0.55); }
      `}</style>

      {/* 🎉 CONFETTI si gano el showdown */}
      {isShowdown && iAmWinner && animationsEnabled && <Confetti />}

      {/* HEADER IZQUIERDO: HAMBURGUESA + MUTE + CHAT (MÓVIL) + BOTÓN ESPECTADOR / SALIR
          🔥 (4-dic PM): baja por debajo de la barra superior completa */}
      <div className="top-left-menu" style={{ position: 'absolute', left: isMobile ? '8px' : '15px', top: isMobile ? '50px' : '58px', display: 'flex', alignItems: 'center', gap: '8px', zIndex: 100, maxWidth: 'calc(100vw - 130px)', flexWrap: 'wrap' }}>
        <div
          onClick={() => setIsSidebarOpen(true)}
          style={{ width: isMobile ? '36px' : '40px', height: isMobile ? '36px' : '40px', borderRadius: '50%', background: 'rgba(30,30,30,0.8)', display: 'flex', justifyContent: 'center', alignItems: 'center', cursor: 'pointer', color: '#fff', transition: '0.2s', border: '1px solid #444' }}
        >
          ☰
        </div>

        <button
          onClick={toggleSound}
          title={soundEnabled ? 'Silenciar sonido' : 'Activar sonido'}
          style={{
            width: isMobile ? '36px' : '40px', height: isMobile ? '36px' : '40px', borderRadius: '50%',
            background: soundEnabled ? 'rgba(30,30,30,0.8)' : 'rgba(200,30,30,0.8)',
            display: 'flex', justifyContent: 'center', alignItems: 'center',
            cursor: 'pointer', color: '#fff', fontSize: '1rem',
            border: '1px solid #444', transition: '0.2s'
          }}
        >
          {soundEnabled ? '🔊' : '🔇'}
        </button>

        {/* 🔥 MÓVIL: botón de chat/historial en la barra superior */}
        {isMobile && (
          <button
            onClick={() => setIsChatOpen(!isChatOpen)}
            style={{
              width: '36px', height: '36px', borderRadius: '50%',
              background: isChatOpen ? 'rgba(212,175,55,0.85)' : 'rgba(30,30,30,0.8)',
              display: 'flex', justifyContent: 'center', alignItems: 'center',
              cursor: 'pointer', color: '#fff', fontSize: '0.95rem', border: '1px solid #444'
            }}
          >
            💬
          </button>
        )}

        {mySeatIndex === -1 ? (
          isMobile ? (
            <div onClick={handleSpectatorPlus} style={{ display: 'flex', alignItems: 'center', background: '#E67E22', borderRadius: '18px', padding: '5px 10px', boxShadow: '0 4px 10px rgba(0,0,0,0.5)', cursor: 'pointer' }}>
              <span style={{ color: '#fff', fontWeight: 'bold', fontSize: '0.72rem' }}>👀 +</span>
            </div>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', background: '#E67E22', borderRadius: '20px', padding: '4px', paddingLeft: '15px', boxShadow: '0 4px 10px rgba(0,0,0,0.5)' }}>
              <span style={{ color: '#fff', fontWeight: 'bold', fontSize: '0.9rem', marginRight: '10px' }}>Espectador</span>
              <div
                onClick={handleSpectatorPlus}
                style={{ width: '28px', height: '28px', borderRadius: '50%', background: '#27AE60', display: 'flex', justifyContent: 'center', alignItems: 'center', cursor: 'pointer', color: '#fff', fontSize: '1.2rem', fontWeight: 'bold', transition: '0.2s' }}
              >
                +
              </div>
            </div>
          )
        ) : (
          !isSpectatorMode && (
            <button onClick={handleStandUp} style={{ background: '#ef4444', color: '#fff', border: 'none', padding: isMobile ? '8px 12px' : '10px 20px', borderRadius: '20px', fontWeight: 'bold', cursor: 'pointer', boxShadow: '0 4px 10px rgba(0,0,0,0.5)', transition: '0.2s', display: 'flex', alignItems: 'center', gap: isMobile ? '4px' : '8px', fontSize: isMobile ? '0.72rem' : '0.9rem' }}>
              <Icons.Exit /> {isMobile ? 'Levantarse' : 'Levantarse (Espectador)'}
            </button>
          )
        )}
      </div>

      {/* MENÚ LATERAL FLOTANTE */}
      {isSidebarOpen && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.7)', zIndex: 1000, display: 'flex' }} onClick={() => setIsSidebarOpen(false)}>
          <div style={{ width: '280px', height: '100%', background: '#1A1C23', borderRight: '1px solid #333', display: 'flex', flexDirection: 'column' }} onClick={(e) => e.stopPropagation()}>

            <div className="sidebar-item sidebar-item-back" onClick={() => { setIsSidebarOpen(false); if (onMinimize) onMinimize(); }}>
              <span className="sidebar-item-icon"><Icons.Back /></span> Volver al vestíbulo
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', paddingTop: '5px' }}>
              <div className="sidebar-item sidebar-item-exit" onClick={() => { setIsSidebarOpen(false); setShowExitConfirm(true); }}>
                <span className="sidebar-item-icon"><Icons.Exit /></span> Tabla de salida
              </div>
              <div className="sidebar-item" onClick={handleRefresh}>
                <span className="sidebar-item-icon"><Icons.Refresh /></span> Refrescar
              </div>
              <div className="sidebar-item" onClick={toggleFullScreen}>
                <span className="sidebar-item-icon"><Icons.Fullscreen /></span> Pantalla completa
              </div>
              <div className="sidebar-item" onClick={() => { setIsSidebarOpen(false); setIsSettingsOpen(true); }}>
                <span className="sidebar-item-icon"><Icons.Settings /></span> Ajustes de Mesa
              </div>
            </div>

          </div>
        </div>
      )}

      {/* INFO DE LA MESA
          🔥 (4-dic PM): BARRA SUPERIOR COMPLETA — el banner ya no es un cuadro
          en la esquina: ocupa TODO el ancho superior (nombre a la izquierda,
          variante + ciegas + jugadores + reloj a la derecha) */}
      <div className="table-info-box" style={{ position: 'absolute', top: 0, left: 0, right: 0, zIndex: 100, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px', background: 'linear-gradient(180deg, rgba(11,18,32,0.97), rgba(7,11,22,0.97))', borderBottom: '1px solid rgba(212,175,55,0.55)', boxShadow: '0 4px 14px rgba(0,0,0,0.6)', padding: isMobile ? '5px 12px' : '8px 18px' }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: '8px', minWidth: 0 }}>
          <h2 style={{ margin: 0, color: '#D4AF37', fontSize: isMobile ? '0.9rem' : '1.2rem', fontWeight: '900', whiteSpace: 'nowrap' }}>RoyalBET</h2>
          <span style={{ color: '#9fb3c8', fontSize: isMobile ? '0.62rem' : '0.82rem', fontWeight: 'bold', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{tableName}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: isMobile ? '8px' : '14px', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <span style={{
            padding: isMobile ? '1px 7px' : '2px 10px', borderRadius: '10px',
            fontSize: isMobile ? '0.58rem' : '0.72rem', fontWeight: 'bold',
            background: isOmaha ? 'rgba(59,130,246,0.18)' : (isShortDeck ? 'rgba(168,85,247,0.18)' : 'rgba(0,230,118,0.12)'),
            border: isOmaha ? '1px solid rgba(59,130,246,0.55)' : (isShortDeck ? '1px solid rgba(168,85,247,0.55)' : '1px solid rgba(0,230,118,0.45)'),
            color: isOmaha ? '#60a5fa' : (isShortDeck ? '#c084fc' : '#00e676'),
            letterSpacing: '0.4px', whiteSpace: 'nowrap'
          }}>
            {gameTypeLabel}
          </span>
          <span style={{ color: '#fff', fontSize: isMobile ? '0.62rem' : '0.85rem', whiteSpace: 'nowrap' }}>
            {isTournament
              ? <span style={{ color: '#00e676' }}>Nv.{state.blindLevel || 1} · {state.smallBlind}/{state.bigBlind}</span>
              : isPractice ? <span style={{ color: '#00e676' }}>Freeroll</span> : <span style={{ color: '#00e676' }}>{state.smallBlind}/{state.bigBlind} NTX-20</span>}
          </span>
          <span className="players" style={{ color: '#aaa', fontSize: isMobile ? '0.6rem' : '0.8rem', whiteSpace: 'nowrap' }}>
            {isTournament
              ? `Vivos: ${state.seats.filter(p => p !== null && p.chips > 0).length}`
              : `👥 ${state.seats.filter(p => p).length} / ${state.seats.length}`}
          </span>
          {isMyTurn && (
            <span style={{ color: turnTime > 15 ? '#00e676' : '#ef4444', fontSize: isMobile ? '0.85rem' : '1.1rem', fontWeight: 'bold', animation: turnTime <= 10 ? 'pulse-ring 1s infinite' : 'none' }}>
              ⏱️ {turnTime}s
            </span>
          )}
        </div>
      </div>

      {/* ALERTAS CENTRALES — 🔥 FIX móvil: antes top 80px y el banner "Ganó:"
          quedaba solapado por la caja de información (top-derecha) */}
      <div style={{ position: 'absolute', top: isMobile ? '196px' : '80px', width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '5px', zIndex: 50, pointerEvents: 'none' }}>
        {error && <span style={{ color: '#fff', fontWeight: 'bold', background: 'rgba(211, 47, 47, 0.9)', padding: '5px 15px', borderRadius: '15px' }}>{error}</span>}
        {winnerMsg && <span style={{ color: '#000', fontWeight: 'bold', background: 'rgba(0, 230, 118, 0.9)', padding: '5px 15px', borderRadius: '15px' }}>{winnerMsg}</span>}
        {blindMsg && <span style={{ color: '#fff', fontWeight: 'bold', background: 'rgba(59, 130, 246, 0.9)', padding: '5px 15px', borderRadius: '15px' }}>{blindMsg}</span>}
      </div>

      {/* CONTENEDOR PRINCIPAL DE LA MESA */}
      <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center', position: 'relative', overflow: 'hidden' }}>

        {/* 🔥 MÓVIL: mesa fluida que ocupa la pantalla (sin transform:scale hack) */}
        <div className="table-wrapper" style={{ position: 'relative', ...(isMobile ? { width: '94vw', maxWidth: '520px', height: 'min(58vh, 440px)' } : { width: 'min(1000px, 94vw)', height: 'min(550px, calc(100vh - 230px))' }) }}>

          {/* FONDO DE LA MESA ESTILO CASINO VINTAGE */}
          <div style={{
            position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
            background: 'linear-gradient(180deg, #5c3a1f 0%, #3a220e 50%, #1e1208 100%)',
            borderRadius: isMobile ? '160px' : '275px',
            border: isMobile ? '5px solid #1a0f04' : '8px solid #1a0f04',
            boxShadow: '0 40px 80px rgba(0,0,0,1), 0 10px 30px rgba(0,0,0,0.8), inset 0 0 20px rgba(0,0,0,0.6)'
          }}>
            <div style={{
              width: '100%', height: '100%',
              background: 'linear-gradient(180deg, #8b5a2b 0%, #6b4520 100%)',
              borderRadius: isMobile ? '154px' : '267px',
              padding: isMobile ? '4px' : '6px',
              boxSizing: 'border-box',
            }}>
              <div style={{
                width: '100%', height: '100%',
                // 🔥 VISUAL: el paño cambia de tinte según la variante (Omaha azul,
                // Short Deck púrpura, Hold'em verde clásico) para distinguir salas de un vistazo
                background: isOmaha
                  ? 'radial-gradient(ellipse at center, #1e5a8a 0%, #123c5e 40%, #0a2540 100%)'
                  : (isShortDeck
                    ? 'radial-gradient(ellipse at center, #4a2470 0%, #35185a 40%, #1d0d33 100%)'
                    : 'radial-gradient(ellipse at center, #2e7d32 0%, #1b5e20 40%, #0d3b13 100%)'),
                borderRadius: isMobile ? '150px' : '260px',
                boxShadow: 'inset 0 0 100px rgba(0,0,0,0.75), inset 0 0 30px rgba(0,0,0,0.5)',
                border: '2px solid rgba(0,0,0,0.3)',
                position: 'relative',
                overflow: 'hidden'
              }}>
                <div style={{
                  position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
                  backgroundImage: 'radial-gradient(circle, rgba(0,0,0,0.04) 1px, transparent 1px)',
                  backgroundSize: '4px 4px',
                  opacity: 0.6,
                }} />
                {/* 🔥 VISUAL: halo suave detrás de las cartas comunitarias */}
                <div style={{
                  position: 'absolute', top: '40%', left: '50%', transform: 'translate(-50%, -50%)',
                  width: isMobile ? '60%' : '52%', height: isMobile ? '38%' : '42%',
                  borderRadius: '50%',
                  background: 'radial-gradient(ellipse at center, rgba(255,255,255,0.10) 0%, rgba(255,255,255,0.035) 45%, transparent 70%)',
                  pointerEvents: 'none'
                }} />
                <h1 style={{
                  margin: 0, color: 'rgba(255,255,255,0.05)', fontSize: isMobile ? '2.2rem' : '5rem',
                  fontStyle: 'italic', fontWeight: '900', letterSpacing: isMobile ? '4px' : '10px',
                  position: 'absolute', top: '50%', left: '50%',
                  transform: 'translate(-50%, -50%)', userSelect: 'none', whiteSpace: 'nowrap',
                  textShadow: '0 2px 4px rgba(0,0,0,0.3)'
                }}>RoyalBET</h1>
              </div>
            </div>
          </div>

          {/* CARTEL DE ESPERANDO JUGADORES */}
          {state.phase === 'waiting' && mySeatIndex !== -1 && state.seats.filter(p => p !== null).length < 2 && (
            <div style={{
              position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)',
              background: 'rgba(0,0,0,0.85)', padding: '20px 40px', borderRadius: '15px',
              border: '1px solid #D4AF37', color: '#D4AF37', textAlign: 'center', zIndex: 10,
              boxShadow: '0 10px 30px rgba(0,0,0,0.8)'
            }}>
              <h3 style={{ margin: 0, fontSize: '1.2rem', fontWeight: 'bold' }}>Esperando Jugadores...</h3>
              <p style={{ margin: '5px 0 0 0', color: '#ccc', fontSize: '0.9rem' }}>El juego comenzará cuando haya 2 o más jugadores.</p>
            </div>
          )}

          {/* POT Y CARTAS COMUNITARIAS
              🔥 VISUAL: POT UNIFICADO — antes había un marcador "Pot" arriba y
              una torre de fichas debajo que tapaba las cartas. Ahora las fichas
              viven EN FILA dentro del mismo marcador (hasta 2 filas de 6). */}
          <div style={{ position: 'absolute', top: '40%', left: '50%', transform: 'translate(-50%, -50%)', display: 'flex', flexDirection: 'column', alignItems: 'center', zIndex: 5 }}>
            <PotDisplay amount={state.pot} isMobile={isMobile} />
            <div style={{ display: 'flex', gap: isMobile ? '4px' : '8px', minHeight: isMobile ? '62px' : '110px', marginTop: isMobile ? '6px' : '10px' }}>
              {state.communityCards.map((card, i) => <PlayingCard key={i} cardString={card} width={isMobile ? '44px' : '85px'} height={isMobile ? '60px' : '115px'} animate={true} />)}
            </div>
          </div>

          {/* JUGADORES */}
          {Array.from({ length: state.seats.length }).map((_, visualIndex) => {
            const totalSeats = state.seats.length;
            const realIndex = (offset + visualIndex) % totalSeats;
            const player = state.seats[realIndex];
            const pos = (isMobile ? mobileSeatPositions : seatPositions)[visualIndex] || {};
            const betPos = (isMobile ? mobileBetPositions : betPositions)[visualIndex] || {};
            const isTurn = player?.socketId === state.currentTurn;
            const isMe = player?.socketId === mySocketId;
            // 🔥 MÓVIL: el rival de abajo-centro muestra su caja de nombre/fichas
            // sobre el avatar (mis cartas fijas viven justo debajo)
            const nameAbove = isMobile && visualIndex === 5;
            const showdownPlayer = isShowdown ? showdownData.all.find(p => p.username === player?.username) : null;
            const isWinner = isShowdown ? showdownData.winners.some(w => w.username === player?.username) : false;

            const avatarUrl = player?.avatar_url ? player.avatar_url : `https://api.dicebear.com/7.x/adventurer/svg?seed=${player?.username || 'player'}`;

            const best5Cards = (player && isHandInProgress && state.communityCards.length >= 3)
              ? getBestHandFrontend(player.cards || (isMe ? myCards : []), state.communityCards, gameType)
              : null;

            // 🔥 REGLAS: número de cartas ocultas de un rival = cartas en mano
            // de la variante (4 en Omaha, 2 en Hold'em/Short Deck)
            const rivalHiddenCards = Array.from({ length: holeCardsCount });

            return (
              <div key={visualIndex}>

                {/* ASIENTO */}
                <div style={{ position: 'absolute', ...pos, zIndex: 20, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
                  {player ? (
                    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', opacity: player.status === 'folded' ? 0.4 : 1, transition: 'all 0.2s' }}>

                      {/* Cartas boca abajo de los rivales (2 en Hold'em/Short Deck, 4 en Omaha)
                          🔥 CLUBGG: nunca en MI asiento (mis cartas viven en el holder)
                          🔥 (4-dic PM): orientadas AL CENTRO de la mesa */}
                      {(!isMe && realIndex !== mySeatIndex && isHandInProgress && player.status !== 'folded' && player.chips > 0) && (
                        <div style={{ position: 'absolute', ...((isMobile ? mobileFanOffsets : desktopFanOffsets)[visualIndex] || { top: isMobile ? '-24px' : '-40px', left: '50%', transform: 'translateX(-50%)' }), display: 'flex', zIndex: 3 }}>
                          {rivalHiddenCards.map((_, i) => (
                            <PlayingCard key={i} hidden width={isMobile ? '20px' : '32px'} height={isMobile ? '30px' : '46px'}
                              style={{
                                transform: `rotate(${(i - (holeCardsCount - 1) / 2) * 7}deg)`,
                                marginLeft: i > 0 ? (isMobile ? '-8px' : holeCardsCount > 2 ? '-14px' : '-13px') : '0'
                              }} animate={true} />
                          ))}
                        </div>
                      )}

                      {/* Cartas reveladas en el Showdown (se reparten en abanico, 2 o 4)
                          🔥 (4-dic PM): misma orientación al centro */}
                      {(isShowdown && showdownPlayer) && (
                        <div style={{ position: 'absolute', ...((isMobile ? mobileFanOffsets : desktopFanOffsets)[visualIndex] || { top: isMobile ? '-24px' : '-40px', left: '50%', transform: 'translateX(-50%)' }), display: 'flex', zIndex: 3 }}>
                          {showdownPlayer.cards.map((c, i, arr) => (
                            <PlayingCard key={i} cardString={c} width={isMobile ? '20px' : '32px'} height={isMobile ? '30px' : '46px'}
                              style={{
                                transform: `rotate(${(i - (arr.length - 1) / 2) * 7}deg)`,
                                marginLeft: i > 0 ? (isMobile ? '-8px' : arr.length > 2 ? '-14px' : '-13px') : '0'
                              }} reveal={true} />
                          ))}
                        </div>
                      )}

                      <div style={{ position: 'relative', order: nameAbove ? 2 : 0 }}>
                        {/* 🔥 CLUBGG: en móvil MI asiento no muestra avatar ni
                            anillo de turno — solo la caja de nombre/fichas
                            (como las refs: holder de cartas + info debajo) */}
                        {!(isMobile && isMe) && (
                        <>
                        <div style={{
                          width: isMobile ? '52px' : '80px', height: isMobile ? '52px' : '80px', borderRadius: '50%', background: '#111',
                          border: isWinner ? '3px solid #e2b04a' : (isTurn ? '3px solid #7CFF00' : '3px solid #333'),
                          display: 'flex', justifyContent: 'center', alignItems: 'center',
                          boxShadow: isWinner ? '0 0 25px rgba(226, 176, 74, 0.8)' : (isTurn ? '0 0 20px #7CFF00' : '0 10px 20px rgba(0,0,0,0.9)'),
                          position: 'relative', overflow: 'hidden', zIndex: 2
                        }}>
                          <img src={avatarUrl} alt="avatar" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                        </div>

                        {isTurn && !isShowdown && (
                          <svg style={{ position: 'absolute', top: '-5px', left: '-5px', width: isMobile ? '62px' : '90px', height: isMobile ? '62px' : '90px', transform: 'rotate(-90deg)', zIndex: 3 }}>
                            <circle cx={isMobile ? 31 : 45} cy={isMobile ? 31 : 45} r={isMobile ? 28 : 41} stroke="#7CFF00" strokeWidth="4" fill="none" strokeDasharray={isMobile ? 176 : 257} strokeDashoffset={(isMobile ? 176 : 257) - (turnTime / 50) * (isMobile ? 176 : 257)} style={{ transition: 'stroke-dashoffset 1s linear', filter: 'drop-shadow(0 0 5px #7CFF00)' }} />
                          </svg>
                        )}
                        </>
                        )}

                        {realIndex === state.dealerIndex && (
                          <div style={{ position: 'absolute', bottom: '-5px', right: '-5px', background: '#fff', color: '#000', borderRadius: '50%', width: isMobile ? '18px' : '24px', height: isMobile ? '18px' : '24px', fontSize: isMobile ? '0.6rem' : '0.85rem', fontWeight: 'bold', display: 'flex', justifyContent: 'center', alignItems: 'center', border: '2px solid #000', zIndex: 21 }}>D</div>
                        )}

                        {best5Cards && !isMobile && (
                          /* 🔥 GUÍA DE MANO (estilo Governor of Poker): nombre de
                             la jugada + las 5 mini-cartas que la forman */
                          <div style={{ position: 'absolute', top: '50%', left: visualIndex === 0 ? 'auto' : '105%', right: visualIndex === 0 ? '105%' : 'auto', transform: 'translateY(-50%)', display: 'flex', gap: '1px', zIndex: 30, background: 'rgba(20, 20, 20, 0.95)', padding: '3px 5px', borderRadius: '4px', border: '1px solid rgba(255,215,0,0.5)', boxShadow: '0 4px 8px rgba(0,0,0,0.8)', alignItems: 'center', whiteSpace: 'nowrap' }}>
                            <span style={{ color: '#F5E663', fontWeight: '900', fontSize: '0.62rem', padding: '0 5px', whiteSpace: 'nowrap' }}>{best5Cards.name}</span>
                            {best5Cards.cards.map((c, i) => <PlayingCard key={i} cardString={c} width="18px" height="25px" />)}
                          </div>
                        )}
                      </div>

                      {/* Caja de Nombre y Fichas.
                          🔥 MÓVIL: en el rival de abajo-centro (v5) el nombre/fichas
                          van ENCIMA del avatar para que mis cartas fijas no los
                          tapen (queja: no poder ver las fichas del rival). */}
                      <div style={{ order: nameAbove ? 1 : 0, background: '#0B1220', color: '#fff', fontSize: isMobile ? '0.62rem' : '0.85rem', padding: isMobile ? '2px 6px' : '4px 10px', borderRadius: isMobile ? '6px' : '8px', marginTop: nameAbove ? '0px' : (isMobile ? '-8px' : '-10px'), marginBottom: nameAbove ? '-6px' : undefined, width: 'auto', minWidth: isMobile ? '62px' : '90px', textAlign: 'center', border: isTurn ? '1px solid #7CFF00' : '1px solid #333', zIndex: 20, display: 'flex', flexDirection: 'column', alignItems: 'center', boxShadow: isTurn ? '0 0 12px rgba(124,255,0,0.35)' : '0 4px 8px rgba(0,0,0,0.8)' }}>
                        <span className={isTurn ? 'seat-name-turn' : undefined} style={{ fontWeight: 'bold', color: isTurn ? '#fff' : '#ccc', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: isMobile ? '58px' : '85px' }}>{player.username}</span>
                        <span style={{ color: '#F5E663', fontWeight: '900', fontSize: isMobile ? '0.72rem' : '1rem' }}>{player.chips}</span>
                      </div>

                      {/* Tus cartas (4 en Omaha se muestran más compactas).
                          En escritorio quedan bajo MI asiento; el asiento 0 está
                          subido para que no se corten con el borde. */}
                      {isMe && myCards.length > 0 && !isBroke && !isSpectatorMode && !isMobile && (
                        <div style={{ position: 'absolute', bottom: '-84px', left: '50%', transform: 'translateX(-50%)', display: 'flex', gap: myCards.length > 2 ? '3px' : '5px', zIndex: 15 }}>
                          {myCards.map((c, i, arr) => (
                            <PlayingCard key={i} cardString={c}
                              width={arr.length > 2 ? '62px' : '74px'} height={arr.length > 2 ? '84px' : '100px'}
                              style={{ transform: `rotate(${(i - (arr.length - 1) / 2) * 3}deg) translateY(${i % 2 === 0 ? 3 : 0}px)` }} animate={true} />
                          ))}
                        </div>
                      )}
                      {/* 🔥 REGLAS: recordatorio de Omaha sobre MI avatar (zona libre
                          del paño; debajo de las cartas se cortaba con el borde) */}
                      {isMe && isOmaha && myCards.length > 0 && !isBroke && !isSpectatorMode && !isMobile && (
                        <div style={{
                          position: 'absolute', top: '-30px', left: '50%', transform: 'translateX(-50%)',
                          whiteSpace: 'nowrap', background: 'rgba(11,18,32,0.92)', border: '1px solid rgba(59,130,246,0.55)',
                          color: '#60a5fa', fontSize: '0.68rem', fontWeight: 'bold', padding: '2px 10px', borderRadius: '10px', zIndex: 25
                        }}>
                          Usa exactamente 2 de tus 4 cartas
                        </div>
                      )}

                    </div>
                  ) : (
                    <div
                      onClick={() => !isBuyingIn && handleSeatClick(realIndex)}
                      style={{
                        width: isMobile ? '46px' : '80px', height: isMobile ? '46px' : '80px', borderRadius: '50%', background: '#1B1C24',
                        border: '2px dashed #444', display: 'flex', justifyContent: 'center', alignItems: 'center',
                        cursor: (mySeatIndex !== -1 || isBuyingIn) ? 'default' : 'pointer',
                        boxShadow: 'inset 0 4px 10px rgba(0,0,0,0.8)', transition: 'all 0.2s', pointerEvents: 'auto', zIndex: 30
                      }}
                      onMouseOver={(e) => { if (mySeatIndex === -1 && !isBuyingIn) e.currentTarget.style.border = '2px solid #D4AF37'; }}
                      onMouseOut={(e) => { if (mySeatIndex === -1 && !isBuyingIn) e.currentTarget.style.border = '2px dashed #444'; }}
                    >
                      <span style={{ fontSize: isMobile ? '1.2rem' : '2rem', color: '#555', fontWeight: '300', userSelect: 'none' }}>+</span>
                    </div>
                  )}
                </div>

                {player && player.currentBet > 0 && (
                  /* 🔥 VISUAL (estilo Governor of Poker): fichas + UNA píldora
                     oscura con el monto (la píldora integrada de ChipStack,
                     debajo de las fichas). La píldora extra a la derecha se
                     eliminó: se duplicaba el monto ("10 / 10") y quedaba
                     oculta tras la caja de nombre o el avatar del asiento. */
                  <div style={{ position: 'absolute', ...betPos, zIndex: 15 }}>
                    <ChipStack amount={player.currentBet} small={isMobile} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* ZONA INFERIOR: CHAT + BOTONES (solo escritorio) */}
      {!isMobile && (
      <div style={{ position: 'absolute', bottom: '20px', left: '20px', zIndex: 100, display: 'flex', flexDirection: 'column', gap: '10px' }}>

        <button onClick={() => { setIsHistoryOpen(!isHistoryOpen); setIsChatOpen(false); }} style={{ alignSelf: 'flex-start', background: '#0B1220', color: '#fff', border: '1px solid #333', padding: '6px 12px', borderRadius: '5px', cursor: 'pointer', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: '5px' }}>📜 Historial</button>

        {isHistoryOpen && (handHistoryList.length > 0 || handHistory) && (
          <div style={{ width: '300px', background: '#0B1220', border: '1px solid #333', borderRadius: '8px', display: 'flex', flexDirection: 'column', boxShadow: '0 10px 30px rgba(0,0,0,0.9)' }}>
            <div style={{ padding: '10px 15px', borderBottom: '1px solid #333', display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: '#1B1C24', borderTopLeftRadius: '8px', borderTopRightRadius: '8px' }}>
              <h4 style={{ margin: 0, color: '#D4AF37', fontSize: '0.9rem', fontWeight: 'bold' }}>Manos anteriores</h4>
              <button onClick={() => setIsHistoryOpen(false)} style={{ background: 'transparent', border: 'none', color: '#888', cursor: 'pointer', fontSize: '1.2rem' }}>✕</button>
            </div>
            <div style={{ padding: '10px', maxHeight: '260px', overflowY: 'auto' }}>
              {/* 🔥 (4-dic PM): LISTA COMPLETA de manos terminadas (la más nueva primero) */}
              {handHistoryList.map((h, idx) => (
                <div key={idx} style={{ background: 'rgba(212, 175, 55, 0.07)', padding: '7px 8px', borderRadius: '6px', marginBottom: '6px', border: '1px solid rgba(212, 175, 55, 0.25)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                    <span style={{ color: '#9fb3c8', fontSize: '0.7rem', fontWeight: 'bold' }}>Mano #{h.num}</span>
                    <span style={{ color: '#D4AF37', fontSize: '0.72rem', fontWeight: 'bold' }}>Bote {h.pot}</span>
                  </div>
                  {h.community && h.community.length > 0 && (
                    <div style={{ display: 'flex', gap: '2px', marginBottom: '4px' }}>
                      {h.community.map((c, i) => <PlayingCard key={i} cardString={c} width="16px" height="22px" />)}
                    </div>
                  )}
                  {h.winners && h.winners.map((w, wIdx) => (
                    <div key={wIdx} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '4px' }}>
                      <span style={{ color: '#D4AF37', fontSize: '0.78rem', fontWeight: 'bold', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>🏆 {w.username}{w.combo ? ` · ${w.combo.name || ''}` : ''}</span>
                      <div style={{ display: 'flex', gap: '2px', background: 'rgba(0,0,0,0.5)', padding: '2px 4px', borderRadius: '4px' }}>
                        {w.cards && w.cards.map((c, i) => <PlayingCard key={i} cardString={c} width="15px" height="21px" />)}
                      </div>
                    </div>
                  ))}
                </div>
              ))}
              {/* Mano en curso / fallback: la última recibida por evento */}
              {handHistoryList.length === 0 && handHistory && handHistory.winners && handHistory.winners.map((w, idx) => (
                <div key={idx} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'rgba(212, 175, 55, 0.1)', padding: '8px', borderRadius: '6px', marginBottom: '5px', border: '1px solid rgba(212, 175, 55, 0.3)' }}>
                  <span style={{ color: '#D4AF37', fontSize: '0.85rem', fontWeight: 'bold' }}>🏆 {w.username}</span>
                  <div style={{ display: 'flex', gap: '4px', background: 'rgba(0,0,0,0.5)', padding: '3px 6px', borderRadius: '4px' }}>
                    {w.cards && w.cards.map((c, i) => <PlayingCard key={i} cardString={c} width="20px" height="28px" />)}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {isChatOpen && (
          <div style={{ width: '260px', height: '160px', background: 'rgba(11, 18, 32, 0.9)', border: '1px solid #333', borderRadius: '8px', display: 'flex', flexDirection: 'column', padding: '10px' }}>
            <div style={{ flex: 1, overflowY: 'auto', color: '#ccc', fontSize: '0.8rem', display: 'flex', flexDirection: 'column', gap: '5px' }}>
              {chatMessages.map((msg, i) => (<div key={i}><span style={{ color: msg.type === 'system' ? '#3b82f6' : '#D4AF37', fontWeight: 'bold' }}>{msg.user}:</span> {msg.text}</div>))}
              <div ref={chatEndRef} />
            </div>
            <form onSubmit={sendChatMessage} style={{ display: 'flex', gap: '5px', marginTop: '5px' }}>
              <input type="text" value={chatInput} onChange={(e) => setChatInput(e.target.value)} placeholder="Di algo..." style={{ flex: 1, background: '#1B1C24', border: '1px solid #333', color: '#fff', padding: '6px', borderRadius: '4px', outline: 'none', fontSize: '0.8rem' }} />
              <button type="submit" style={{ background: '#D4AF37', border: 'none', color: '#000', padding: '0 12px', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}>➤</button>
            </form>
          </div>
        )}

        {!isChatOpen && <button onClick={() => { setIsChatOpen(true); setIsHistoryOpen(false); }} style={{ alignSelf: 'flex-start', background: '#0B1220', color: '#fff', border: '1px solid #333', padding: '6px 12px', borderRadius: '5px', cursor: 'pointer', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: '5px' }}>💬 Chat</button>}
      </div>
      )}

      {/* 🔥 MÓVIL: chat como cajón a pantalla completa desde la izquierda */}
      {isMobile && isChatOpen && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', zIndex: 900 }} onClick={() => setIsChatOpen(false)}>
          <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: '82vw', maxWidth: '340px', background: '#0B1220', borderRight: '1px solid #333', display: 'flex', flexDirection: 'column' }} onClick={(e) => e.stopPropagation()}>
            <div style={{ padding: '12px 14px', borderBottom: '1px solid #333', display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: '#1B1C24' }}>
              <h4 style={{ margin: 0, color: '#D4AF37', fontSize: '0.9rem', fontWeight: 'bold' }}>💬 Chat de la mesa</h4>
              <button onClick={() => setIsChatOpen(false)} style={{ background: 'transparent', border: 'none', color: '#888', cursor: 'pointer', fontSize: '1.2rem' }}>✕</button>
            </div>
            <div style={{ flex: 1, overflowY: 'auto', padding: '10px 14px', color: '#ccc', fontSize: '0.82rem', display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {chatMessages.map((msg, i) => (<div key={i}><span style={{ color: msg.type === 'system' ? '#3b82f6' : '#D4AF37', fontWeight: 'bold' }}>{msg.user}:</span> {msg.text}</div>))}
              <div ref={chatEndRef} />
            </div>
            <form onSubmit={sendChatMessage} style={{ display: 'flex', gap: '6px', padding: '10px', borderTop: '1px solid #333', paddingBottom: 'calc(10px + env(safe-area-inset-bottom))' }}>
              <input type="text" value={chatInput} onChange={(e) => setChatInput(e.target.value)} placeholder="Di algo..." style={{ flex: 1, background: '#1B1C24', border: '1px solid #333', color: '#fff', padding: '10px', borderRadius: '8px', outline: 'none', fontSize: '0.85rem' }} />
              <button type="submit" style={{ background: '#D4AF37', border: 'none', color: '#000', padding: '0 16px', borderRadius: '8px', fontWeight: 'bold', cursor: 'pointer' }}>➤</button>
            </form>
          </div>
        </div>
      )}

      {/* 🔥 MÓVIL: tus cartas SIEMPRE visibles sobre el panel de acciones.
          Antes desaparecían justo cuando llegaba tu turno (el momento en que
          más las necesitas). El offset se adapta a la altura del panel.
          🔥 VISUAL: durante tu turno se alinean a la IZQUIERDA para no tapar
          la caja de fichas del rival de abajo-centro. */}
      {isMobile && myCards.length > 0 && !isBroke && !isSpectatorMode && mySeatIndex !== -1 && (() => {
        // 🔥 GUÍA DE MANO (móvil): insignia con el nombre de la jugada + mini-cartas
        // sobre mis cartas fijas, igual que el panel junto al jugador en escritorio
        const myBest = (isHandInProgress && state.communityCards.length >= 3)
          ? getBestHandFrontend(myCards, state.communityCards, gameType)
          : null;
        // 🔥 CLUBGG (refs 4-dic): PORTAL al body — holder de cartas en abanico
        // fijado a la ESQUINA INFERIOR-IZQUIERDA (como ClubGG), siempre sobre el
        // panel de acciones (bottom calculado con su altura real)
        // 🔥 (4-dic PM): la INSIGNIA va FIJA arriba-izquierda (zona libre que
        // pidió el usuario, junto al asiento del arco superior-izquierdo);
        // el HOLDER de cartas sigue abajo-izquierda sobre el panel
        return (
        <>
        {myBest && createPortal(
        <div style={{
          position: 'fixed', top: 130, left: 8, zIndex: 9999,
          display: 'flex', alignItems: 'center', gap: '1px', background: 'rgba(20, 20, 20, 0.95)', padding: '2px 5px', borderRadius: '5px', border: '1px solid rgba(255,215,0,0.5)', boxShadow: '0 4px 8px rgba(0,0,0,0.8)'
        }}>
          <span style={{ color: '#F5E663', fontWeight: '900', fontSize: '0.62rem', padding: '0 4px', whiteSpace: 'nowrap' }}>{myBest.name}</span>
          {myBest.cards.map((c, i) => <PlayingCard key={i} cardString={c} width="16px" height="22px" />)}
        </div>,
        document.body
        )}
        {createPortal(
        <div style={{
          position: 'fixed',
          bottom: panelH + 10,
          left: '10px',
          display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '5px',
          zIndex: 9999, transition: 'bottom 0.2s ease'
        }}>
          {/* Holder estilo ClubGG: bandeja oscura con las cartas en abanico */}
          <div style={{
            display: 'flex', alignItems: 'flex-end',
            background: 'rgba(13, 18, 30, 0.92)',
            padding: '8px 10px 7px', borderRadius: '14px',
            border: '1px solid rgba(212, 175, 55, 0.55)',
            boxShadow: '0 6px 16px rgba(0,0,0,0.75)'
          }}>
            {myCards.map((c, i, arr) => (
              <PlayingCard key={i} cardString={c} width={arr.length > 2 ? '40px' : '48px'} height={arr.length > 2 ? '58px' : '68px'}
                style={{
                  transform: `rotate(${(i - (arr.length - 1) / 2) * 7}deg)`,
                  marginLeft: i > 0 ? '-8px' : '0', zIndex: i
                }} animate={true} />
            ))}
          </div>
          {isOmaha && !isMyTurn && (
            <div style={{
              position: 'absolute', bottom: '-20px', left: '50%', transform: 'translateX(-50%)',
              whiteSpace: 'nowrap', background: 'rgba(11,18,32,0.92)', border: '1px solid rgba(59,130,246,0.55)',
              color: '#60a5fa', fontSize: '0.6rem', fontWeight: 'bold', padding: '2px 8px', borderRadius: '9px'
            }}>
              Usa exactamente 2
            </div>
          )}
        </div>,
        document.body
        )}
        </>
        );
      })()}

      {/* PANEL DE APUESTAS */}
      <div ref={actionPanelRef} className="action-panel" style={{ position: 'absolute', bottom: isMobile ? 0 : '20px', right: isMobile ? 0 : '20px', left: isMobile ? 0 : 'auto', zIndex: 100, display: 'flex', flexDirection: 'column', gap: isMobile ? '6px' : '8px', width: isMobile ? '100%' : '360px', padding: isMobile ? '8px 10px calc(8px + env(safe-area-inset-bottom))' : '0', background: isMobile ? '#0B1220' : 'transparent', borderTop: isMobile ? '2px solid #2d3748' : 'none', borderRadius: isMobile ? '14px 14px 0 0' : '0' }}>

        {!isMobile && isHandInProgress && !isBroke && mySeatIndex !== -1 && !isSpectatorMode && (
          <div style={{ display: 'flex', gap: '4px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
            <button onClick={() => { setRaiseAmount(Math.max(Math.floor(state.pot * 0.33), minValidRaise)); setShowManualBet(true); }} style={{ flex: 1, padding: isMobile ? '8px 0' : '6px 0', background: '#1B1C24', color: '#aaa', border: '1px solid #333', borderRadius: '5px', cursor: 'pointer', fontSize: isMobile ? '0.7rem' : '0.75rem' }}>33%</button>
            <button onClick={() => { setRaiseAmount(Math.max(Math.floor(state.pot * 0.50), minValidRaise)); setShowManualBet(true); }} style={{ flex: 1, padding: isMobile ? '8px 0' : '6px 0', background: '#1B1C24', color: '#aaa', border: '1px solid #333', borderRadius: '5px', cursor: 'pointer', fontSize: isMobile ? '0.7rem' : '0.75rem' }}>50%</button>
            <button onClick={() => { setRaiseAmount(Math.max(Math.floor(state.pot * 0.75), minValidRaise)); setShowManualBet(true); }} style={{ flex: 1, padding: isMobile ? '8px 0' : '6px 0', background: '#1B1C24', color: '#aaa', border: '1px solid #333', borderRadius: '5px', cursor: 'pointer', fontSize: isMobile ? '0.7rem' : '0.75rem' }}>75%</button>
            <button onClick={() => { setRaiseAmount(me ? me.chips + me.currentBet : 0); setShowManualBet(true); }} style={{ flex: 1, padding: isMobile ? '8px 0' : '6px 0', background: '#1B1C24', color: '#D4AF37', border: '1px solid #D4AF37', borderRadius: '5px', cursor: 'pointer', fontSize: isMobile ? '0.7rem' : '0.75rem', fontWeight: 'bold' }}>All-In</button>
          </div>
        )}

        {isHandInProgress && !isBroke && mySeatIndex !== -1 && !isSpectatorMode && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', background: '#0B1220', padding: isMobile ? '6px 8px' : '10px', borderRadius: '8px', border: '1px solid #333' }}>
            <button onClick={() => setRaiseAmount(prev => Math.max(minValidRaise, prev - (state.bigBlind || 1)))} style={{ width: isMobile ? '32px' : '25px', height: isMobile ? '32px' : '25px', background: '#333', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>-</button>
            <input type="range" value={raiseAmount} onChange={e => { setRaiseAmount(Number(e.target.value)); setShowManualBet(true); }} min={minValidRaise} step={state.bigBlind || 1} max={me ? me.chips + me.currentBet : 100} disabled={!isMyTurn} style={{ flex: 1, accentColor: '#D4AF37' }} />
            <button onClick={() => setRaiseAmount(prev => Math.min(me ? me.chips + me.currentBet : 100, prev + (state.bigBlind || 1)))} style={{ width: isMobile ? '32px' : '25px', height: isMobile ? '32px' : '25px', background: '#333', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>+</button>
            {!isMobile ? (
              <input type="number" value={raiseAmount} onChange={e => { setRaiseAmount(Number(e.target.value)); setShowManualBet(true); }} style={{ width: isMobile ? '58px' : '60px', background: '#1B1C24', color: '#fff', border: '1px solid #333', padding: '5px', borderRadius: '4px', textAlign: 'center', fontWeight: 'bold' }} />
            ) : (
              <button disabled={!isMyTurn} onClick={() => { playSound('chipBet'); action('raise', actualRaiseAmount); }} style={{ padding: '7px 12px', background: isMyTurn ? 'linear-gradient(180deg, #e2b04a, #b48521)' : '#1a1a1a', color: isMyTurn ? '#000' : '#444', border: 'none', borderRadius: '8px', fontWeight: 'bold', fontSize: '0.78rem', cursor: isMyTurn ? 'pointer' : 'not-allowed', whiteSpace: 'nowrap' }}>
                {toCall > 0 ? `Subir ${actualRaiseAmount}` : `Apostar ${actualRaiseAmount}`}
              </button>
            )}
          </div>
        )}

        {isMobile && isHandInProgress && !isBroke && mySeatIndex !== -1 && !isSpectatorMode && (
          <>
          {/* 🔥 CLUBGG (refs 4-dic): barra de acciones en 2 columnas —
              izquierda: No ir + Pasar/Igualar; derecha: subidas rápidas
              (Pot / 75% / 50% / 33% / All-In) con monto EXACTO como ClubGG
              (75% del bote 12 → "Apostar 9", 50% → 6, 33% → 3.96 ✓) */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.25fr', gap: '6px' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <button className="action-btn" disabled={!isMyTurn} onClick={() => { playSound('fold'); action('fold'); }} style={{ flex: 1, padding: '10px 0', minHeight: '52px', background: isMyTurn ? '#3a4150' : '#1a1a1a', color: isMyTurn ? '#fff' : '#444', border: '1px solid rgba(255,255,255,0.15)', borderRadius: '10px', fontWeight: 'bold', fontSize: '0.95rem', cursor: isMyTurn ? 'pointer' : 'not-allowed' }}>No ir</button>
              <button className="action-btn" disabled={!isMyTurn} onClick={() => { playSound(toCall > 0 ? 'call' : 'check'); action(toCall > 0 ? 'call' : 'check'); }} style={{ flex: 1, padding: '10px 0', minHeight: '52px', background: isMyTurn ? 'linear-gradient(180deg, #ffffff, #cfcfcf)' : '#1a1a1a', color: isMyTurn ? '#111' : '#444', border: 'none', borderRadius: '10px', fontWeight: 'bold', fontSize: '0.95rem', cursor: isMyTurn ? 'pointer' : 'not-allowed' }}>
                {toCall > 0 ? `Igualar ${toCall}` : 'Pasar'}
              </button>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
              {[
                { label: 'Pot', amt: state.pot + toCall * 2 },
                { label: '75%', amt: Math.ceil(toCall + (state.pot + toCall) * 0.75) },
                { label: '50%', amt: Math.ceil(toCall + (state.pot + toCall) * 0.5) },
                { label: '33%', amt: Math.ceil(toCall + (state.pot + toCall) * 0.33) },
                { label: 'All-In', amt: me ? me.chips + me.currentBet : 0 },
              ].filter(o => o.label === 'All-In' || (o.amt >= minValidRaise && o.amt <= (me ? me.chips + me.currentBet : 0))).map((opt, oi) => {
                const sendAmt = Math.min(opt.amt, me ? me.chips + me.currentBet : opt.amt);
                return (
                  <button key={oi} className="action-btn" disabled={!isMyTurn} onClick={() => { setRaiseAmount(sendAmt); playSound('chipBet'); action('raise', sendAmt); }} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '6px', padding: '6px 10px', background: isMyTurn ? (opt.label === 'All-In' ? 'linear-gradient(180deg, #e2b04a, #b48521)' : '#141B28') : '#1a1a1a', color: isMyTurn ? '#fff' : '#444', border: opt.label === 'All-In' ? 'none' : '1px solid #2d3748', borderRadius: '8px', cursor: isMyTurn ? 'pointer' : 'not-allowed', fontSize: '0.72rem', fontWeight: 'bold' }}>
                    <span style={{ color: opt.label === 'All-In' ? (isMyTurn ? '#000' : '#444') : (isMyTurn ? '#9fb3c8' : '#444'), fontSize: '0.66rem' }}>{opt.label}</span>
                    <span style={{ color: opt.label === 'All-In' ? (isMyTurn ? '#000' : '#444') : (isMyTurn ? '#F5E663' : '#444') }}>{opt.label === 'All-In' ? 'ALL-IN' : (toCall > 0 ? `Subir a ${sendAmt}` : `Apostar ${sendAmt}`)}</span>
                  </button>
                );
              })}
            </div>
          </div>
          </>
        )}

        <div style={{ display: 'flex', gap: isMobile ? '6px' : '8px' }}>
          {isSpectatorMode ? (
            <span style={{ color: '#D4AF37', fontWeight: 'bold', width: '100%', textAlign: 'center', background: '#0B1220', padding: '15px', borderRadius: '8px', border: '1px solid #D4AF37' }}>Modo Espectador 👁️</span>
          ) : mySeatIndex === -1 ? (
            <span style={{ color: '#888', fontWeight: 'bold', width: '100%', textAlign: 'center', background: '#0B1220', padding: '15px', borderRadius: '8px' }}>Toma asiento para jugar</span>
          ) : isBroke ? (
            <span style={{ color: '#ef4444', fontWeight: 'bold', width: '100%', textAlign: 'center', background: '#0B1220', padding: '15px', borderRadius: '8px' }}>Sin fichas - Eliminado</span>
          ) : !isHandInProgress ? (
            <span style={{ color: '#888', fontWeight: 'bold', width: '100%', textAlign: 'center', background: '#0B1220', padding: '15px', borderRadius: '8px' }}>Esperando nueva mano...</span>
          ) : !isMobile ? (
            <>
              <button className="action-btn" disabled={!isMyTurn} onClick={() => { playSound('fold'); action('fold'); }} style={{ flex: 1, padding: isMobile ? '14px 0' : '15px 0', minHeight: isMobile ? '48px' : undefined, background: isMyTurn ? 'linear-gradient(180deg, #d32f2f 0%, #b71c1c 100%)' : '#1a1a1a', color: isMyTurn ? '#fff' : '#444', border: 'none', borderRadius: '8px', fontWeight: 'bold', fontSize: isMobile ? '0.95rem' : '1rem', cursor: isMyTurn ? 'pointer' : 'not-allowed' }}>Pasar</button>
              <button className="action-btn" disabled={!isMyTurn} onClick={() => { playSound(toCall > 0 ? 'call' : 'check'); action(toCall > 0 ? 'call' : 'check'); }} style={{ flex: 1.4, padding: isMobile ? '14px 0' : '15px 0', minHeight: isMobile ? '48px' : undefined, background: isMyTurn ? 'linear-gradient(180deg, #1976d2 0%, #0d47a1 100%)' : '#1a1a1a', color: isMyTurn ? '#fff' : '#444', border: 'none', borderRadius: '8px', fontWeight: 'bold', fontSize: isMobile ? '0.95rem' : '1rem', cursor: isMyTurn ? 'pointer' : 'not-allowed' }}>
                {toCall > 0 ? `Igualar ${toCall}` : 'Pasar turno'}
              </button>
              <button className="action-btn" disabled={!isMyTurn} onClick={() => { playSound('chipBet'); action('raise', actualRaiseAmount); }} style={{ flex: 1.4, padding: isMobile ? '14px 0' : '15px 0', minHeight: isMobile ? '48px' : undefined, background: isMyTurn ? 'linear-gradient(180deg, #e2b04a 0%, #b48521 100%)' : '#1a1a1a', color: isMyTurn ? '#000' : '#444', border: 'none', borderRadius: '8px', fontWeight: 'bold', fontSize: isMobile ? '0.95rem' : '1rem', cursor: isMyTurn ? 'pointer' : 'not-allowed' }}>
                {toCall > 0 ? `Subir a ${actualRaiseAmount}` : `Apostar ${actualRaiseAmount}`}
              </button>
            </>
          ) : null}
        </div>
      </div>

      {/* ⚙️ MODAL DE AJUSTES DE MESA */}
      {isSettingsOpen && (
        <div
          onClick={() => setIsSettingsOpen(false)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.85)', zIndex: 99999, display: 'flex', justifyContent: 'center', alignItems: 'center', backdropFilter: 'blur(8px)' }}
        >
          <div
            onClick={e => e.stopPropagation()}
            style={{ background: '#171b24', padding: '30px', borderRadius: '14px', width: '440px', maxWidth: '92vw', border: '1px solid #2d3748', boxShadow: '0 20px 50px rgba(0,0,0,0.9)', animation: 'settingsPop 0.25s ease-out' }}
          >
            <h2 style={{ color: '#D4AF37', margin: '0 0 5px 0', fontSize: '1.4rem', textAlign: 'center', fontWeight: '900' }}>
              ⚙️ Ajustes de Mesa
            </h2>
            <p style={{ color: '#718096', fontSize: '0.8rem', textAlign: 'center', margin: '0 0 20px 0' }}>
              Configura sonidos y efectos visuales
            </p>

            {/* 🔊 Sonido */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '15px 0', borderBottom: '1px solid #2d3748' }}>
              <div>
                <div style={{ color: '#fff', fontWeight: 'bold', fontSize: '0.95rem' }}>🔊 Efectos de sonido</div>
                <div style={{ color: '#718096', fontSize: '0.78rem', marginTop: '3px' }}>Cartas, fichas, turnos y victoria</div>
              </div>
              <div
                onClick={toggleSound}
                className="settings-toggle"
                style={{ background: soundEnabled ? '#10b981' : '#4a5568' }}
              >
                <div className="settings-toggle-circle" style={{ left: soundEnabled ? '25px' : '3px' }} />
              </div>
            </div>

            {/* 🔉 Volumen */}
            <div style={{ padding: '15px 0', borderBottom: '1px solid #2d3748', opacity: soundEnabled ? 1 : 0.4 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', color: '#fff', fontWeight: 'bold', marginBottom: '10px', fontSize: '0.95rem' }}>
                <span>🔉 Volumen</span>
                <span style={{ color: '#D4AF37' }}>{Math.round(volume * 100)}%</span>
              </div>
              <input
                type="range" min={0} max={1} step={0.05} value={volume}
                disabled={!soundEnabled}
                onChange={e => handleVolumeChange(Number(e.target.value))}
                style={{ width: '100%', accentColor: '#D4AF37' }}
              />
              <button
                onClick={() => soundEngineRef.current?.turnAlert()}
                disabled={!soundEnabled}
                style={{ marginTop: '10px', padding: '6px 14px', background: '#2d3748', color: '#fff', border: 'none', borderRadius: '6px', cursor: soundEnabled ? 'pointer' : 'not-allowed', fontSize: '0.78rem', fontWeight: 'bold' }}
              >
                ▶ Probar sonido
              </button>
            </div>

            {/* ✨ Animaciones */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '15px 0' }}>
              <div>
                <div style={{ color: '#fff', fontWeight: 'bold', fontSize: '0.95rem' }}>✨ Animaciones y efectos</div>
                <div style={{ color: '#718096', fontSize: '0.78rem', marginTop: '3px' }}>Reparto de cartas, fichas, confetti</div>
              </div>
              <div
                onClick={toggleAnimations}
                className="settings-toggle"
                style={{ background: animationsEnabled ? '#10b981' : '#4a5568' }}
              >
                <div className="settings-toggle-circle" style={{ left: animationsEnabled ? '25px' : '3px' }} />
              </div>
            </div>

            <button
              onClick={() => setIsSettingsOpen(false)}
              style={{ width: '100%', marginTop: '20px', padding: '13px', background: 'linear-gradient(180deg, #D4AF37 0%, #b48521 100%)', color: '#000', border: 'none', borderRadius: '8px', fontWeight: 'bold', fontSize: '1rem', cursor: 'pointer' }}
            >
              Cerrar
            </button>
          </div>
        </div>
      )}

      {/* MODAL DE ELIMINACIÓN / SIN FICHAS */}
      {showBustModal && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.85)', backdropFilter: 'blur(5px)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 9999 }}>
          <div style={{ background: 'linear-gradient(180deg, #1A1C23 0%, #0d0f14 100%)', border: '1px solid #333', borderRadius: '15px', width: '420px', padding: '30px', textAlign: 'center', boxShadow: '0 20px 50px rgba(0,0,0,0.9)' }}>

            <h2 style={{ color: '#fff', fontSize: '1.4rem', marginBottom: '10px', marginTop: 0, fontWeight: 'bold' }}>
              {isTournament ? '☠️ Eliminado del Torneo' : (isPractice ? 'Liquidación de Fichas' : 'Sin Saldo en Mesa')}
            </h2>
            <p style={{ color: '#aaa', fontSize: '0.9rem', marginBottom: '20px' }}>
              {isTournament
                ? 'Te has quedado sin fichas de torneo. Puedes seguir viendo la mesa como espectador o salir al lobby.'
                : isPractice
                ? 'Te has quedado sin fichas en la Sala de Práctica.'
                : 'Te has quedado sin saldo en esta mesa. Tu saldo actual es de 0 NTX-20.'}
            </p>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>

              {!isPractice && !isTournament && (
                <button
                  onClick={() => {
                    setShowBustModal(false);
                    setSelectedSeat(mySeatIndex);
                    setBuyInAmount(minBuyIn);
                    setShowBuyInModal(true);
                  }}
                  style={{ padding: '15px', background: 'linear-gradient(180deg, #D4AF37 0%, #b48521 100%)', color: '#000', border: 'none', borderRadius: '8px', cursor: 'pointer', fontWeight: 'bold', fontSize: '1rem' }}
                >
                  Comprar más (NTX-20)
                </button>
              )}

              <button
                onClick={() => {
                  setShowBustModal(false);
                  setIsSpectatorMode(true);
                }}
                style={{ padding: '15px', background: '#1B1C24', color: '#fff', border: '1px solid #444', borderRadius: '8px', cursor: 'pointer', fontWeight: 'bold', fontSize: '1rem' }}
              >
                Quedarme de Espectador 👁️
              </button>

              <button
                onClick={() => {
                  setShowBustModal(false);
                  executeLeaveTable();
                }}
                style={{ padding: '15px', background: '#E67E22', color: '#fff', border: 'none', borderRadius: '8px', cursor: 'pointer', fontWeight: 'bold', fontSize: '1rem' }}
              >
                Salir al Lobby 🚪
              </button>

            </div>
          </div>
        </div>
      )}

      {/* MODAL DE CONFIRMACIÓN PARA SALIR */}
      {showExitConfirm && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.75)', backdropFilter: 'blur(5px)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 9999 }}>
          <div style={{ background: '#1A1C23', border: '1px solid #333', borderRadius: '10px', width: '380px', padding: '30px', textAlign: 'center', boxShadow: '0 20px 50px rgba(0,0,0,0.9)' }}>
            <h2 style={{ color: '#fff', fontSize: '1.3rem', marginBottom: '15px', marginTop: 0, fontWeight: 'bold' }}>Confirmar para salir</h2>
            <p style={{ color: '#ccc', fontSize: '0.95rem', marginBottom: '25px', lineHeight: '1.4' }}>
              {isTournament
                ? '¿Confirmas abandonar el torneo? PERDERÁS todas tus fichas de torneo y ya no podrás volver a entrar.'
                : '¿Confirmas el regreso al vestíbulo? Saldrá de la habitación inmediatamente después de la confirmación.'}
            </p>
            <div style={{ display: 'flex', gap: '15px', justifyContent: 'center' }}>
              <button
                onClick={() => setShowExitConfirm(false)}
                style={{ flex: 1, padding: '12px', background: '#333', color: '#fff', border: 'none', borderRadius: '6px', fontSize: '1rem', fontWeight: 'bold', cursor: 'pointer' }}
              >
                Cancelar
              </button>
              <button
                onClick={executeLeaveTable}
                style={{ flex: 1, padding: '12px', background: '#27AE60', color: '#fff', border: 'none', borderRadius: '6px', fontSize: '1rem', fontWeight: 'bold', cursor: 'pointer' }}
              >
                Seguro
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 🏆 MTT: MODAL DE PODIO FINAL DEL TORNEO */}
      {tournamentFinished && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.88)', backdropFilter: 'blur(6px)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 99999 }}>
          <div style={{ background: 'linear-gradient(180deg, #1A1C23 0%, #0d0f14 100%)', border: '1px solid #D4AF37', borderRadius: '16px', width: '420px', maxWidth: '92vw', padding: '30px', textAlign: 'center', boxShadow: '0 20px 60px rgba(0,0,0,0.9), 0 0 40px rgba(212,175,55,0.15)', animation: 'settingsPop 0.3s ease-out' }}>
            <h2 style={{ color: '#D4AF37', fontSize: '1.5rem', margin: '0 0 5px', fontWeight: '900' }}>
              {tournamentFinished.practice ? '🎉 ¡FIN DEL TORNEO!' : '🏆 TORNEO FINALIZADO'}
            </h2>
            {tournamentFinished.title && <p style={{ color: '#718096', fontSize: '0.85rem', margin: '0 0 18px' }}>{tournamentFinished.title}</p>}
            {tournamentFinished.prizePool > 0 && (
              <p style={{ color: '#00e676', fontWeight: 'bold', margin: '0 0 18px' }}>Prize pool: {tournamentFinished.prizePool} NTX-20</p>
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '20px' }}>
              {(tournamentFinished.podium || []).map((p) => (
                <div key={p.position} style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  background: p.position === 1 ? 'rgba(212,175,55,0.12)' : 'rgba(255,255,255,0.04)',
                  border: p.position === 1 ? '1px solid rgba(212,175,55,0.5)' : '1px solid #2d3748',
                  borderRadius: '10px', padding: '12px 16px'
                }}>
                  <span style={{ color: '#fff', fontWeight: 'bold' }}>
                    {p.position === 1 ? '🥇' : p.position === 2 ? '🥈' : '🥉'} {p.position}º · {p.username}
                  </span>
                  {p.prize ? <span style={{ color: '#00e676', fontWeight: 'bold' }}>{p.prize} NTX-20</span> : <span style={{ color: '#718096' }}>-</span>}
                </div>
              ))}
            </div>
            <button
              onClick={() => { setTournamentFinished(null); onExitRef.current && onExitRef.current(); }}
              style={{ width: '100%', padding: '14px', background: 'linear-gradient(180deg, #D4AF37 0%, #b48521 100%)', color: '#000', border: 'none', borderRadius: '8px', fontWeight: 'bold', fontSize: '1rem', cursor: 'pointer' }}
            >
              Volver al lobby
            </button>
          </div>
        </div>
      )}

      {/* MODAL COMPRAR FICHAS */}
      {!isPractice && showBuyInModal && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.85)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 200, backdropFilter: 'blur(5px)' }}>
          <div style={{ background: '#1a1d24', padding: '25px 35px', borderRadius: '12px', width: '400px', border: '1px solid #333', boxShadow: '0 20px 50px rgba(0,0,0,0.9)' }}>
            <h2 style={{ color: '#fff', margin: '0 0 5px 0', fontSize: '1.5rem', textAlign: 'center' }}>Comprar Fichas</h2>
            <p style={{ color: '#888', margin: '0 0 20px 0', fontSize: '0.9rem', textAlign: 'center' }}>Saldo: {userBalance.toFixed(2)} NTX</p>
            <input type="range" min={minBuyIn} max={maxBuyIn} value={buyInAmount} onChange={(e) => setBuyInAmount(Number(e.target.value))} style={{ width: '100%', accentColor: '#D4AF37' }} />
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '10px', color: '#D4AF37', fontWeight: 'bold' }}>
              <span>{minBuyIn}</span><span style={{ fontSize: '1.2rem' }}>{buyInAmount}</span><span>{maxBuyIn}</span>
            </div>
            <div style={{ display: 'flex', gap: '10px', marginTop: '25px' }}>
              <button onClick={() => { setShowBuyInModal(false); setSelectedSeat(null); }} disabled={isBuyingIn} style={{ flex: 1, padding: '12px', background: '#333', color: '#fff', border: 'none', borderRadius: '6px', cursor: isBuyingIn ? 'not-allowed' : 'pointer', fontWeight: 'bold' }}>Cancelar</button>
              <button onClick={confirmBuyIn} disabled={buyInAmount > userBalance || isBuyingIn} style={{ flex: 1, padding: '12px', background: (buyInAmount > userBalance || isBuyingIn) ? '#222' : 'linear-gradient(180deg, #D4AF37 0%, #b48521 100%)', color: (buyInAmount > userBalance || isBuyingIn) ? '#555' : '#000', border: 'none', borderRadius: '6px', fontWeight: 'bold', cursor: (buyInAmount > userBalance || isBuyingIn) ? 'not-allowed' : 'pointer' }}>
                {isBuyingIn ? 'Procesando...' : 'Pagar'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 🔥 TIENDA: burbujas de emojis de los jugadores en la mesa */}
      <div style={{ position: 'fixed', bottom: isMobile ? '190px' : '140px', left: '14px', zIndex: 9500, display: 'flex', flexDirection: 'column', gap: '6px', pointerEvents: 'none' }}>
        {emoteBubbles.map(b => (
          <div key={b.id} style={{ background: 'rgba(20,24,32,0.92)', border: '1px solid #2d3748', borderRadius: '16px', padding: '6px 12px', color: '#fff', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: '8px', animation: 'popIn 0.25s ease-out', boxShadow: '0 4px 14px rgba(0,0,0,0.6)' }}>
            <span style={{ fontSize: '1.4rem' }}>{b.emote}</span>
            <span style={{ color: '#a0aec0' }}>{b.username}</span>
          </div>
        ))}
      </div>

      {/* 🔥 TIENDA: botón + selector de emojis (solo los comprados).
          En escritorio se coloca a la IZQUIERDA del panel de acciones para no
          tapar el botón de All-In; en móvil queda sobre el panel. */}
      <div style={{ position: 'fixed', bottom: isMobile ? panelH + 24 : '30px', right: isMobile ? '14px' : '420px', zIndex: 9501 }}>
        {showEmotePicker && (
          <div style={{ position: 'absolute', bottom: '55px', right: 0, background: '#1a1d24', border: '1px solid #2d3748', borderRadius: '12px', padding: '10px', display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '8px', boxShadow: '0 10px 30px rgba(0,0,0,0.8)', animation: 'settingsPop 0.2s ease-out' }}>
            {ownedEmotes.length === 0 ? (
              <div style={{ gridColumn: '1 / -1', color: '#888', fontSize: '0.78rem', textAlign: 'center', padding: '6px', maxWidth: '180px' }}>Sin emojis todavía. Cómpralos en la Tienda</div>
            ) : ownedEmotes.map(e => (
              <button key={e.id} onClick={() => sendEmote(e.value)} style={{ background: '#12141a', border: '1px solid #2d3748', borderRadius: '10px', fontSize: '1.5rem', padding: '8px', cursor: 'pointer' }}>{e.value}</button>
            ))}
          </div>
        )}
        <button
          onClick={() => setShowEmotePicker(v => !v)}
          style={{ width: '44px', height: '44px', borderRadius: '50%', background: '#1a1d24', border: '1px solid #2d3748', fontSize: '1.3rem', cursor: 'pointer', boxShadow: '0 4px 14px rgba(0,0,0,0.6)' }}
          title="Emojis"
        >
          😀
        </button>
      </div>
    </div>
  );
}
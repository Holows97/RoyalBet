// 🔥 SOLO PREVIEW: montar PokerTable real con props de prueba (sin App ni login).
// El socket real se sustituye por el mock con alias en vite.preview.config.js.
import React from 'react';
import { createRoot } from 'react-dom/client';
import PokerTable from './PokerTable';

const params = new URLSearchParams(window.location.search);
const game = ['holdem', 'omaha', 'shortdeck'].includes(params.get('game')) ? params.get('game') : 'holdem';

window.__PREVIEW__ = {
  gameType: game,
  freeze: params.get('freeze') || '',
  turn: params.get('turn') || 'me',
  seats: Number(params.get('seats') || 6),
  username: params.get('me') || 'MiJugador',
};

const user = {
  id: 1,
  username: window.__PREVIEW__.username,
  avatar_url: '',
  email: 'preview@royalbet.local',
};

const names = { holdem: "HOLD'EM", omaha: 'OMAHA', shortdeck: 'SHORT DECK' };
const ids = { holdem: 'holdem-1-2', omaha: 'omaha-05-1', shortdeck: 'shortdeck-10-20' };

const tableConfig = {
  id: ids[game],
  name: names[game],
  isPractice: true,
  gameType: game,
  buyInLimit: '100 - 250',
};

// Mock del módulo de tienda del componente (fetch real fallará en silencio — ok).
const root = createRoot(document.getElementById('root'));
root.render(
  <PokerTable
    user={user}
    tableConfig={tableConfig}
    onExit={() => {}}
    onMinimize={() => {}}
    isFocused={true}
    onTurnStatus={() => {}}
  />
);

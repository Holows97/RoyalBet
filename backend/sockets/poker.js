const jwt = require('jsonwebtoken');
const { JWT_SECRET } = require('../config');
const { getTable } = require('../services/practice-table');
// ?? IMPORTANTE: Ajusta esta ruta a donde tengas tu conexion a MySQL (ej. pool de mysql2)
const db = require('../db'); 

const disconnectTimeouts = {};
const GRACE_PERIOD_MS = 15000;
const MAX_CHAT_LENGTH = 280;

// ?? CONSTANTE DE REGLA DE NEGOCIO
const MAX_TABLES_ALLOWED = 2;
const PRACTICE_TABLE_ID = 'sala-practica-400';

function cancelDisconnectTimeout(socketId) {
    if (disconnectTimeouts[socketId]) {
        clearTimeout(disconnectTimeouts[socketId]);
        delete disconnectTimeouts[socketId];
    }
}

// ?? FUNCIoN AUXILIAR: Eliminar registro de mesa activa
async function removeActiveTable(userId, socketId) {
    try {
        await db.query(
            'DELETE FROM active_player_tables WHERE user_id = ? AND table_id = ? AND socket_id = ?',
            [userId, PRACTICE_TABLE_ID, socketId]
        );
    } catch (err) {
        console.error('[DB Error] No se pudo eliminar la mesa activa:', err);
    }
}

// ?? FUNCIoN AUXILIAR: Extraer token del handshake
function getSocketToken(socket) {
    return socket.handshake.auth?.token || socket.handshake.query?.token || null;
}

module.exports = function setupPokerSockets(io) {
    // ?? FIX 1: middleware de auth (JWT)
    io.use((socket, next) => {
        const token =
            socket.handshake.auth?.token ||
            socket.handshake.query?.token;

        if (!token) {
            socket.data.user = null;
            return next();
        }
        try {
            const payload = jwt.verify(token, JWT_SECRET);
            socket.data.user = { id: payload.id, username: payload.username };
            next();
        } catch (err) {
            socket.data.user = null;
            next();
        }
    });

    io.on('connection', (socket) => {
        const user = socket.data.user;
        console.log(
            `Jugador conectado: ${socket.id}` +
            (user ? ` (${user.username})` : ' (anonimo)')
        );

        // ?? FIX 2: chat scoped a la sala ¡X acepta string u objeto { user, text, type }
        socket.on('chatMessage', (msg) => {
            let username = user?.username || 'Anonimo';
            let text = '';

            if (typeof msg === 'string') {
                text = msg.trim().slice(0, MAX_CHAT_LENGTH);
            } else if (msg && typeof msg === 'object') {
                username = msg.user || username;
                text = String(msg.text || '').trim().slice(0, MAX_CHAT_LENGTH);
            }

            if (!text) return;

            const rooms = Array.from(socket.rooms).filter(r => r !== socket.id);
            const room = rooms[0];
            if (!room) return;

            io.to(room).emit('chatMessage', {
                user: username,
                username,
                text,
                type: 'user',
                ts: Date.now(),
            });
        });

        socket.on('join_practice_table', async (userData) => {
            if (!user) return socket.emit('error_mesa', 'Debes iniciar sesion');

            const userId = user.id;
            const username = user.username;
            // ?? FIX AVATAR: Extraemos el avatar_url que enviara el frontend
            const avatarUrl = userData?.avatar_url || null;

            const practiceTable = getTable();
            if (!practiceTable) return socket.emit('error_mesa', 'Mesa no inicializada');

            // 1. Verificar si es una RECONEXIoN (ya tiene silla)
            const existingPlayer = practiceTable.seats.find(
                p => p !== null && p.userId === userId
            );
            if (existingPlayer) {
                cancelDisconnectTimeout(existingPlayer.socketId);
                const r = practiceTable.reconnectPlayer(socket.id, userId);
                if (!r.ok) {
                    socket.emit('error_mesa', r.error);
                } else {
                    socket.join(PRACTICE_TABLE_ID);
                    socket.to(PRACTICE_TABLE_ID).emit('player_reconnected', { userId, username });
                    console.log(`[Practica] ${username} reconectado.`);

                    // ?? Actualizar socket_id en la DB para la reconexion
                    try {
                        await db.query(
                            `INSERT INTO active_player_tables (user_id, table_id, socket_id, server_type) 
                             VALUES (?, ?, ?, ?) 
                             ON DUPLICATE KEY UPDATE socket_id = VALUES(socket_id), server_type = VALUES(server_type)`,
                            [userId, PRACTICE_TABLE_ID, socket.id, 'practice']
                        );
                    } catch (dbErr) {
                        console.error('[DB Error] Error al actualizar socket en reconexion:', dbErr);
                    }
                }
                return;
            }

            // 2. Si es un jugador NUEVO, validar la regla de MaXIMO 2 MESAS
            try {
                const [rows] = await db.query(
                    'SELECT COUNT(*) AS total FROM active_player_tables WHERE user_id = ?',
                    [userId]
                );

                if (rows[0].total >= MAX_TABLES_ALLOWED) {
                    return socket.emit('error_mesa', 'Limite alcanzado: No puedes estar en mas de 2 mesas a la vez.');
                }

                // 3. Buscar silla libre
                const emptySeat = practiceTable.seats.findIndex(s => s === null);
                if (emptySeat === -1) {
                    return socket.emit('error_mesa', 'La Sala de Practica esta llena.');
                }

                // 4. Sentar al jugador en el juego
                // ?? FIX AVATAR: Le pasamos el avatarUrl como 6to parametro
                const res = practiceTable.seat(socket.id, userId, username, 400, emptySeat, avatarUrl);
                if (!res.ok) {
                    socket.emit('error_mesa', res.error);
                } else {
                    // 5. GUARDAR EN LA BASE DE DATOS (Mesa Activa) - UPSERT para evitar duplicados
                    await db.query(
                        `INSERT INTO active_player_tables (user_id, table_id, socket_id, server_type) 
                         VALUES (?, ?, ?, ?) 
                         ON DUPLICATE KEY UPDATE socket_id = VALUES(socket_id), server_type = VALUES(server_type)`,
                        [userId, PRACTICE_TABLE_ID, socket.id, 'practice']
                    );
                    
                    socket.join(PRACTICE_TABLE_ID);
                    console.log(`[Practica] ${username} se sento.`);
                }
            } catch (error) {
                console.error('[DB Error] Error al verificar/insertar mesa activa:', error);
                socket.emit('error_mesa', 'Error interno del servidor al intentar sentarse.');
            }
        });

        socket.on('reconnect_player', async () => {
            if (!user) return socket.emit('errorMsg', 'Debes iniciar sesion');
            const practiceTable = getTable();
            if (!practiceTable) return;

            const player = practiceTable.seats.find(
                p => p !== null && p.userId === user.id
            );
            if (!player) {
                console.log('[Practica] Jugador no encontrado para reconectar.');
                return;
            }

            cancelDisconnectTimeout(player.socketId);
            const r = practiceTable.reconnectPlayer(socket.id, user.id);
            if (!r.ok) {
                socket.emit('errorMsg', r.error);
                console.log(`[Practica] Error al reconectar: ${r.error}`);
            } else {
                socket.join(PRACTICE_TABLE_ID);
                socket.to(PRACTICE_TABLE_ID).emit('player_reconnected', {
                    userId: user.id, username: user.username,
                });
                console.log(`[Practica] ${user.username} reconectado exitosamente.`);

                // ?? Actualizar socket_id en la DB para la reconexion
                try {
                    await db.query(
                        `INSERT INTO active_player_tables (user_id, table_id, socket_id, server_type) 
                         VALUES (?, ?, ?, ?) 
                         ON DUPLICATE KEY UPDATE socket_id = VALUES(socket_id), server_type = VALUES(server_type)`,
                        [user.id, PRACTICE_TABLE_ID, socket.id, 'practice']
                    );
                } catch (dbErr) {
                    console.error('[DB Error] Error al actualizar socket en reconexion:', dbErr);
                }
            }
        });

        socket.on('playerAction', (data) => {
            const practiceTable = getTable();
            if (!practiceTable) return;

            // ?? Salvaguarda: Si el jugador tiene 0 fichas (espectador), ignorar acciones
            const player = practiceTable.seats.find(
                p => p !== null && p.socketId === socket.id
            );
            if (player && player.chips === 0) {
                return socket.emit('errorMsg', 'No tienes fichas para actuar. Estas en modo espectador.');
            }

            const action = typeof data === 'string' ? data : data?.action;
            const amount = typeof data === 'object' ? (data?.amount || 0) : 0;
            if (!action) return;

            const res = practiceTable.action(socket.id, action, amount);
            if (!res.ok) socket.emit('errorMsg', res.error);
        });

        // ?? FIX: usar addChips del motor para que gestione el inicio automatico de mano
        socket.on('rebuy_practice', () => {
            const practiceTable = getTable();
            if (!practiceTable) return;

            const player = practiceTable.seats.find(
                p => p !== null && p.socketId === socket.id
            );
            if (!player) {
                return socket.emit('errorMsg', 'No estas en la mesa para recargar.');
            }

            const result = practiceTable.addChips(player.userId, 400);
            if (!result.ok) {
                return socket.emit('errorMsg', result.error);
            }
            console.log(`[Practica] ${player.username} recargo 400 fichas.`);
        });

        // ?? NUEVO EVENTO: Levantarse para ser espectador sin salir de la sala
        socket.on('standUp', async () => {
            const practiceTable = getTable();
            if (!practiceTable) return;
            cancelDisconnectTimeout(socket.id);

            // Buscamos al jugador ANTES de llamar a leave()
            const player = practiceTable.seats.find(p => p !== null && p.socketId === socket.id);
            if (!player) return; // Si no esta sentado, no hace nada

            const token = getSocketToken(socket);
            // Lo quitamos de la mesa (true = ignorar regla de 5 manos)
            const result = practiceTable.leave(socket.id, true, token);

            if (!result.ok) {
                socket.emit('errorMsg', result.error);
                return;
            }

            // Limpiamos la DB
            await removeActiveTable(player.userId, player.socketId);

            // ?? IMPORTANTE: NO emitimos leaveSuccess. El jugador se queda en la sala.
            console.log(`[Practica] ${player.username} se levanto para ver de espectador.`);
        });

        // ?? FIX: pasar authToken a leave() para el cash-out autenticado,
        // manejar errores del motor, y borrar de la DB solo si tuvo exito.
        socket.on('leaveTable', async () => {
            const practiceTable = getTable();
            if (!practiceTable) return;
            cancelDisconnectTimeout(socket.id);

            // Buscamos al jugador ANTES de llamar a leave()
            const player = practiceTable.seats.find(p => p !== null && p.socketId === socket.id);
            
            const token = getSocketToken(socket);
            const result = practiceTable.leave(socket.id, false, token);

            if (!result.ok) {
                socket.emit('errorMsg', result.error);
                return;
            }

            // Solo borrar de la DB si el motor confirmo la salida
            if (player) await removeActiveTable(player.userId, player.socketId);

            // ?? Emitir leaveSuccess para que el frontend vuelva al lobby
            socket.emit('leaveSuccess');
        });

        // ?? FIX: mismo tratamiento para la salida de practica
        socket.on('leave_practice_table', async () => {
            const practiceTable = getTable();
            if (!practiceTable) return;
            cancelDisconnectTimeout(socket.id);

            // Buscamos al jugador ANTES de llamar a leave()
            const player = practiceTable.seats.find(p => p !== null && p.socketId === socket.id);

            const token = getSocketToken(socket);
            const result = practiceTable.leave(socket.id, true, token);

            if (!result.ok) {
                socket.emit('errorMsg', result.error);
                return;
            }

            // Solo borrar de la DB si el motor confirmo la salida
            if (player) await removeActiveTable(player.userId, player.socketId);

            // ?? Emitir leaveSuccess para que el frontend vuelva al lobby
            socket.emit('leaveSuccess');
        });

        socket.on('disconnect', async () => {
            console.log('[Practica] desconectado:', socket.id);
            cancelDisconnectTimeout(socket.id);

            const practiceTable = getTable();
            if (practiceTable) {
                const player = practiceTable.seats.find(
                    p => p !== null && p.socketId === socket.id
                );
                if (player) {
                    // ?? IMPORTANTE: Quitamos la mesa de la DB inmediatamente al desconectar
                    await removeActiveTable(player.userId, player.socketId);

                    socket.to(PRACTICE_TABLE_ID).emit('player_disconnected', {
                        userId: player.userId,
                        username: player.username,
                        graceMs: GRACE_PERIOD_MS,
                    });
                }
            }

            disconnectTimeouts[socket.id] = setTimeout(() => {
                console.log('[Practica] Tiempo de gracia agotado. Eliminando:', socket.id);
                const t = getTable();
                // ?? En disconnect no hay token valido para cash-out (socket ya cerrado).
                // Como es practica, el motor no intenta cash-out, asi que null es seguro.
                if (t) t.leave(socket.id, true, null);
                delete disconnectTimeouts[socket.id];
            }, GRACE_PERIOD_MS);
        });
    });
};
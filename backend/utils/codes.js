// backend/utils/codes.js
// ============================================================
// 🔥 SEGURIDAD (P1-1 / P1-2): códigos de verificación.
//  - generateCode(): 6 dígitos con crypto.randomInt (antes Math.random,
//    que no es criptográficamente seguro).
//  - recordCodeFailure() / clearCodeFailures(): contador en memoria de
//    intentos fallidos por usuario+canal. Al 3er fallo se BORRA el código
//    de la BD: el atacante pierde también el código válido del usuario.
// ============================================================
const crypto = require('crypto');

function generateCode() {
    return String(crypto.randomInt(100000, 1000000));
}

const MAX_FAILURES = 3;
const FAILURE_TTL_MS = 15 * 60 * 1000;
const failures = new Map(); // key -> { count, firstAt }

function failureKey(channel, userId) {
    return `${channel}:${userId}`;
}

// Limpieza perezosa: purga entradas viejas cuando el mapa crece
function pruneFailures() {
    if (failures.size < 500) return;
    const now = Date.now();
    for (const [k, v] of failures) {
        if (now - v.firstAt > FAILURE_TTL_MS) failures.delete(k);
    }
}

/**
 * Registra un intento fallido. Devuelve true si se alcanzó el límite
 * (el llamador debe BORRAR el código de la BD).
 */
function recordCodeFailure(channel, userId) {
    pruneFailures();
    const key = failureKey(channel, userId);
    const now = Date.now();
    const entry = failures.get(key);
    if (!entry || (now - entry.firstAt) > FAILURE_TTL_MS) {
        failures.set(key, { count: 1, firstAt: now });
        return false;
    }
    entry.count += 1;
    return entry.count >= MAX_FAILURES;
}

function clearCodeFailures(channel, userId) {
    failures.delete(failureKey(channel, userId));
}

module.exports = { generateCode, recordCodeFailure, clearCodeFailures };

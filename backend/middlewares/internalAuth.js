// backend/middlewares/internalAuth.js
// ============================================================
// Protección de endpoints INTERNOS de dinero:
//   - /api/poker/internal/cash-out       (llamado por el motor de poker)
//   - /api/poker/internal/consume-buy-in (llamado por el motor de poker)
//   - /api/poker/internal/process-rake   (llamado por el motor de poker)
// El motor (server.js y pokerServer.js) envía el header
//   X-Internal-Token: <INTERNAL_API_TOKEN>
// 🔥 SEGURIDAD (P1-6): ya NO existe token por defecto. En producción el
// proceso exige INTERNAL_API_TOKEN definido (fail-fast, igual que JWT_SECRET);
// con NODE_ENV != production solo avisa en consola para no romper el dev.
// ============================================================
function getInternalToken() {
    const t = process.env.INTERNAL_API_TOKEN;
    if (!t) {
        if (process.env.NODE_ENV === 'production') {
            console.error('❌ FATAL: INTERNAL_API_TOKEN no está definido. Los endpoints internos de dinero quedarían abiertos. Define INTERNAL_API_TOKEN en el .env.');
            process.exit(1);
        }
        console.warn('⚠️  INTERNAL_API_TOKEN no definido (solo permitido fuera de producción). Define INTERNAL_API_TOKEN en tu .env de producción.');
        // Dev-local: token derivado del JWT_SECRET para no usar un valor público fijo
        return `dev-internal-${process.env.JWT_SECRET || 'local'}`;
    }
    return t;
}

function requireInternal(req, res, next) {
    const provided = req.get('x-internal-token') || '';
    if (provided && provided === getInternalToken()) return next();
    return res.status(403).json({ error: 'Token interno inválido' });
}

module.exports = { requireInternal, getInternalToken };

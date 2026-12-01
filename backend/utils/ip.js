function getClientIp(req) {
    // 🔥 SEGURIDAD (P1-4): no confiar en el header X-Forwarded-For que el
    // cliente puede escribir libremente. Express ya resuelve la IP correcta
    // según `app.set('trust proxy', N)` de server.js: si hay proxy de confianza
    // usa el salto validado del XFF; si no, usa socket.remoteAddress.
    // Antes se tomaba el PRIMER valor del header, lo que permitía suplantar
    // IPs "confiables" y saltarse la verificación por correo en el login.
    let ip = req.ip || (req.socket && req.socket.remoteAddress) || '';
    if (ip && ip.includes(',')) {
        ip = ip.split(',')[0].trim();
    }
    if (ip === '::1' || ip === '::ffff:127.0.0.1') ip = '127.0.0.1';
    // Normalizar el prefijo IPv6-mapped de IPv4 (::ffff:1.2.3.4)
    if (ip && ip.startsWith('::ffff:')) ip = ip.slice(7);
    return ip;
}

module.exports = { getClientIp };

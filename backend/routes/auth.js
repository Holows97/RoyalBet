const express = require('express');
const router = express.Router();
const bcrypt = require('bcryptjs');
const jwt = require('jsonwebtoken');
const fetch = require('node-fetch');

const pool = require('../db');
const { JWT_SECRET, FRONTEND_URL } = require('../config');
const { verifyToken, registerSession, invalidateSession } = require('../middlewares/auth');
const { getClientIp } = require('../utils/ip');
const { enviarCorreoVerificacion, enviarCorreoRecuperacion } = require('../utils/email');
// 🔥 FIX (bloqueo "Demasiados intentos"): cubos SEPARADOS por ruta y los
// validadores corren ANTES del limiter → los 400 de forma (campos vacíos,
// formato incorrecto) NO queman intentos; solo los fallos reales de
// credenciales (401) cuentan hacia el bloqueo.
const { loginLimiter, registerLimiter, codeLimiter, pwdResetLimiter } = require('../middlewares/rateLimiter');
// ===========================================================
// VALIDADOR
// ===========================================================
const { validateRegister, validateLogin, validateSetEmail, validateLoginCode } = require('../middlewares/validators');
// 🔥 SEGURIDAD (P1-1 / P1-2): códigos criptográficos + límite de intentos
const { generateCode, recordCodeFailure, clearCodeFailures } = require('../utils/codes');

// ?? NUEVO: Función para generar un ID único de 6 dígitos
// 🔥 P1-1: crypto.randomInt en lugar de Math.random
async function generateUniqueId() {
    let uniqueId;
    let isUnique = false;
    let attempts = 0;
    while (!isUnique && attempts < 20) {
        // Genera un número entre 100000 y 999999
        uniqueId = String(require('crypto').randomInt(100000, 1000000));
        const [rows] = await pool.query('SELECT id FROM users WHERE unique_id = ?', [uniqueId]);
        if (rows.length === 0) {
            isUnique = true;
        }
        attempts++;
    }
    if (!isUnique) throw new Error('No se pudo generar un ID único');
    return uniqueId;
}

router.post('/register', validateRegister, registerLimiter, async (req, res) => {
    const { username, email, phone, password, referred_by } = req.body;
    if (!username || !password) return res.status(400).json({ error: 'Usuario y contrasena obligatorios' });
    try {
        const salt = await bcrypt.genSalt(10);
        const passwordHash = await bcrypt.hash(password, salt);

        // 🔥 SEGURIDAD: validar que el referido existe y no es el propio usuario
        let referrerId = null;
        if (referred_by) {
            const [referrer] = await pool.query('SELECT id FROM users WHERE id = ?', [referred_by]);
            referrerId = referrer.length > 0 ? referred_by : null;
        }

        // ?? NUEVO: Generamos el unique_id antes de insertar
        const uniqueId = await generateUniqueId();

        // ?? MODIFICADO: Agregamos unique_id a la consulta INSERT
        const [result] = await pool.query(
            'INSERT INTO users (username, email, phone, password_hash, referred_by, unique_id) VALUES (?, ?, ?, ?, ?, ?)',
            [username, email || null, phone || null, passwordHash, referrerId, uniqueId]
        );
        // ?? Los usuarios nuevos empiezan con 0 fichas
        await pool.query('INSERT INTO wallets (user_id, balance_ntx) VALUES (?, 0)', [result.insertId]);
        res.status(201).json({ message: 'Usuario registrado correctamente' });
    } catch (error) {
        console.error(error);
        // 🔥 P2-8: distinguir duplicado real de error interno (antes cualquier
        // fallo del INSERT se reportaba como "ya existe")
        if (error && error.code === 'ER_DUP_ENTRY') {
            return res.status(409).json({ error: 'El usuario o correo ya existe' });
        }
        res.status(500).json({ error: 'Error interno al registrar el usuario' });
    }
});

router.post('/login', validateLogin, loginLimiter, async (req, res) => {
    const { identifier, password } = req.body;
    try {
        const [users] = await pool.query(
            'SELECT * FROM users WHERE username = ? OR email = ? OR phone = ?',
            [identifier, identifier, identifier]
        );
        if (users.length === 0) return res.status(401).json({ error: 'Credenciales invalidas' });

        const user = users[0];
        const validPassword = await bcrypt.compare(password, user.password_hash);
        // 🔥 P2-8: un único mensaje para usuario inexistente y contraseña mala
        // (antes "Contrasena incorrecta" confirmaba que el usuario existe)
        if (!validPassword) return res.status(401).json({ error: 'Credenciales invalidas' });

        // ?? NUEVA VALIDACIÓN: Cuenta bloqueada
        if (user.is_blocked === 1) {
            return res.status(403).json({ error: 'Tu cuenta ha sido bloqueada por un administrador. Contacta a soporte.' });
        }

        if (!user.email) {
            const tempToken = jwt.sign({ id: user.id, action: 'set_email' }, JWT_SECRET, { expiresIn: '15m' });
            return res.json({
                requires_email: true,
                temp_token: tempToken,
                message: 'Para mayor seguridad, debes configurar un correo electrónico antes de ingresar al casino. Así podrás recuperar tu cuenta si cambias de IP.'
            });
        }

        const clientIp = getClientIp(req);

        const [trustedIps] = await pool.query(
            'SELECT ip_address FROM user_trusted_ips WHERE user_id = ? ORDER BY last_used_at DESC LIMIT 2',
            [user.id]
        );

        let requiresVerification = false;
        if (trustedIps.length > 0) {
            const isKnownIp = trustedIps.some(row => row.ip_address === clientIp);
            if (!isKnownIp) requiresVerification = true;
        }

        if (requiresVerification) {
            const code = generateCode();
            const expiresAt = new Date();
            // ✅ CAMBIO: expiración aumentada de 15 a 30 minutos
            expiresAt.setMinutes(expiresAt.getMinutes() + 30);

            await pool.query('DELETE FROM user_verification_codes WHERE user_id = ?', [user.id]);
            await pool.query(
                'INSERT INTO user_verification_codes (user_id, code, ip_address, expires_at) VALUES (?, ?, ?, ?)',
                [user.id, code, clientIp, expiresAt]
            );
            clearCodeFailures('login', user.id);

            // 🔥 P1-3: ya NO se registra el código en los logs (quien lea los
            // logs del VPS obtenía el segundo factor completo)
            console.log(`[login] Código de verificación generado para user ${user.id} (IP ${clientIp})`);

            if (user.email) {
                const enviado = await enviarCorreoVerificacion(user.email, code);
                if (!enviado) return res.status(500).json({ error: 'No se pudo enviar el correo. Contacta al administrador.' });
            } else {
                return res.status(400).json({ error: 'No tienes un correo registrado para verificar tu identidad. Ve a tu perfil y agrega uno.' });
            }

            return res.json({
                requires_verification: true,
                email: user.email,
                message: 'Hemos enviado un código de verificación a tu correo debido a un inicio de sesión desde una ubicación desconocida.'
            });
        }

        try {
            const [existingIp] = await pool.query(
                'SELECT id FROM user_trusted_ips WHERE user_id = ? AND ip_address = ?',
                [user.id, clientIp]
            );
            if (existingIp.length === 0) {
                await pool.query('INSERT INTO user_trusted_ips (user_id, ip_address) VALUES (?, ?)', [user.id, clientIp]);
            } else {
                await pool.query('UPDATE user_trusted_ips SET last_used_at = CURRENT_TIMESTAMP WHERE user_id = ? AND ip_address = ?', [user.id, clientIp]);
            }
        } catch (ipError) {
            console.error('Error al registrar IP:', ipError);
        }

        const token = jwt.sign({ id: user.id, username: user.username, role: user.role }, JWT_SECRET, { expiresIn: '7d' });
                await registerSession(user.id, token);

        res.json({
            token,
            user: {
                id: user.id,
                username: user.username,
                email: user.email,
                phone: user.phone,
                role: user.role,
                discord_id: user.discord_id, // ?? AGREGADO
                unique_id: user.unique_id,   // ?? NUEVO: Enviamos el ID único al Frontend
                has_pin: user.pay_pin ? true : false,
                pin_enabled: user.pay_pin_enabled
            }
        });
    } catch (error) {
        console.error(error);
        res.status(500).json({ error: 'Error interno del servidor' });
    }
});

router.post('/auth/set-email', validateSetEmail, async (req, res) => {
    const { email, temp_token } = req.body;
    if (!email || !temp_token) return res.status(400).json({ error: 'Faltan datos' });

    try {
        const decoded = jwt.verify(temp_token, JWT_SECRET);
        if (decoded.action !== 'set_email') return res.status(401).json({ error: 'Token inválido' });

        const [existing] = await pool.query('SELECT id FROM users WHERE email = ? AND id != ?', [email, decoded.id]);
        if (existing.length > 0) return res.status(400).json({ error: 'Este correo ya está en uso por otro usuario.' });

        await pool.query('UPDATE users SET email = ? WHERE id = ?', [email, decoded.id]);

        const [users] = await pool.query('SELECT * FROM users WHERE id = ?', [decoded.id]);
        const user = users[0];

        const clientIp = getClientIp(req);
        try {
            const [existingIp] = await pool.query('SELECT id FROM user_trusted_ips WHERE user_id = ? AND ip_address = ?', [user.id, clientIp]);
            if (existingIp.length === 0) await pool.query('INSERT INTO user_trusted_ips (user_id, ip_address) VALUES (?, ?)', [user.id, clientIp]);
            else await pool.query('UPDATE user_trusted_ips SET last_used_at = CURRENT_TIMESTAMP WHERE user_id = ? AND ip_address = ?', [user.id, clientIp]);
        } catch (e) { console.error('Error IP', e); }

        const token = jwt.sign({ id: user.id, username: user.username, role: user.role }, JWT_SECRET, { expiresIn: '7d' });
        await registerSession(user.id, token);

        res.json({
            token,
            user: {
                id: user.id,
                username: user.username,
                email: user.email,
                phone: user.phone,
                role: user.role,
                discord_id: user.discord_id, // ?? AGREGADO
                unique_id: user.unique_id,   // ?? NUEVO: Enviamos el ID único al Frontend
                has_pin: user.pay_pin ? true : false,
                pin_enabled: user.pay_pin_enabled
            }
        });
    } catch (error) {
        res.status(401).json({ error: 'Sesión expirada o inválida. Vuelve a iniciar sesión.' });
    }
});

router.post('/verify-login-code', validateLoginCode, codeLimiter, async (req, res) => {
    const { identifier, code } = req.body;
    if (!identifier || !code) return res.status(400).json({ error: 'Faltan datos' });

    try {
        const [users] = await pool.query(
            'SELECT * FROM users WHERE username = ? OR email = ? OR phone = ?',
            [identifier, identifier, identifier]
        );
        if (users.length === 0) {
            return res.status(401).json({ error: 'Código incorrecto o expirado.' });
        }

        const user = users[0];

        // ?? NUEVA VALIDACIÓN: Cuenta bloqueada
        if (user.is_blocked === 1) {
            return res.status(403).json({ error: 'Tu cuenta ha sido bloqueada por un administrador. Contacta a soporte.' });
        }

        const clientIp = getClientIp(req);

        // ✅ CAMBIO: NOW() → UTC_TIMESTAMP() para alinear con Node (que usa UTC)
        const [codes] = await pool.query(
            'SELECT * FROM user_verification_codes WHERE user_id = ? AND code = ? AND expires_at > UTC_TIMESTAMP()',
            [user.id, code]
        );

        if (codes.length === 0) {
            // 🔥 P1-2: al 3er intento fallido se borra el código de la BD
            if (recordCodeFailure('login', user.id)) {
                await pool.query('DELETE FROM user_verification_codes WHERE user_id = ?', [user.id]);
                clearCodeFailures('login', user.id);
                return res.status(400).json({ error: 'Código bloqueado tras 3 intentos fallidos. Inicia sesión de nuevo para recibir otro.' });
            }
            return res.status(400).json({ error: 'Código incorrecto o expirado.' });
        }

        await pool.query('DELETE FROM user_verification_codes WHERE user_id = ?', [user.id]);
        clearCodeFailures('login', user.id);

        const [existingIp] = await pool.query(
            'SELECT id FROM user_trusted_ips WHERE user_id = ? AND ip_address = ?',
            [user.id, clientIp]
        );
        if (existingIp.length === 0) {
            await pool.query('INSERT INTO user_trusted_ips (user_id, ip_address) VALUES (?, ?)', [user.id, clientIp]);
        } else {
            await pool.query('UPDATE user_trusted_ips SET last_used_at = CURRENT_TIMESTAMP WHERE user_id = ? AND ip_address = ?', [user.id, clientIp]);
        }

        const token = jwt.sign({ id: user.id, username: user.username, role: user.role }, JWT_SECRET, { expiresIn: '7d' });
        await registerSession(user.id, token);

        // ✅ CAMBIO: log de éxito
        console.log('✅ VERIFY - Código verificado correctamente para user:', user.id);

        res.json({
            token,
            user: {
                id: user.id,
                username: user.username,
                email: user.email,
                phone: user.phone,
                role: user.role,
                discord_id: user.discord_id, // ?? AGREGADO
                unique_id: user.unique_id,   // ?? NUEVO: Enviamos el ID único al Frontend
                has_pin: user.pay_pin ? true : false,
                pin_enabled: user.pay_pin_enabled
            }
        });
    } catch (error) {
        console.error("Error al verificar código:", error);
        res.status(500).json({ error: 'Error al verificar el código' });
    }
});

router.get('/verify-session', verifyToken, (req, res) => {
    res.json({ valid: true });
});

router.post('/logout', verifyToken, async (req, res) => {
    try {
        await invalidateSession(req.user.id);
        res.json({ message: 'Sesion cerrada correctamente' });
    } catch (error) {
        console.error('Error al cerrar sesion:', error);
        res.status(500).json({ error: 'Error al cerrar sesion' });
    }
});

// ?? NUEVO (Paso 4.4): Solicitar código de recuperación
router.post('/auth/forgot-password', pwdResetLimiter, async (req, res) => {
    const { identifier } = req.body;
    if (!identifier) return res.status(400).json({ error: 'Debes ingresar tu usuario o correo' });

    try {
        const [users] = await pool.query(
            'SELECT id, email FROM users WHERE username = ? OR email = ?',
            [identifier, identifier]
        );

        // Por seguridad, respondemos OK aunque no exista el usuario
        // (así nadie puede "adivinar" qué correos o usuarios existen)
        if (users.length === 0 || !users[0].email) {
            return res.json({ message: 'Si el usuario existe y tiene correo registrado, recibirás un código en breve.' });
        }

        const user = users[0];
        const code = generateCode();
        const expiresAt = new Date();
        // ✅ CAMBIO: expiración aumentada de 15 a 30 minutos
        expiresAt.setMinutes(expiresAt.getMinutes() + 30);

        await pool.query('DELETE FROM password_reset_codes WHERE user_id = ?', [user.id]);
        await pool.query(
            'INSERT INTO password_reset_codes (user_id, code, expires_at) VALUES (?, ?, ?)',
            [user.id, code, expiresAt]
        );
        clearCodeFailures('reset', user.id);

        const enviado = await enviarCorreoRecuperacion(user.email, code);
        if (!enviado) {
            await pool.query('DELETE FROM password_reset_codes WHERE user_id = ? AND code = ?', [user.id, code]);
            return res.status(500).json({ error: 'No se pudo enviar el correo. Contacta al administrador.' });
        }

        const maskedEmail = user.email.replace(/(.{2}).+(@.+)/, '$1***$2');
        res.json({
            message: `Hemos enviado un código de recuperación a ${maskedEmail}.`,
            email: maskedEmail
        });
    } catch (error) {
        console.error("Error al procesar forgot-password:", error);
        res.status(500).json({ error: 'Error interno del servidor' });
    }
});

// ?? NUEVO (Paso 4.4): Restablecer contraseña con el código
router.post('/auth/reset-password', codeLimiter, async (req, res) => {
    const { identifier, code, newPassword } = req.body;
    if (!identifier || !code || !newPassword) {
        return res.status(400).json({ error: 'Faltan datos (usuario, código y nueva contraseña)' });
    }
    if (newPassword.length < 6) {
        return res.status(400).json({ error: 'La contraseña debe tener al menos 6 caracteres' });
    }

    try {
        const [users] = await pool.query(
            'SELECT id FROM users WHERE username = ? OR email = ?',
            [identifier, identifier]
        );
        if (users.length === 0) return res.status(400).json({ error: 'Código incorrecto o expirado' });

        const user = users[0];

        // ✅ CAMBIO: NOW() → UTC_TIMESTAMP() para alinear con Node (que usa UTC)
        const [codes] = await pool.query(
            'SELECT * FROM password_reset_codes WHERE user_id = ? AND code = ? AND used = 0 AND expires_at > UTC_TIMESTAMP()',
            [user.id, code]
        );
        if (codes.length === 0) {
            // 🔥 P1-2: al 3er intento fallido se borra el código de recuperación
            if (recordCodeFailure('reset', user.id)) {
                await pool.query('DELETE FROM password_reset_codes WHERE user_id = ?', [user.id]);
                clearCodeFailures('reset', user.id);
                return res.status(400).json({ error: 'Código bloqueado tras 3 intentos fallidos. Solicita uno nuevo.' });
            }
            return res.status(400).json({ error: 'Código incorrecto o expirado' });
        }

        const salt = await bcrypt.genSalt(10);
        const newHash = await bcrypt.hash(newPassword, salt);

        await pool.query('UPDATE users SET password_hash = ? WHERE id = ?', [newHash, user.id]);
        await pool.query('UPDATE password_reset_codes SET used = 1 WHERE user_id = ?', [user.id]);
        clearCodeFailures('reset', user.id);

        // Cerrar sesiones activas (obliga a loguearse de nuevo en cualquier dispositivo)
        await invalidateSession(user.id);

        res.json({ message: 'Contrase?a actualizada correctamente. Ya puedes iniciar sesión.' });
    } catch (error) {
        console.error("Error al reset-password:", error);
        res.status(500).json({ error: 'Error interno del servidor' });
    }
});

// ?? MODIFICADO: Acepta link_token para vincular cuenta existente
router.get('/auth/discord', async (req, res) => {
    try {
        const [configs] = await pool.query('SELECT discord_client_id, discord_redirect_uri FROM server_config WHERE id = 1');
        if (configs.length === 0 || !configs[0].discord_client_id) {
            return res.status(400).send('El administrador no ha configurado Discord todavia.');
        }

        const { discord_client_id, discord_redirect_uri } = configs[0];
        
        // ?? Si viene link_token, lo pasamos como state para saber que es vinculación
        const linkToken = req.query.link_token || '';
        const stateParam = linkToken ? `&state=${linkToken}` : '';
        
        const discordAuthUrl = `https://discord.com/api/oauth2/authorize?client_id=${discord_client_id}&redirect_uri=${encodeURIComponent(discord_redirect_uri)}&response_type=code&scope=identify${stateParam}`;
        res.redirect(discordAuthUrl);
    } catch (error) {
        console.error(error);
        res.status(500).send('Error al iniciar sesion con Discord');
    }
});

// ?? MODIFICADO: Detecta el state para saber si es vinculación o login normal
router.get('/auth/discord/callback', async (req, res) => {
    const { code, state } = req.query;
    if (!code) return res.status(400).send('No se recibio el codigo de Discord');

    try {
        const [configs] = await pool.query('SELECT * FROM server_config WHERE id = 1');
        if (configs.length === 0) return res.status(500).send('Configuracion de Discord perdida');

        const config = configs[0];

        const params = new URLSearchParams({
            client_id: config.discord_client_id,
            client_secret: config.discord_client_secret,
            grant_type: 'authorization_code',
            code: code,
            redirect_uri: config.discord_redirect_uri
        });

        const tokenResponse = await fetch('https://discord.com/api/oauth2/token', {
            method: 'POST',
            body: params,
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
        });

        const tokenData = await tokenResponse.json();
        if (tokenData.error) throw new Error('Error al obtener el token de Discord');

        const userResponse = await fetch('https://discord.com/api/users/@me', {
            headers: { Authorization: `Bearer ${tokenData.access_token}` }
        });
        const discordUser = await userResponse.json();

        // ?? SI HAY STATE, ES UNA VINCULACIÓN, NO UN LOGIN
        if (state && state.length > 10) {
            try {
                const decoded = jwt.verify(state, JWT_SECRET);
                await pool.query('UPDATE users SET discord_id = ? WHERE id = ?', [discordUser.id, decoded.id]);
                return res.redirect(`${FRONTEND_URL}/?discord_linked=true`);
            } catch (e) {
                return res.redirect(`${FRONTEND_URL}/?discord_error=true`);
            }
        }

        // LOGIN NORMAL CON DISCORD
        const [users] = await pool.query('SELECT * FROM users WHERE discord_id = ?', [discordUser.id]);

        let user;
        if (users.length > 0) {
            user = users[0];
            // ?? NUEVA VALIDACIÓN: Cuenta bloqueada
            if (user.is_blocked === 1) {
                return res.status(403).send('Tu cuenta ha sido bloqueada por un administrador. Contacta a soporte.');
            }
        } else {
            const dummyPassword = await bcrypt.hash(Math.random().toString(36).slice(-8), 10);
            const generatedUsername = discordUser.username + Math.floor(Math.random() * 1000);
            
            // ?? NUEVO: Generamos el unique_id para el nuevo usuario de Discord
            const uniqueId = await generateUniqueId();

            // ?? MODIFICADO: Agregamos unique_id a la consulta INSERT
            const [insertResult] = await pool.query(
                'INSERT INTO users (username, email, phone, password_hash, discord_id, unique_id) VALUES (?, ?, ?, ?, ?, ?)',
                [generatedUsername, null, null, dummyPassword, discordUser.id, uniqueId]
            );
            // ?? Los usuarios nuevos de Discord también empiezan con 0 fichas
            await pool.query('INSERT INTO wallets (user_id, balance_ntx) VALUES (?, 0)', [insertResult.insertId]);

            user = { id: insertResult.insertId, username: generatedUsername, role: 'user' };
        }

        const token = jwt.sign({ id: user.id, username: user.username, role: user.role }, JWT_SECRET, { expiresIn: '7d' });
        await registerSession(user.id, token);

        res.redirect(`${FRONTEND_URL}/?discord_token=${token}`);
    } catch (error) {
        console.error("ERROR EN DISCORD CALLBACK:", error);
        // 🔥 P2-8: mensaje genérico (antes filtraba error.message al navegador)
        res.status(500).send('Error interno al procesar el inicio de sesión con Discord');
    }
});

module.exports = router;
// backend/middlewares/rateLimiter.js
const rateLimit = require('express-rate-limit');

// Global: protege toda la API de scraping/DoS básico
const globalLimiter = rateLimit({
  windowMs: 15 * 60 * 1000, // 15 min
  max: 300,                 // 300 req/IP/15min
  standardHeaders: true,
  legacyHeaders: false,
  message: { error: 'Demasiadas peticiones, intenta más tarde.' },
});

// Estricto para login/register: frena fuerza bruta.
// 🔥 FIX (bloqueo "Demasiados intentos"): antes había UN solo cubo compartido
// entre login + registro + códigos + reset de contraseña: 10 fallos en 15 min
// bloqueaban TODO (y los 400 de validación también contaban como fallo).
// Ahora cada ruta tiene su propio cubo y los validadores corren ANTES del
// limiter, así los errores de forma no queman intentos.
const loginLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 15,                  // 15 fallos de credenciales por IP/15min
  standardHeaders: true,
  legacyHeaders: false,
  skipSuccessfulRequests: true, // solo cuentan los fallos
  message: { error: 'Demasiados intentos de inicio de sesión fallidos. Espera 15 minutos e inténtalo de nuevo.' },
});

const registerLimiter = rateLimit({
  windowMs: 60 * 60 * 1000,
  max: 10,
  standardHeaders: true,
  legacyHeaders: false,
  skipSuccessfulRequests: true,
  message: { error: 'Demasiados registros desde esta IP. Espera una hora.' },
});

const codeLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 8,                   // verificación de códigos (2FA/login por correo)
  standardHeaders: true,
  legacyHeaders: false,
  skipSuccessfulRequests: true,
  message: { error: 'Demasiados intentos con el código. Espera 15 minutos.' },
});

const pwdResetLimiter = rateLimit({
  windowMs: 60 * 60 * 1000,
  max: 6,
  standardHeaders: true,
  legacyHeaders: false,
  skipSuccessfulRequests: true,
  message: { error: 'Demasiadas solicitudes de recuperación. Espera una hora.' },
});

// Para endpoints sensibles de apuestas
const betLimiter = rateLimit({
  windowMs: 60 * 1000,
  max: 30,
  standardHeaders: true,
  legacyHeaders: false,
  message: { error: 'Demasiadas apuestas en poco tiempo.' },
});

module.exports = { globalLimiter, loginLimiter, registerLimiter, codeLimiter, pwdResetLimiter, betLimiter };
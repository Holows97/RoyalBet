# main.py
import logging
import os
import sys
import time
import atexit
import asyncio
from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    filters
)
from config import TOKEN, REBOOT_SIGNAL_FILE, BASE_DIR, WEBHOOK_URL, PORT

# ========== CONFIGURACIÓN DE LOGGING ==========
LOG_DIR = os.path.join(BASE_DIR, "log")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    handlers=[
        logging.FileHandler(os.path.join(LOG_DIR, "bot.log"), encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# ========== SISTEMA DE PID PARA EVITAR MÚLTIPLES INSTANCIAS ==========
PID_FILE = os.path.join(BASE_DIR, "royalbet.pid")

def obtener_pid():
    if os.path.exists(PID_FILE):
        with open(PID_FILE, 'r') as f:
            try:
                return int(f.read().strip())
            except:
                return None
    return None

def guardar_pid():
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))

def eliminar_pid():
    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)

def verificar_unica_instancia():
    pid = obtener_pid()
    if pid:
        try:
            if os.name == 'nt':
                import subprocess
                result = subprocess.run(['tasklist', '/FI', f'PID eq {pid}'],
                                        capture_output=True, text=True)
                if str(pid) in result.stdout:
                    logger.error(f"❌ Ya hay otra instancia del bot corriendo (PID: {pid})")
                    sys.exit(1)
            else:
                os.kill(pid, 0)
                logger.error(f"❌ Ya hay otra instancia del bot corriendo (PID: {pid})")
                sys.exit(1)
        except (ProcessLookupError, OSError):
            logger.info("🧹 PID anterior encontrado pero el proceso ya no existe. Limpiando...")
            eliminar_pid()

    guardar_pid()
    atexit.register(eliminar_pid)
    logger.info(f"✅ PID {os.getpid()} registrado correctamente")

async def error_handler(update: Update, context):
    error = context.error
    logger.error(f"❌ Error: {error}")

    if "Conflict" in str(error) or "409" in str(error):
        logger.warning("⚠️ Conflicto detectado: ya hay otra instancia del bot corriendo.")
        logger.warning("🔄 Intentando reconectar en 5 segundos...")
        return

    if "Timeout" in str(error) or "timed out" in str(error):
        logger.warning(f"⏱️ Timeout detectado: {error}")
        return

def main():
    verificar_unica_instancia()

    # Eliminar señal de reinicio si existe
    if os.path.exists(REBOOT_SIGNAL_FILE):
        os.remove(REBOOT_SIGNAL_FILE)

    app = Application.builder().token(TOKEN).build()

    # Importar módulos
    from modules import registro, menu, compras, admin_panel, retiros, tickets, noticias, banco

    # ============================================================
    # 1️⃣ CONVERSATION HANDLERS (siempre primero)
    # ============================================================
    logger.info("📝 Registrando ConversationHandlers...")

    app.add_handler(registro.get_conversation_handler())
    for handler in compras.get_conversation_handlers():
        app.add_handler(handler)
    for handler in retiros.get_conversation_handlers():
        app.add_handler(handler)
    app.add_handler(admin_panel.get_config_handler())
    app.add_handler(admin_panel.get_agregar_admin_handler())   # <-- NUEVO
    app.add_handler(banco.get_banco_handler())
    for handler in tickets.get_conversation_handlers():
        app.add_handler(handler)
    app.add_handler(noticias.get_conversation_handler())

    # ============================================================
    # 2️⃣ CAMBIO DE DATOS Y CONTRASEÑA
    # ============================================================
    app.add_handler(registro.get_cambio_datos_handler())
    app.add_handler(registro.get_password_handler())

    # ============================================================
    # 3️⃣ CALLBACK QUERY HANDLERS
    # ============================================================
    app.add_handler(CallbackQueryHandler(
        menu.callback_menu,
        pattern="^(menu_volver|menu_perfil|menu_admin|perfil_operaciones|perfil_pendientes|perfil_configuracion|jugar_|torneo_|recargar_|historial_pagina_)"
    ))
    app.add_handler(CallbackQueryHandler(
        admin_panel.callback_admin,
        pattern="^(admin_)(?!ticket_ver_|tickets|banco)"
    ))
    app.add_handler(CallbackQueryHandler(
        compras.callback_compras,
        pattern="^(compras_tomar_|compras_confirmar_|compras_cancelar_)"
    ))
    app.add_handler(CallbackQueryHandler(
        retiros.callback_retiros,
        pattern="^(retiros_confirmar_|retiros_cancelar_|retiros_comprobante_|retiros_enviar_comprobante_)"
    ))
    app.add_handler(CallbackQueryHandler(
        tickets.callback_tickets,
        pattern="^(ticket_mis_tickets|ticket_chat_|ticket_aceptar_|ticket_rechazar_|ticket_cerrar_|admin_tickets|menu_tickets|admin_ticket_ver_)"
    ))
    app.add_handler(CallbackQueryHandler(
        noticias.callback_noticias,
        pattern="^(noticia_menu|noticia_eliminar|noticia_eliminar_confirmar|noticia_historial)"
    ))

    # ============================================================
    # 4️⃣ ERROR HANDLER
    # ============================================================
    app.add_error_handler(error_handler)

    logger.info("🚀 RoyalBet Bot iniciado correctamente")

    # ============================================================
    # 5️⃣ INICIO DEL BOT (webhook o polling)
    # ============================================================
    if WEBHOOK_URL:
        logger.info(f"🌐 Iniciando con webhook en {WEBHOOK_URL}")
        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=TOKEN,
            webhook_url=WEBHOOK_URL
        )
    else:
        logger.info("📡 Iniciando con polling (sin webhook)")
        app.run_polling(
            poll_interval=1.0,
            timeout=60,
            drop_pending_updates=True
        )

if __name__ == "__main__":
    main()
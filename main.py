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

    # Registro de usuarios
    app.add_handler(registro.get_conversation_handler())
    logger.info("✅ Registro registrado")

    # Compra de fichas (principal + foto)
    for handler in compras.get_conversation_handlers():
        app.add_handler(handler)
        logger.info(f"   ✅ Compra handler: {handler.name}")

    # Retiro de fichas (principal + comprobante)
    for handler in retiros.get_conversation_handlers():
        app.add_handler(handler)
        logger.info(f"   ✅ Retiro handler: {handler.name}")

    # Configuración de datos del administrador
    app.add_handler(admin_panel.get_config_handler())
    logger.info("✅ Admin config registrado")

    # Banco (operaciones de banco)
    app.add_handler(banco.get_banco_handler())
    logger.info("✅ Banco registrado")

    # Tickets (creación y chat)
    for handler in tickets.get_conversation_handlers():
        app.add_handler(handler)
        logger.info(f"   ✅ Tickets handler: {handler.name}")

    # Noticias (creación)
    app.add_handler(noticias.get_conversation_handler())
    logger.info("✅ Noticias registrado")

    # ============================================================
    # 2️⃣ CAMBIO DE DATOS Y CONTRASEÑA (ConversationHandlers)
    # ============================================================
    app.add_handler(registro.get_cambio_datos_handler())
    logger.info("✅ Cambio de datos registrado")
    
    app.add_handler(registro.get_password_handler())
    logger.info("✅ Contraseña de retiro registrada")

    # ============================================================
    # 3️⃣ CALLBACK QUERY HANDLERS
    # ============================================================
    app.add_handler(CallbackQueryHandler(
        menu.callback_menu,
        pattern="^(menu_volver|menu_perfil|menu_admin|perfil_operaciones|perfil_pendientes|perfil_configuracion|jugar_|torneo_|recargar_|historial_pagina_)"
    ))
    logger.info("✅ Menú principal registrado (excluye compra/retiro, password y cambio de datos)")

    app.add_handler(CallbackQueryHandler(
        admin_panel.callback_admin,
        pattern="^(admin_)(?!ticket_ver_|tickets|banco)"  # ← cambia tickets_ por tickets
    ))
    logger.info("✅ Admin panel registrado (excluye admin_ticket_ver_ y admin_tickets_)")

    app.add_handler(CallbackQueryHandler(
        compras.callback_compras,
        pattern="^(compras_tomar_|compras_confirmar_|compras_cancelar_)"
    ))
    logger.info("✅ Compras callbacks registrados")

    app.add_handler(CallbackQueryHandler(
        retiros.callback_retiros,
        pattern="^(retiros_confirmar_|retiros_cancelar_|retiros_comprobante_|retiros_enviar_comprobante_)"
    ))
    logger.info("✅ Retiros callbacks registrados (confirmar/cancelar/comprobante)")

    app.add_handler(CallbackQueryHandler(
        tickets.callback_tickets,
        pattern="^(ticket_mis_tickets|ticket_chat_|ticket_aceptar_|ticket_rechazar_|ticket_cerrar_|admin_tickets|menu_tickets|admin_ticket_ver_)"
    ))
    logger.info("✅ Tickets callbacks registrados (incluye admin_ticket_ver_ y admin_tickets_)")

    app.add_handler(CallbackQueryHandler(
        noticias.callback_noticias,
        pattern="^(noticia_menu|noticia_eliminar|noticia_eliminar_confirmar|noticia_historial)"
    ))
    logger.info("✅ Noticias callbacks registrados (excluye creación y selección de color)")

    # ============================================================
    # 4️⃣ ERROR HANDLER
    # ============================================================
    app.add_error_handler(error_handler)

    logger.info("🚀 RoyalBet Bot iniciado correctamente")
    print("🚀 RoyalBet Bot iniciado...")

    # ============================================================
    # 5️⃣ INICIO DEL BOT (webhook o polling)
    # ============================================================
    if WEBHOOK_URL:
        logger.info(f"🌐 Iniciando con webhook en {WEBHOOK_URL}")
        # Eliminar cualquier webhook previo
        try:
            app.bot.delete_webhook()
        except Exception as e:
            logger.warning(f"No se pudo eliminar webhook previo: {e}")
        # Configurar el webhook
        try:
            app.bot.set_webhook(url=f"{WEBHOOK_URL}/{TOKEN}")
            logger.info(f"✅ Webhook configurado en {WEBHOOK_URL}/{TOKEN}")
        except Exception as e:
            logger.error(f"❌ Error configurando webhook: {e}")
            sys.exit(1)
        # Iniciar servidor webhook
        
        if WEBHOOK_URL:
            logger.info(f"🌐 Iniciando con webhook en {WEBHOOK_URL}")
               webhook_full_url = f"{WEBHOOK_URL}/{TOKEN}"
    
            app.run_webhook(
                listen="0.0.0.0",
                port=PORT,
                url_path=TOKEN,
                webhook_url=webhook_full_url
            )
     
        
    else:
        logger.info("📡 Iniciando con polling (sin webhook)")
        intentos = 0
        while intentos < 5:
            try:
                app.run_polling(
                    poll_interval=1.0,
                    timeout=60,
                    drop_pending_updates=True
                )
                break
            except Exception as e:
                intentos += 1
                logger.error(f"❌ Error al iniciar el bot (intento {intentos}/5): {e}")
                if "Conflict" in str(e) or "409" in str(e):
                    logger.warning("⚠️ Conflicto detectado. Esperando 5 segundos...")
                    time.sleep(5)
                    try:
                        import requests
                        requests.post(f"https://api.telegram.org/bot{TOKEN}/deleteWebhook")
                    except:
                        pass
                else:
                    break
        else:
            logger.error("❌ No se pudo iniciar el bot después de 5 intentos.")
            sys.exit(1)

if __name__ == "__main__":
    main()
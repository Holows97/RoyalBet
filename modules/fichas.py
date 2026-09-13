# modules/fichas.py
import logging
import random
from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes

from database import (
    cargar_fichas,
    guardar_fichas,
    obtener_fichas_usuario as db_obtener_fichas_usuario,
    es_admin
)

logger = logging.getLogger(__name__)

# ========== SCRAPING (MOCK) ==========
def scrapear_clubgg():
    """Simula la obtención de datos de ClubGG."""
    logger.info("🔄 Scraping simulado de ClubGG...")
    base = [
        {"id": "123", "nombre": "Alice", "fichas": 1500},
        {"id": "456", "nombre": "Bob", "fichas": 2200},
        {"id": "789", "nombre": "Charlie", "fichas": 800},
    ]
    for item in base:
        item["fichas"] += random.randint(-30, 30)
        if item["fichas"] < 0:
            item["fichas"] = 0
    return base

def actualizar_desde_clubgg():
    """Ejecuta el scraping y actualiza el archivo de fichas."""
    logger.info("🔄 Iniciando actualización de fichas...")
    try:
        datos = scrapear_clubgg()
        if not datos:
            logger.warning("⚠️ No se obtuvieron datos de ClubGG.")
            return False

        fichas_actuales = cargar_fichas()
        for jugador in datos:
            user_id = str(jugador["id"])
            fichas_actuales[user_id] = {
                "nombre": jugador["nombre"],
                "fichas": jugador["fichas"],
                "ultima_actualizacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        guardar_fichas(fichas_actuales)
        logger.info(f"✅ Fichas actualizadas: {len(datos)} jugadores.")
        return True
    except Exception as e:
        logger.error(f"❌ Error en actualización de fichas: {e}")
        return False

# ========== WRAPPER PARA MANTENER COMPATIBILIDAD ==========
def obtener_fichas_usuario(user_id):
    """Alias local que delega a database.py."""
    return db_obtener_fichas_usuario(user_id)

# ========== COMANDOS ==========
async def cmd_mis_fichas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    data = obtener_fichas_usuario(user_id)
    if data:
        mensaje = (
            f"🎰 *Tus fichas actuales*\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"👤 {data['nombre']}\n"
            f"💰 {data['fichas']:,} fichas\n"
            f"📅 Actualizado: {data['ultima_actualizacion']}"
        )
    else:
        mensaje = (
            "❌ No se encontraron tus fichas en el sistema.\n"
            "Espera la próxima actualización automática (cada hora)."
        )
    await update.message.reply_text(mensaje, parse_mode="Markdown")

async def cmd_ranking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = cargar_fichas()
    if not data:
        await update.message.reply_text("📭 No hay datos de fichas disponibles aún.")
        return
    ranking = sorted(data.items(), key=lambda x: x[1]["fichas"], reverse=True)
    mensaje = "🏆 *RANKING DE FICHAS*\n━━━━━━━━━━━━━━━━━━━\n"
    for i, (user_id, info) in enumerate(ranking[:10], 1):
        mensaje += f"{i}. {info['nombre']} — {info['fichas']:,} fichas\n"
    await update.message.reply_text(mensaje, parse_mode="Markdown")

async def cmd_actualizar_fichas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para forzar actualización (solo admin)."""
    if not es_admin(str(update.effective_user.id)):
        await update.message.reply_text("⛔ No tienes permiso.")
        return
    await update.message.reply_text("🔄 Forzando actualización de fichas...")
    success = actualizar_desde_clubgg()
    if success:
        await update.message.reply_text("✅ Datos de fichas actualizados correctamente.")
    else:
        await update.message.reply_text("❌ Error al actualizar. Revisa los logs.")

def init_fichas():
    """Crea el archivo si no existe (usando database, respeta GitHub)."""
    try:
        data = cargar_fichas()
        if not data:
            guardar_fichas({})
            logger.info("📁 Archivo fichas.json inicializado (vía database).")
    except Exception as e:
        logger.error(f"❌ Error al inicializar fichas: {e}")

__all__ = [
    'cmd_mis_fichas',
    'cmd_ranking',
    'cmd_actualizar_fichas',
    'actualizar_desde_clubgg',
    'obtener_fichas_usuario',
    'init_fichas',
]
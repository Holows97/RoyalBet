# modules/noticias.py
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, filters, CallbackQueryHandler
)
from telegram.error import TelegramError

from database import (
    obtener_perfil, guardar_perfil,
    es_admin, obtener_admins,
    cargar_noticias, guardar_noticias
)
from config import TOPICO_NOTICIAS
from modules.notificaciones import enviar_notificacion

# Configurar logger
logger = logging.getLogger(__name__)

# Estados para ConversationHandler
ESCRIBIENDO_TITULO, ESCRIBIENDO_MENSAJE, SELECCIONANDO_COLOR, CONFIRMAR_NOTICIA = range(4)

# ========== FUNCIONES DE PERSISTENCIA (centralizadas en database.py) ==========

def obtener_noticia_activa():
    """Obtiene la noticia activa desde database (local o GitHub)."""
    return cargar_noticias()

def guardar_noticia_activa(data):
    """Guarda la noticia activa usando database (local o GitHub)."""
    return guardar_noticias(data)

def publicar_noticia(titulo, mensaje, color, admin_id):
    """Publica una nueva noticia (guarda la anterior en historial)"""
    data = obtener_noticia_activa()

    if data.get("activa"):
        if "historial" not in data:
            data["historial"] = []
        data["historial"].insert(0, {
            "titulo": data.get("titulo", ""),
            "mensaje": data.get("mensaje", ""),
            "color": data.get("color", "🔴"),
            "fecha": data.get("fecha_publicacion", ""),
            "publicado_por": data.get("publicado_por", 0),
            "username": data.get("username_admin", "Admin")
        })
        if len(data["historial"]) > 20:
            data["historial"] = data["historial"][:20]

    data["activa"] = True
    data["titulo"] = titulo
    data["mensaje"] = mensaje
    data["color"] = color
    data["fecha_publicacion"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    data["publicado_por"] = admin_id
    data["username_admin"] = obtener_username(admin_id)
    data["mensaje_grupo_id"] = None
    data["chat_grupo_id"] = None

    return guardar_noticia_activa(data)

def desactivar_noticia():
    """Desactiva la noticia actual y devuelve los IDs del mensaje fijado"""
    data = obtener_noticia_activa()
    if not data.get("activa"):
        return False, None, None

    mensaje_id = data.get("mensaje_grupo_id")
    chat_id = data.get("chat_grupo_id")

    data["activa"] = False
    data["mensaje_grupo_id"] = None
    data["chat_grupo_id"] = None

    if guardar_noticia_activa(data):
        return True, mensaje_id, chat_id
    return False, None, None

def obtener_historial(limite=20):
    """Obtiene el historial de noticias"""
    data = obtener_noticia_activa()
    return data.get("historial", [])[:limite]

def obtener_username(user_id):
    """Obtiene el username de un usuario desde su perfil"""
    perfil = obtener_perfil(str(user_id))
    if perfil:
        return perfil.get("telegram_username", f"user_{user_id}")
    return f"user_{user_id}"

def _limpiar_datos_temporales(context):
    """Limpia las claves temporales de la creación de noticia."""
    for key in ['noticia_titulo', 'noticia_mensaje', 'noticia_color']:
        context.user_data.pop(key, None)

# ========== FALLBACKS REALES ==========
async def cancelar_noticia_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Fallback: cancela la creación de noticia.
    Limpia user_data y edita/envía un mensaje adecuado.
    Maneja tanto callback (botón CANCELAR) como comando /cancelar.
    """
    logger.info("❌ cancelar_noticia_conv() llamado")
    _limpiar_datos_temporales(context)

    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass
        try:
            await query.edit_message_text(
                "❌ Creación de noticia cancelada.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📢 GESTIONAR NOTICIAS", callback_data="noticia_menu")]
                ])
            )
        except TelegramError as e:
            logger.warning(f"No se pudo editar el mensaje al cancelar noticia: {e}")
    else:
        # Vino por /cancelar
        try:
            await update.message.reply_text(
                "❌ Creación de noticia cancelada.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📢 GESTIONAR NOTICIAS", callback_data="noticia_menu")]
                ])
            )
        except Exception as e:
            logger.error(f"Error enviando mensaje de cancelación: {e}")

    return ConversationHandler.END

async def volver_noticia_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: vuelve al menú de gestión de noticias."""
    logger.info("🔙 volver_noticia_menu() llamado")
    _limpiar_datos_temporales(context)
    try:
        await menu_noticias_admin(update, context)
    except Exception as e:
        logger.error(f"Error volviendo al menú de noticias: {e}")
    return ConversationHandler.END

# ========== FUNCIONES DE FORMATO ==========

def formatear_noticia_para_menu():
    """Formatea la noticia para mostrarla en el menú principal (formato Markdown)"""
    data = obtener_noticia_activa()
    if not data.get("activa"):
        return ""

    color = data.get("color", "🔴")
    titulo = data.get("titulo", "AVISO")
    mensaje = data.get("mensaje", "")
    admin = data.get("username_admin", "Admin")

    if color == "🔴":
        tipo = "AVISO"
    elif color == "🟡":
        tipo = "NOVEDAD"
    elif color == "🟢":
        tipo = "EVENTO"
    elif color == "🔵":
        tipo = "ACTUALIZACIÓN"
    else:
        tipo = "NOTICIA"

    noticia_formateada = (
        f"{color} *─── {tipo} ───* {color}\n"
        f"📌 *{titulo}*\n"
        f"{mensaje}\n"
        f"👑 Admin: @{admin}\n"
        f"{color} *───────────────────* {color}"
    )
    return noticia_formateada

# ========== ENVÍO AL GRUPO ==========

async def fijar_mensaje_grupo(bot, chat_id, message_id):
    """Fija un mensaje en el grupo"""
    try:
        await bot.pin_chat_message(
            chat_id=chat_id,
            message_id=message_id,
            disable_notification=True
        )
        logger.info(f"📌 Mensaje fijado en el grupo (msg_id={message_id})")
        return True
    except TelegramError as e:
        logger.error(f"❌ Error al fijar mensaje: {e}")
        return False

# ========== HANDLERS DEL PANEL ADMIN ==========

async def menu_noticias_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📢 Menú principal de gestión de noticias (solo admins)"""
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass
        user_id = str(query.from_user.id)
        edit_func = query.edit_message_text
    else:
        user_id = str(update.effective_user.id)
        edit_func = update.message.reply_text

    if not es_admin(user_id):
        await edit_func("⛔ Acceso denegado. Solo administradores.")
        return

    data = obtener_noticia_activa()

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"📢 <b>GESTIÓN DE NOTICIAS</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
    )

    if data.get("activa"):
        texto += (
            f"✅ <b>NOTICIA ACTIVA:</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🎨 Color: {data['color']}\n"
            f"📌 Título: {data['titulo']}\n"
            f"📅 Publicado: {data['fecha_publicacion']}\n"
            f"👑 Admin: @{data['username_admin']}\n\n"
        )
    else:
        texto += f"⏸️ No hay noticia activa\n\n"

    texto += f"🌀 ───────────────────── 🌀"

    keyboard = [
        [InlineKeyboardButton("📝 CREAR NOTICIA", callback_data="noticia_crear")],
    ]
    if data.get("activa"):
        keyboard.append([InlineKeyboardButton("❌ ELIMINAR NOTICIA", callback_data="noticia_eliminar")])
    keyboard.append([InlineKeyboardButton("📋 VER HISTORIAL", callback_data="noticia_historial")])
    keyboard.append([InlineKeyboardButton("◀️ VOLVER", callback_data="menu_admin")])

    try:
        await edit_func(
            texto,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="HTML"
        )
    except TelegramError as e:
        if "Message is not modified" not in str(e):
            logger.error(f"Error mostrando menú de noticias: {e}")

# ========== CREAR NOTICIA ==========

async def crear_noticia_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📝 Inicia el proceso de creación de noticia (solo admins)"""
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado. Solo administradores.", show_alert=True)
        return ConversationHandler.END

    data = obtener_noticia_activa()
    advertencia = ""
    if data.get("activa"):
        advertencia = (
            f"\n⚠️ <b>Hay una noticia activa actualmente.</b>\n"
            f"   Al publicar esta nueva noticia, la anterior se guardará en el historial.\n\n"
        )

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"📝 <b>CREAR NUEVA NOTICIA (1/3)</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"{advertencia}"
        f"✏️ <b>Escribe el TÍTULO de la noticia:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"📏 Máximo: 50 caracteres\n\n"
        f"🌀 ───────────────────── 🌀"
    )

    keyboard = [[InlineKeyboardButton("❌ CANCELAR", callback_data="noticia_cancelar")]]
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")
    return ESCRIBIENDO_TITULO

async def recibir_titulo_noticia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📝 Recibe el título de la noticia"""
    titulo = update.message.text.strip()
    if len(titulo) < 3 or len(titulo) > 50:
        await update.message.reply_text("❌ El título debe tener entre 3 y 50 caracteres.")
        return ESCRIBIENDO_TITULO

    context.user_data['noticia_titulo'] = titulo
    logger.info(f"📝 Título recibido: {titulo}")

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"📝 <b>CREAR NUEVA NOTICIA (2/3)</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"📌 <b>Título:</b> {titulo}\n\n"
        f"✏️ <b>Escribe el MENSAJE de la noticia:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"💡 Usa 'Enter' para saltos de línea\n"
        f"📏 Máximo: 400 caracteres\n\n"
        f"🌀 ───────────────────── 🌀"
    )

    await update.message.reply_text(text=texto, parse_mode="HTML")
    return ESCRIBIENDO_MENSAJE

async def recibir_mensaje_noticia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📝 Recibe el mensaje de la noticia"""
    mensaje = update.message.text.strip()
    if len(mensaje) < 3 or len(mensaje) > 400:
        await update.message.reply_text("❌ El mensaje debe tener entre 3 y 400 caracteres.")
        return ESCRIBIENDO_MENSAJE

    context.user_data['noticia_mensaje'] = mensaje
    logger.info(f"📝 Mensaje recibido: {mensaje[:50]}...")

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"📝 <b>CREAR NUEVA NOTICIA (3/3)</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"📌 <b>Título:</b> {context.user_data['noticia_titulo']}\n"
        f"📝 <b>Mensaje:</b>\n<code>{mensaje}</code>\n\n"
        f"🎨 <b>SELECCIONA EL COLOR:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"🔴 <b>ROJO</b>     - Mantenimiento, alertas\n"
        f"🟡 <b>AMARILLO</b> - Novedades, anuncios\n"
        f"🟢 <b>VERDE</b>    - Eventos, bonificaciones\n"
        f"🔵 <b>AZUL</b>     - Actualizaciones técnicas\n\n"
        f"🌀 ───────────────────── 🌀"
    )

    keyboard = [
        [InlineKeyboardButton("🔴 ROJO", callback_data="noticia_color_🔴"), InlineKeyboardButton("🟡 AMARILLO", callback_data="noticia_color_🟡")],
        [InlineKeyboardButton("🟢 VERDE", callback_data="noticia_color_🟢"), InlineKeyboardButton("🔵 AZUL", callback_data="noticia_color_🔵")],
        [InlineKeyboardButton("❌ CANCELAR", callback_data="noticia_cancelar")]
    ]

    await update.message.reply_text(
        text=texto,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML"
    )
    return SELECCIONANDO_COLOR

async def seleccionar_color_noticia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """🎨 Recibe el color y muestra confirmación (solo admins)"""
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return ConversationHandler.END

    color = query.data.replace("noticia_color_", "")
    context.user_data['noticia_color'] = color
    logger.info(f"🎨 Color seleccionado: {color}")

    titulo = context.user_data['noticia_titulo']
    mensaje = context.user_data['noticia_mensaje']
    admin_username = obtener_username(query.from_user.id)

    preview = (
        f"{color} ────────── {'AVISO' if color=='🔴' else 'NOVEDAD' if color=='🟡' else 'EVENTO' if color=='🟢' else 'ACTUALIZACIÓN'} ────────── {color}\n"
        f"📌 <b>{titulo}</b>\n"
        f"{mensaje}\n"
        f"👑 Admin: @{admin_username}\n"
        f"{color} ───────────────────────────────── {color}\n"
    )

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"✅ <b>CONFIRMAR NOTICIA</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"📌 <b>Título:</b> {titulo}\n"
        f"🎨 <b>Color:</b> {color}\n\n"
        f"👁️ <b>VISTA PREVIA PARA USUARIOS:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"{preview}\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"¿Publicar esta noticia?"
    )

    keyboard = [
        [InlineKeyboardButton("✅ PUBLICAR", callback_data="noticia_publicar")],
        [InlineKeyboardButton("❌ CANCELAR", callback_data="noticia_cancelar")]
    ]

    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")
    return CONFIRMAR_NOTICIA

async def publicar_noticia_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📢 Publica la noticia definitivamente y envía al grupo (solo admins)"""
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return ConversationHandler.END

    titulo = context.user_data.get('noticia_titulo')
    mensaje = context.user_data.get('noticia_mensaje')
    color = context.user_data.get('noticia_color')

    if not titulo or not mensaje or not color:
        _limpiar_datos_temporales(context)
        await query.edit_message_text(
            "❌ Faltan datos para publicar. Vuelve a crear la noticia.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📢 GESTIONAR NOTICIAS", callback_data="noticia_menu")]])
        )
        return ConversationHandler.END

    logger.info(f"📢 Publicando noticia: {titulo} por {user_id}")

    exito = publicar_noticia(titulo, mensaje, color, user_id)

    if exito:
        admin_username = obtener_username(user_id)

        mensaje_grupo = (
            f"{color} <b>NUEVA NOTICIA OFICIAL</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 <b>{titulo}</b>\n"
            f"{mensaje}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👑 Admin: @{admin_username}\n"
            f"📅 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )

        msg = await enviar_notificacion(
            bot=context.bot,
            mensaje=mensaje_grupo,
            topic_id=TOPICO_NOTICIAS,
            parse_mode="HTML"
        )

        if msg:
            data = obtener_noticia_activa()
            data["mensaje_grupo_id"] = msg.message_id
            data["chat_grupo_id"] = msg.chat_id
            guardar_noticia_activa(data)
            await fijar_mensaje_grupo(context.bot, msg.chat_id, msg.message_id)

        texto = (
            f"🌀 ───────────────────── 🌀\n"
            f"✅ <b>¡NOTICIA PUBLICADA!</b>\n"
            f"🌀 ───────────────────── 🌀\n\n"
            f"📌 <b>Título:</b> {titulo}\n"
            f"🎨 <b>Color:</b> {color}\n"
            f"👑 <b>Publicado por:</b> @{admin_username}\n"
            f"📅 <b>Fecha:</b> {datetime.now().strftime('%d/%m/%Y %H:%M')}\n"
        )
        if msg:
            texto += f"\n📌 Notificación enviada y fijada en el grupo."
        else:
            texto += "\n⚠️ No se pudo enviar la notificación al grupo (revisa TOPICO_NOTICIAS en config.py)."
        texto += f"\n\n🌀 ───────────────────── 🌀"
    else:
        texto = "❌ Error al publicar la noticia"
        logger.error("Error en publicar_noticia()")

    keyboard = [
        [InlineKeyboardButton("📢 GESTIONAR NOTICIAS", callback_data="noticia_menu")],
        [InlineKeyboardButton("◀️ VOLVER AL PANEL", callback_data="menu_admin")]
    ]
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

    _limpiar_datos_temporales(context)
    return ConversationHandler.END

# ========== ELIMINAR NOTICIA ==========

async def eliminar_noticia_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """❌ Muestra confirmación para eliminar la noticia (solo admins)"""
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return

    data = obtener_noticia_activa()
    if not data.get("activa"):
        await query.edit_message_text(
            "❌ No hay noticia activa para eliminar.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="noticia_menu")]])
        )
        return

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"❌ <b>ELIMINAR NOTICIA</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"📌 <b>Título:</b> {data['titulo']}\n"
        f"📅 <b>Publicado:</b> {data['fecha_publicacion']}\n"
        f"👑 <b>Por:</b> @{data['username_admin']}\n\n"
        f"⚠️ ¿Estás seguro de eliminar esta noticia?\n"
        f"Se guardará en el historial.\n\n"
        f"🌀 ───────────────────── 🌀"
    )

    keyboard = [
        [InlineKeyboardButton("✅ SÍ, ELIMINAR", callback_data="noticia_eliminar_confirmar")],
        [InlineKeyboardButton("❌ NO, CANCELAR", callback_data="noticia_menu")]
    ]
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

async def confirmar_eliminar_noticia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """✅ Confirma y elimina la noticia (solo admins)"""
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return

    exito, mensaje_id, chat_id = desactivar_noticia()

    if not exito:
        await query.edit_message_text("❌ Error al desactivar la noticia.")
        return

    if mensaje_id and chat_id:
        try:
            await context.bot.unpin_chat_message(
                chat_id=chat_id,
                message_id=mensaje_id
            )
            logger.info(f"📌 Mensaje de noticia desanclado (msg_id={mensaje_id})")
        except TelegramError as e:
            logger.error(f"❌ Error al desanclar mensaje: {e}")

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"✅ <b>NOTICIA ELIMINADA</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
        f"La noticia ya no es visible para los usuarios.\n"
    )
    if mensaje_id:
        texto += f"📌 Notificación desanclada del grupo.\n"
    texto += f"\n🌀 ───────────────────── 🌀"

    keyboard = [[InlineKeyboardButton("📢 GESTIONAR NOTICIAS", callback_data="noticia_menu")]]
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

# ========== VER HISTORIAL ==========

async def ver_historial_noticias(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📋 Muestra el historial de noticias (solo admins)"""
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return

    historial = obtener_historial(15)

    texto = (
        f"🌀 ───────────────────── 🌀\n"
        f"📋 <b>HISTORIAL DE NOTICIAS</b>\n"
        f"🌀 ───────────────────── 🌀\n\n"
    )

    if not historial:
        texto += "📭 No hay noticias en el historial.\n\n"
    else:
        for i, h in enumerate(historial, 1):
            texto += f"{i}. {h['color']} <b>{h['titulo']}</b>\n   📅 {h['fecha']} | 👑 @{h['username']}\n   📝 {h['mensaje'][:50]}...\n\n"
            if i >= 10:
                break

    texto += f"🌀 ───────────────────── 🌀"

    keyboard = [[InlineKeyboardButton("◀️ VOLVER", callback_data="noticia_menu")]]
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

# ========== CANCELAR (compatibilidad: se mantiene por si algo lo llama directamente) ==========

async def cancelar_noticia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """❌ Cancela la creación de noticia (versión de compatibilidad)."""
    return await cancelar_noticia_conv(update, context)

# ========== CALLBACK CENTRAL ==========

async def callback_noticias(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manejador central de callbacks de noticias"""
    query = update.callback_query
    data = query.data

    logger.info(f"📢 callback_noticias: {data}")

    if data == "noticia_menu":
        await menu_noticias_admin(update, context)
    elif data == "noticia_crear":
        return await crear_noticia_inicio(update, context)
    elif data == "noticia_eliminar":
        await eliminar_noticia_handler(update, context)
    elif data == "noticia_eliminar_confirmar":
        await confirmar_eliminar_noticia(update, context)
    elif data == "noticia_historial":
        await ver_historial_noticias(update, context)
    elif data == "noticia_publicar":
        return await publicar_noticia_handler(update, context)
    elif data == "noticia_cancelar":
        return await cancelar_noticia_conv(update, context)
    elif data.startswith("noticia_color_"):
        return await seleccionar_color_noticia(update, context)

    return ConversationHandler.END

# ========== CONVERSATION HANDLER ==========

def get_conversation_handler():
    """Devuelve el ConversationHandler para crear noticias"""
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(crear_noticia_inicio, pattern="^noticia_crear$")
        ],
        states={
            ESCRIBIENDO_TITULO: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_titulo_noticia)],
            ESCRIBIENDO_MENSAJE: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_mensaje_noticia)],
            SELECCIONANDO_COLOR: [CallbackQueryHandler(seleccionar_color_noticia, pattern="^noticia_color_")],
            CONFIRMAR_NOTICIA: [CallbackQueryHandler(publicar_noticia_handler, pattern="^noticia_publicar$")],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_noticia_conv),
            CallbackQueryHandler(cancelar_noticia_conv, pattern="^noticia_cancelar$")
        ],
        name="noticias_crear",
        persistent=False,
        per_message=False
    )

# ========== EXPORTAR ==========

__all__ = [
    'callback_noticias',
    'get_conversation_handler',
    'formatear_noticia_para_menu',
    'menu_noticias_admin'
]
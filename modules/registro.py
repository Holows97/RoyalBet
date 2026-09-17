# modules/registro.py
import re
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler, CommandHandler, MessageHandler, filters, CallbackQueryHandler
from database import (
    obtener_perfil, guardar_perfil, agregar_admin, obtener_admins,
    crear_solicitud_cambio, cargar_cambios,
    guardar_contrasena_retiro, obtener_contrasena_retiro
)
from modules import menu

logger = logging.getLogger(__name__)

# Estados para registro inicial
NOMBRE, CLUB_ID, TARJETA, TELEFONO = range(4)

# Estados para cambio de un solo campo
CAMBIO_VALOR = 70
CAMBIO_CONFIRMAR = 71

# Estados para contraseña de retiro
PASSWORD_ESTABLECER = 60
PASSWORD_CONFIRMAR = 61
PASSWORD_CAMBIAR_ACTUAL = 62
PASSWORD_CAMBIAR_NUEVA = 63
PASSWORD_CAMBIAR_CONFIRMAR = 64


# ========== REGISTRO INICIAL ==========
async def cmd_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    perfil = obtener_perfil(user_id)
    if perfil:
        await menu.mostrar_menu_principal(update, context)
        return ConversationHandler.END
    else:
        await update.message.reply_text(
            "🃏 *Bienvenido a RoyalBet* 🃏\n\n"
            "Aún no tienes un perfil de socio. Vamos a registrarte.\n"
            "Responde las siguientes preguntas:\n\n"
            "📛 *Paso 1:* ¿Cuál es tu **Nombre completo o alias** dentro del club?",
            parse_mode="Markdown"
        )
        return NOMBRE


async def recibir_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nombre = update.message.text.strip()
    if len(nombre) < 2:
        await update.message.reply_text("❌ Mínimo 2 caracteres. Inténtalo:")
        return NOMBRE
    context.user_data['registro_nombre'] = nombre
    await update.message.reply_text(
        f"✅ *{nombre}*.\n\n🔢 *Paso 2:* Dime tu **ID o número de socio** (ej: 001, 42, A100).",
        parse_mode="Markdown"
    )
    return CLUB_ID


async def recibir_club_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    club_id = update.message.text.strip()
    if not re.match(r"^[a-zA-Z0-9\-_]+$", club_id):
        await update.message.reply_text("❌ Solo letras, números, guiones. Inténtalo:")
        return CLUB_ID
    context.user_data['registro_club_id'] = club_id
    await update.message.reply_text(
        f"🔑 ID *{club_id}*.\n\n💳 *Paso 3:* Número de **Tarjeta Magnética** (solo números):",
        parse_mode="Markdown"
    )
    return TARJETA


async def recibir_tarjeta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tarjeta = update.message.text.strip().replace(" ", "")
    if not tarjeta.isdigit() or len(tarjeta) < 4:
        await update.message.reply_text("❌ Solo números y mínimo 4 dígitos. Inténtalo:")
        return TARJETA
    context.user_data['registro_tarjeta'] = tarjeta
    await update.message.reply_text(
        f"💳 Tarjeta *...{tarjeta[-4:]}* guardada.\n\n📱 *Paso 4:* Ingresa tu **teléfono** (ej: +34 600000000):",
        parse_mode="Markdown"
    )
    return TELEFONO


async def recibir_telefono(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telefono = update.message.text.strip()
    telefono_limpio = re.sub(r'[\s\(\)\-\.\+]', '', telefono)
    if len(telefono_limpio) < 7:
        await update.message.reply_text("❌ Teléfono muy corto. Inténtalo:")
        return TELEFONO

    user_id = str(update.effective_user.id)
    perfil = {
        "telegram_id": user_id,
        "telegram_username": update.effective_user.username or "sin_username",
        "telegram_nombre": update.effective_user.full_name or "Usuario",
        "club_nombre": context.user_data['registro_nombre'],
        "club_id": context.user_data['registro_club_id'],
        "tarjeta_magnetica": context.user_data['registro_tarjeta'],
        "telefono": telefono,
        "manos_jugadas": 0,
        "manos_ganadas": 0,
        "fecha_registro": str(update.message.date)
    }

    guardar_perfil(user_id, perfil)

    if not obtener_admins():
        agregar_admin(user_id)
        await update.message.reply_text(
            f"👑 *¡FELICIDADES!*\n\n"
            f"Eres el *primer usuario* en registrarse, por lo que has sido nombrado\n"
            f"*ADMINISTRADOR PRINCIPAL* del bot.\n\n"
            f"Tienes acceso al Panel de Administración desde el menú principal."
        )

    await update.message.reply_text(
        f"🎉 *¡REGISTRO EXITOSO!* 🎉\n\n"
        f"📛 *Nombre:* {perfil['club_nombre']}\n"
        f"🔢 *ID:* {perfil['club_id']}\n"
        f"💳 *Tarjeta:* ...{perfil['tarjeta_magnetica'][-4:]}\n"
        f"📱 *Teléfono:* {perfil['telefono']}\n\n"
        "Ya eres parte de RoyalBet. ¡Buena suerte en las mesas! 🃏",
        parse_mode="Markdown"
    )

    context.user_data.clear()
    await menu.mostrar_menu_principal(update, context)
    return ConversationHandler.END


# ========== CANCELAR (unificado) ==========
async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancela cualquier operación y vuelve al perfil o menú."""
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        await query.edit_message_text(
            "❌ Operación cancelada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")]])
        )
    else:
        await update.message.reply_text(
            "❌ Operación cancelada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")]])
        )
    context.user_data.clear()
    return ConversationHandler.END


# ========== CAMBIO DE UN CAMPO ESPECÍFICO ==========
async def cmd_cambiar_campo_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE, campo: str):
    """Inicia el cambio de un campo específico."""
    query = update.callback_query
    await query.answer()
    user_id = str(update.effective_user.id)
    perfil = obtener_perfil(user_id)

    if not perfil:
        await query.edit_message_text("❌ No estás registrado. Usa /start.")
        return ConversationHandler.END

    # Verificar solicitudes pendientes
    cambios_pendientes = [s for s in cargar_cambios().get("solicitudes", [])
                         if s.get("usuario_id") == user_id and s.get("estado") == "pendiente"]
    if cambios_pendientes:
        await query.edit_message_text(
            "❌ Ya tienes una solicitud de cambio pendiente.\n"
            "Espera a que sea aprobada o rechazada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_perfil")]])
        )
        return ConversationHandler.END

    # Mapear campo a nombre amigable y valor actual
    mapa_campos = {
        "nombre": ("nombre", perfil.get("club_nombre", "Sin nombre")),
        "club_id": ("ID de socio", perfil.get("club_id", "Sin ID")),
        "tarjeta": ("tarjeta magnética", perfil.get("tarjeta_magnetica", "No registrada")),
        "telefono": ("teléfono", perfil.get("telefono", "No registrado"))
    }

    if campo not in mapa_campos:
        await query.edit_message_text("❌ Campo no válido.")
        return ConversationHandler.END

    nombre_campo, valor_actual = mapa_campos[campo]
    context.user_data['campo_a_cambiar'] = campo
    context.user_data['cambio_datos_actuales'] = perfil.copy()

    mensaje = (
        f"📝 *Cambiar {nombre_campo}*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Valor actual: `{valor_actual}`\n\n"
        f"Escribe el *nuevo valor*:"
    )
    keyboard = [[InlineKeyboardButton("❌ Cancelar", callback_data="menu_perfil")]]
    await query.edit_message_text(mensaje, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))
    return CAMBIO_VALOR


async def recibir_cambio_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe el nuevo valor y crea la solicitud de cambio."""
    nuevo_valor = update.message.text.strip()
    campo = context.user_data.get('campo_a_cambiar')
    perfil = context.user_data.get('cambio_datos_actuales')

    if not campo or not perfil:
        await update.message.reply_text("❌ Sesión expirada. Vuelve a intentarlo.")
        return ConversationHandler.END

    # Validar según el campo
    if campo == "nombre":
        if len(nuevo_valor) < 2:
            await update.message.reply_text("❌ Mínimo 2 caracteres. Inténtalo:")
            return CAMBIO_VALOR
        nuevo_dato = {"club_nombre": nuevo_valor}
    elif campo == "club_id":
        if not re.match(r"^[a-zA-Z0-9\-_]+$", nuevo_valor):
            await update.message.reply_text("❌ Solo letras, números, guiones. Inténtalo:")
            return CAMBIO_VALOR
        nuevo_dato = {"club_id": nuevo_valor}
    elif campo == "tarjeta":
        tarjeta = nuevo_valor.replace(" ", "")
        if not tarjeta.isdigit() or len(tarjeta) < 4:
            await update.message.reply_text("❌ Solo números y mínimo 4 dígitos. Inténtalo:")
            return CAMBIO_VALOR
        nuevo_dato = {"tarjeta_magnetica": tarjeta}
    elif campo == "telefono":
        telefono_limpio = re.sub(r'[\s\(\)\-\.\+]', '', nuevo_valor)
        if len(telefono_limpio) < 7:
            await update.message.reply_text("❌ Teléfono muy corto. Inténtalo:")
            return CAMBIO_VALOR
        nuevo_dato = {"telefono": nuevo_valor}
    else:
        await update.message.reply_text("❌ Campo no válido.")
        return ConversationHandler.END

    user_id = str(update.effective_user.id)

    # Crear solicitud de cambio (solo el campo modificado, el resto se mantiene)
    datos_actuales = {
        "club_nombre": perfil.get("club_nombre"),
        "club_id": perfil.get("club_id"),
        "tarjeta_magnetica": perfil.get("tarjeta_magnetica"),
        "telefono": perfil.get("telefono")
    }
    datos_nuevos = datos_actuales.copy()
    datos_nuevos.update(nuevo_dato)

    solicitud = crear_solicitud_cambio(
        usuario_id=user_id,
        usuario_nombre=perfil.get('club_nombre', 'Socio'),
        usuario_username=perfil.get('telegram_username', 'sin_username'),
        datos_actuales=datos_actuales,
        datos_nuevos=datos_nuevos
    )

    # Notificar a administradores
    admins = obtener_admins()
    for admin_id in admins:
        if str(admin_id) == user_id:
            continue
        try:
            await context.bot.send_message(
                chat_id=int(admin_id),
                text=(
                    f"🔄 *NUEVA SOLICITUD DE CAMBIO DE DATOS*\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"🆔 ID: <code>{solicitud['id']}</code>\n"
                    f"👤 Usuario: @{perfil.get('telegram_username')}\n"
                    f"📛 Nombre actual: {datos_actuales['club_nombre']}\n"
                    f"📛 Nuevo nombre: {datos_nuevos['club_nombre']}\n"
                    f"🔢 ID actual: {datos_actuales['club_id']}\n"
                    f"🔢 Nuevo ID: {datos_nuevos['club_id']}\n"
                    f"💳 Tarjeta actual: {datos_actuales['tarjeta_magnetica']}\n"
                    f"💳 Nueva tarjeta: {datos_nuevos['tarjeta_magnetica']}\n"
                    f"📱 Teléfono actual: {datos_actuales['telefono']}\n"
                    f"📱 Nuevo teléfono: {datos_nuevos['telefono']}\n\n"
                    f"💡 Revisa los datos y aprueba o rechaza la solicitud."
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("✅ APROBAR", callback_data=f"admin_cambio_aprobar_{solicitud['id']}"),
                        InlineKeyboardButton("❌ RECHAZAR", callback_data=f"admin_cambio_rechazar_{solicitud['id']}")
                    ]
                ])
            )
        except Exception as e:
            logger.error(f"Error notificando a admin {admin_id}: {e}")

    # Confirmar al usuario
    await update.message.reply_text(
        f"✅ *SOLICITUD DE CAMBIO ENVIADA*\n\n"
        f"🆔 ID: <code>{solicitud['id']}</code>\n\n"
        f"📌 Se ha notificado a los administradores.\n"
        f"Recibirás una notificación cuando tu solicitud sea procesada.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")]])
    )

    context.user_data.clear()
    return ConversationHandler.END


# ========== CONTRASEÑA DE RETIRO ==========
async def cmd_password_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(update.effective_user.id)
    perfil = obtener_perfil(user_id)

    if not perfil:
        await query.edit_message_text("❌ No estás registrado.")
        return ConversationHandler.END

    password_actual = perfil.get("password_retiro")

    if password_actual:
        mensaje = (
            f"🔐 *CAMBIAR CONTRASEÑA DE RETIRO*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"Para cambiar tu contraseña, primero ingresa la *contraseña actual*:"
        )
        await query.edit_message_text(mensaje, parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="menu_perfil")]]))
        return PASSWORD_CAMBIAR_ACTUAL
    else:
        mensaje = (
            f"🔐 *ESTABLECER CONTRASEÑA DE RETIRO*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"Ingresa tu *nueva contraseña* (mínimo 4 caracteres):"
        )
        await query.edit_message_text(mensaje, parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="menu_perfil")]]))
        return PASSWORD_ESTABLECER


async def recibir_password_establecer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text.strip()
    if len(password) < 4:
        await update.message.reply_text("❌ La contraseña debe tener al menos 4 caracteres. Inténtalo:")
        return PASSWORD_ESTABLECER
    context.user_data['password_nueva'] = password
    await update.message.reply_text("🔐 Repite la contraseña para confirmar:")
    return PASSWORD_CONFIRMAR


async def recibir_password_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    confirmacion = update.message.text.strip()
    password = context.user_data.get('password_nueva')
    if confirmacion != password:
        await update.message.reply_text("❌ Las contraseñas no coinciden. Inténtalo de nuevo:")
        return PASSWORD_CONFIRMAR
    user_id = str(update.effective_user.id)
    guardar_contrasena_retiro(user_id, password)
    await update.message.reply_text(
        "✅ *Contraseña de retiro establecida correctamente.*\n\n"
        "A partir de ahora, se te pedirá al confirmar un retiro.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")]])
    )
    context.user_data.pop('password_nueva', None)
    return ConversationHandler.END


async def recibir_password_cambiar_actual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    actual = update.message.text.strip()
    user_id = str(update.effective_user.id)
    perfil = obtener_perfil(user_id)
    if perfil.get("password_retiro") != actual:
        await update.message.reply_text("❌ Contraseña actual incorrecta. Inténtalo de nuevo o /cancelar:")
        return PASSWORD_CAMBIAR_ACTUAL
    await update.message.reply_text("🔐 Ingresa tu *nueva contraseña* (mínimo 4 caracteres):", parse_mode="Markdown")
    return PASSWORD_CAMBIAR_NUEVA


async def recibir_password_cambiar_nueva(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text.strip()
    if len(password) < 4:
        await update.message.reply_text("❌ La contraseña debe tener al menos 4 caracteres. Inténtalo:")
        return PASSWORD_CAMBIAR_NUEVA
    context.user_data['password_nueva'] = password
    await update.message.reply_text("🔐 Repite la nueva contraseña para confirmar:")
    return PASSWORD_CAMBIAR_CONFIRMAR


async def recibir_password_cambiar_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    confirmacion = update.message.text.strip()
    password = context.user_data.get('password_nueva')
    if confirmacion != password:
        await update.message.reply_text("❌ Las contraseñas no coinciden. Inténtalo de nuevo:")
        return PASSWORD_CAMBIAR_CONFIRMAR
    user_id = str(update.effective_user.id)
    guardar_contrasena_retiro(user_id, password)
    await update.message.reply_text(
        "✅ *Contraseña de retiro actualizada correctamente.*",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")]])
    )
    context.user_data.pop('password_nueva', None)
    return ConversationHandler.END


# ========== HANDLERS ==========
def get_conversation_handler():
    return ConversationHandler(
        entry_points=[
            CommandHandler("start", cmd_inicio),
            CommandHandler("registro", cmd_inicio),
        ],
        states={
            NOMBRE: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_nombre)],
            CLUB_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_club_id)],
            TARJETA: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_tarjeta)],
            TELEFONO: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_telefono)],
        },
        fallbacks=[CommandHandler("cancelar", cancelar)],
        name="registro_conversacion",
        persistent=False
    )


def get_cambio_datos_handler():
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(lambda update, context: cmd_cambiar_campo_inicio(update, context, "nombre"), pattern="^perfil_cambiar_nombre$"),
            CallbackQueryHandler(lambda update, context: cmd_cambiar_campo_inicio(update, context, "club_id"), pattern="^perfil_cambiar_club_id$"),
            CallbackQueryHandler(lambda update, context: cmd_cambiar_campo_inicio(update, context, "tarjeta"), pattern="^perfil_cambiar_tarjeta$"),
            CallbackQueryHandler(lambda update, context: cmd_cambiar_campo_inicio(update, context, "telefono"), pattern="^perfil_cambiar_telefono$"),
        ],
        states={
            CAMBIO_VALOR: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_cambio_valor)],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar),
            CallbackQueryHandler(cancelar, pattern="^menu_perfil$")
        ],
        name="cambio_datos",
        persistent=False,
        allow_reentry=True,
        per_message=False
    )


def get_password_handler():
    return ConversationHandler(
        entry_points=[CallbackQueryHandler(cmd_password_inicio, pattern="^perfil_password$")],
        states={
            PASSWORD_ESTABLECER: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_password_establecer)],
            PASSWORD_CONFIRMAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_password_confirmar)],
            PASSWORD_CAMBIAR_ACTUAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_password_cambiar_actual)],
            PASSWORD_CAMBIAR_NUEVA: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_password_cambiar_nueva)],
            PASSWORD_CAMBIAR_CONFIRMAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_password_cambiar_confirmar)],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar),
            CallbackQueryHandler(cancelar, pattern="^menu_perfil$")
        ],
        name="password_retiro",
        persistent=False,
        allow_reentry=True,
        per_message=False
    )
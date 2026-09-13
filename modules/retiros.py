# modules/retiros.py
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, filters, CallbackQueryHandler
)

from database import (
    obtener_perfil, guardar_perfil,
    es_admin, obtener_admins,
    obtener_solicitud_retiro_por_id, actualizar_solicitud_retiro,
    obtener_solicitudes_retiro_pendientes, obtener_solicitudes_retiro_usuario,
    crear_solicitud_retiro, obtener_retiros, guardar_retiros,
    extraer_dinero, registrar_movimiento_banco,
    obtener_contrasena_retiro,
    agregar_registro_historial_retiro
)
from config import TOPICO_CONFIRMACION_RETIRO
from modules import menu
from modules.notificaciones import enviar_notificacion

logger = logging.getLogger(__name__)

# Estados de la conversación
MONTO_RETIRO = 300
ESPERANDO_CONTRASENA_RETIRO = 305
ESPERANDO_BOTON_FOTO = 304
ESPERANDO_FOTO_RETIRO = 302
ESPERANDO_COMPROBANTE = 303

def obtener_username(user_id, perfil=None):
    if not perfil:
        perfil = obtener_perfil(user_id)
    return perfil.get("telegram_username", f"Usuario_{user_id}") if perfil else f"Usuario_{user_id}"

def obtener_nombre_club(user_id, perfil=None):
    if not perfil:
        perfil = obtener_perfil(user_id)
    return perfil.get("club_nombre", "Socio") if perfil else "Socio"

# ========== FALLBACKS (vuelven al menú principal) ==========
async def cancelar_retiro_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: cancela el retiro y muestra el menú principal."""
    logger.info("❌ Retiro cancelado por fallback (/cancelar)")
    context.user_data.pop('retiro_monto', None)
    context.user_data.pop('retiro_perfil', None)
    context.user_data.pop('retiro_usuario_id', None)
    context.user_data.pop('enviando_comprobante', None)
    try:
        await menu.mostrar_menu_principal(update, context)
    except Exception as e:
        logger.error(f"Error mostrando menú desde fallback cancelar: {e}")
    return ConversationHandler.END

async def volver_menu_retiro_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: vuelve al menú principal desde callback menu_volver."""
    logger.info("🔙 Volviendo al menú desde retiro (callback menu_volver)")
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass
    context.user_data.pop('retiro_monto', None)
    context.user_data.pop('retiro_perfil', None)
    context.user_data.pop('retiro_usuario_id', None)
    context.user_data.pop('enviando_comprobante', None)
    try:
        await menu.mostrar_menu_principal(update, context)
    except Exception as e:
        logger.error(f"Error mostrando menú desde fallback volver: {e}")
    return ConversationHandler.END

# ========== INICIO ==========
async def iniciar_retiro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("🚀 iniciar_retiro() llamado")
    try:
        query = update.callback_query
        await query.answer()
        user_id = str(query.from_user.id)
        perfil = obtener_perfil(user_id)
        if not perfil:
            await query.edit_message_text("❌ No estás registrado. Usa /start.")
            return ConversationHandler.END

        tarjeta = perfil.get("tarjeta_magnetica", "No registrada")
        telefono = perfil.get("telefono", "No registrado")
        if tarjeta == "No registrada" or telefono == "No registrado":
            mensaje = (
                "⚠️ *DATOS INCOMPLETOS*\n\n"
                "Para retirar fichas necesitas tener registrados:\n"
                "💳 Número de tarjeta magnética\n"
                "📱 Teléfono de contacto\n\n"
                "Usa el botón *Configuración* en tu perfil para registrarlos."
            )
            keyboard = [[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_volver")]]
            await query.edit_message_text(
                mensaje, parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return ConversationHandler.END

        context.user_data['retiro_usuario_id'] = user_id
        context.user_data['retiro_perfil'] = perfil

        mensaje = (
            f"🌀 ───────────────────── 🌀\n"
            f"📤 *RETIRO DE FICHAS*\n"
            f"🌀 ───────────────────── 🌀\n\n"
            f"👤 Usuario: {obtener_nombre_club(user_id, perfil)} (@{obtener_username(user_id, perfil)})\n"
            f"💳 Tarjeta: `{tarjeta}`\n"
            f"📱 Teléfono: {telefono}\n\n"
            f"📝 Escribe el *NÚMERO DE FICHAS* que deseas retirar:\n"
            f"└─ <i>Ejemplo: 500</i>\n\n"
            f"🌀 ───────────────────── 🌀"
        )
        keyboard = [[InlineKeyboardButton("◀️ Cancelar", callback_data="menu_volver")]]
        await query.edit_message_text(
            mensaje, parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return MONTO_RETIRO

    except Exception as e:
        logger.error(f"❌ Error en iniciar_retiro: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")
        return ConversationHandler.END

# ========== RECIBIR MONTO ==========
async def recibir_monto_retiro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("💰 recibir_monto_retiro() llamado")
    try:
        texto = update.message.text.strip()
        try:
            monto = int(texto)
        except ValueError:
            await update.message.reply_text("❌ Por favor, ingresa un número válido.")
            return MONTO_RETIRO

        if monto <= 249:
            await update.message.reply_text("❌ El monto minimo es de 250")
            return MONTO_RETIRO
        if monto >= 5001:
            await update.message.reply_text("❌ El monto máximo por retiro es 5,000 fichas.")
            return MONTO_RETIRO

        user_id = str(update.effective_user.id)
        perfil = context.user_data.get('retiro_perfil') or obtener_perfil(user_id)
        if not perfil:
            await update.message.reply_text("❌ No estás registrado. Usa /start.")
            return ConversationHandler.END

        context.user_data['retiro_monto'] = monto

        # ========== VERIFICAR CONTRASEÑA ==========
        password_actual = obtener_contrasena_retiro(user_id)
        if password_actual:
            await update.message.reply_text(
                "🔐 *Ingresa tu contraseña de retiro* para continuar:\n"
                "_(Puedes cancelar escribiendo /cancelar)_",
                parse_mode="Markdown"
            )
            return ESPERANDO_CONTRASENA_RETIRO
        else:
            await update.message.reply_text(
                "⚠️ *No tienes contraseña de retiro configurada.*\n\n"
                "Para retirar fichas, primero debes establecer una contraseña de retiro.\n"
                "Usa el botón de abajo para configurarla ahora.",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔐 Establecer contraseña", callback_data="perfil_password")],
                    [InlineKeyboardButton("❌ Cancelar retiro", callback_data="menu_volver")]
                ])
            )
            context.user_data.pop('retiro_monto', None)
            context.user_data.pop('retiro_usuario_id', None)
            context.user_data.pop('retiro_perfil', None)
            return ConversationHandler.END

    except Exception as e:
        logger.error(f"❌ Error en recibir_monto_retiro: {e}")
        await update.message.reply_text(f"❌ Error interno: {str(e)[:200]}")
        return ConversationHandler.END

# ========== VERIFICAR CONTRASEÑA ==========
async def recibir_contrasena_retiro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe y valida la contraseña de retiro"""
    user_id = str(update.effective_user.id)
    password_ingresada = update.message.text.strip()
    password_almacenada = obtener_contrasena_retiro(user_id)

    if not password_almacenada:
        await update.message.reply_text("❌ No tienes contraseña configurada. Continúa sin ella.")
        return await mostrar_boton_enviar_foto(update, context)

    if password_ingresada != password_almacenada:
        await update.message.reply_text(
            "❌ *Contraseña incorrecta.*\n"
            "Inténtalo de nuevo o escribe /cancelar para cancelar.",
            parse_mode="Markdown"
        )
        return ESPERANDO_CONTRASENA_RETIRO

    await update.message.reply_text("✅ Contraseña verificada. Continúa con el retiro.")
    return await mostrar_boton_enviar_foto(update, context)

# ========== MOSTRAR BOTÓN "ENVIAR FOTO" ==========
async def mostrar_boton_enviar_foto(update, context):
    """Muestra el botón para enviar la foto (usado después de validar contraseña)"""
    monto = context.user_data.get('retiro_monto')
    if not monto:
        await update.message.reply_text("❌ No se encontró el monto. Vuelve a iniciar el retiro.")
        return ConversationHandler.END

    mensaje = (
        f"📸 *Prepara tu captura de saldo*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 Monto solicitado: *{monto:,}* fichas\n\n"
        f"📎 Presiona el botón de abajo para enviar la captura de tu saldo actual.\n"
        f"Debe mostrarse tu nombre de usuario y el saldo.\n\n"
        f"⚠️ La foto será enviada a los administradores para verificar tu saldo.\n"
        f"⏳ Una vez confirmado, se procesará tu retiro."
    )
    keyboard = [
        [InlineKeyboardButton("📸 ENVIAR FOTO", callback_data="retiros_enviar_foto_inicio")],
        [InlineKeyboardButton("❌ Cancelar", callback_data="menu_volver")]
    ]
    await update.message.reply_text(
        mensaje, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return ESPERANDO_BOTON_FOTO

# ========== BOTÓN "ENVIAR FOTO" ==========
async def enviar_foto_retiro_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📸 enviar_foto_retiro_inicio() llamado")
    query = update.callback_query
    await query.answer()

    monto = context.user_data.get('retiro_monto')
    perfil = context.user_data.get('retiro_perfil')
    if not monto or not perfil:
        await query.edit_message_text(
            "❌ No se encontró el monto o tu perfil. Vuelve a iniciar el retiro.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_volver")]])
        )
        return ConversationHandler.END

    mensaje = (
        f"📸 *ENVÍA TU CAPTURA DE SALDO*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 Monto solicitado: *{monto:,}* fichas\n\n"
        f"📎 Por favor, envía la captura de pantalla de tu saldo actual.\n"
        f"Debe mostrarse tu nombre de usuario y el saldo.\n\n"
        f"⚠️ La foto será enviada a los administradores para verificar tu saldo.\n"
        f"⏳ Una vez confirmado, se procesará tu retiro.\n\n"
        f"📎 *Envía la foto ahora*"
    )
    keyboard = [[InlineKeyboardButton("❌ Cancelar", callback_data="menu_volver")]]
    await query.edit_message_text(
        mensaje, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return ESPERANDO_FOTO_RETIRO

# ========== RECIBIR FOTO Y CREAR SOLICITUD ==========
async def recibir_foto_retiro_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📸 recibir_foto_retiro_handler() llamado")
    user_id = str(update.effective_user.id)
    monto = context.user_data.get('retiro_monto')
    perfil = context.user_data.get('retiro_perfil') or obtener_perfil(user_id)

    if not monto or not perfil:
        await update.message.reply_text("❌ No se encontró el monto o tu perfil. Vuelve a iniciar el retiro.")
        return ConversationHandler.END

    if not update.message.photo:
        await update.message.reply_text("❌ Debes enviar una foto (captura de pantalla).")
        return ESPERANDO_FOTO_RETIRO

    photo = update.message.photo[-1]
    file = await photo.get_file()
    file_id = file.file_id

    tarjeta = perfil.get("tarjeta_magnetica", "No registrada")
    telefono = perfil.get("telefono", "No registrado")
    nombre_club = perfil.get("club_nombre", "Socio")

    solicitud = crear_solicitud_retiro(
        usuario_id=user_id,
        usuario_nombre=nombre_club,
        monto_fichas=monto,
        tarjeta_usuario=tarjeta,
        telefono_usuario=telefono
    )
    solicitud_id = solicitud["id"]
    actualizar_solicitud_retiro(solicitud_id, {"foto_id": file_id})

    admins = obtener_admins()
    for admin_id in admins:
        if str(admin_id) == user_id:
            continue
        try:
            await context.bot.send_photo(
                chat_id=int(admin_id),
                photo=file_id,
                caption=(
                    f"📸 *NUEVA SOLICITUD DE RETIRO DE FICHAS*\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"🆔 ID: <code>{solicitud_id}</code>\n"
                    f"👤 Usuario: @{obtener_username(user_id, perfil)}\n"
                    f"📛 Nombre en club: {nombre_club}\n"
                    f"💰 Fichas a retirar: *{monto:,}*\n"
                    f"💳 Tarjeta: `{tarjeta}`\n"
                    f"📱 Teléfono: {telefono}\n"
                    f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
                    f"🔹 Verifica que el usuario tenga saldo suficiente.\n"
                    f"🔹 Si es correcto, CONFIRMA el retiro.\n"
                    f"🔹 Si es incorrecto, CANCELA el retiro."
                ),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("✅ CONFIRMAR RETIRO", callback_data=f"retiros_confirmar_{solicitud_id}"),
                        InlineKeyboardButton("❌ CANCELAR RETIRO", callback_data=f"retiros_cancelar_{solicitud_id}")
                    ]
                ])
            )
            logger.info(f"📸 Foto enviada al admin {admin_id}")
        except Exception as e:
            logger.error(f"❌ Error enviando foto a admin {admin_id}: {e}")

    await update.message.reply_text(
        f"✅ *SOLICITUD DE RETIRO ENVIADA*\n\n"
        f"🆔 ID: <code>{solicitud_id}</code>\n"
        f"💰 Fichas a retirar: *{monto:,}*\n\n"
        f"⏳ Estado: *PENDIENTE*\n\n"
        f"📨 Se ha notificado a los administradores.\n"
        f"En cuanto un administrador confirme tu retiro, recibirás una notificación.\n\n"
        f"<i>Si tienes dudas, contacta a un administrador.</i>",
        parse_mode="Markdown"
    )

    context.user_data.pop('retiro_monto', None)
    context.user_data.pop('retiro_perfil', None)
    context.user_data.pop('retiro_usuario_id', None)

    logger.info(f"✅ Retiro creado con ID {solicitud_id}")
    return ConversationHandler.END

# ========== ADMIN: CONFIRMAR / CANCELAR ==========
async def confirmar_retiro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("✅ confirmar_retiro() llamado")
    try:
        query = update.callback_query
        await query.answer()

        admin_id = str(query.from_user.id)
        if not es_admin(admin_id):
            await query.answer("❌ Solo administradores pueden confirmar.", show_alert=True)
            return

        solicitud_id = query.data.replace("retiros_confirmar_", "")
        solicitud = obtener_solicitud_retiro_por_id(solicitud_id)
        if not solicitud:
            await query.edit_message_text("❌ Solicitud no encontrada.")
            return

        if solicitud.get("estado") != "pendiente":
            await query.edit_message_text(
                f"❌ Esta solicitud ya fue procesada. Estado actual: {solicitud.get('estado')}"
            )
            return

        usuario_id = solicitud.get("usuario_id")
        monto_fichas = solicitud.get("monto_fichas")

        admin_perfil = obtener_perfil(admin_id)
        admin_nombre = admin_perfil.get("club_nombre", "Admin") if admin_perfil else "Admin"

        # ============================================================
        # 💰 PRIMERO: VERIFICAR Y EJECUTAR EL DESCUENTO DEL BANCO
        # Si falla, NO se completa la solicitud. Se aborta.
        # ============================================================
        exito, mensaje_banco, desc_saldo, desc_fondo = extraer_dinero(admin_id, monto_fichas)
        if not exito:
            logger.error(f"❌ Banco sin saldo suficiente para retiro {solicitud_id}: {mensaje_banco}")
            await query.message.reply_text(
                f"❌ *NO SE PUDO CONFIRMAR EL RETIRO*\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>\n"
                f"💰 Monto: <b>{monto_fichas:,}</b> fichas\n\n"
                f"⚠️ *Saldo insuficiente en el banco.*\n"
                f"El admin no tiene fondos suficientes para procesar este retiro.\n\n"
                f"📌 La solicitud queda en estado *pendiente*.\n"
                f"💡 Recarga fondos con '🏦 Banco → ➕ Agregar fondo' y vuelve a intentarlo.",
                parse_mode="Markdown"
            )
            return

        # ============================================================
        # AHORA SÍ: ACTUALIZAR SOLICITUD Y REGISTRAR HISTORIAL
        # ============================================================
        actualizar_solicitud_retiro(solicitud_id, {
            "estado": "completada",
            "admin_asignado": admin_id,
            "fecha_confirmacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

        usuario_perfil = obtener_perfil(usuario_id)
        usuario_nombre = usuario_perfil.get("club_nombre", "Socio") if usuario_perfil else "Socio"
        usuario_username = usuario_perfil.get("telegram_username", "sin_username") if usuario_perfil else "sin_username"

        agregar_registro_historial_retiro(
            usuario_id=usuario_id,
            usuario_nombre=usuario_nombre,
            usuario_username=usuario_username,
            admin_id=admin_id,
            admin_nombre=admin_nombre,
            monto_fichas=monto_fichas
        )
        logger.info(f"📜 Registro añadido al historial de retiros")

        registrar_movimiento_banco(
            tipo="retiro",
            origen_id=admin_id,
            origen_nombre=admin_nombre,
            destino_id=usuario_id,
            destino_nombre=usuario_nombre,
            monto=monto_fichas,
            detalle=f"Retiro confirmado por {admin_nombre}",
            descuento_saldo=desc_saldo,
            descuento_fondo=desc_fondo
        )
        logger.info(f"💰 Banco actualizado: retiro de {monto_fichas} (saldo: {desc_saldo}, fondo: {desc_fondo})")

        # ============================================================
        # 📢 NOTIFICACIÓN AL GRUPO (TÓPICO RETIROS)
        # ============================================================
        mensaje_grupo = (
            f"✅ *Retiro confirmado*\n"
            f"👤 Usuario: {usuario_nombre} (@{usuario_username})\n"
            f"💰 Fichas retiradas: {monto_fichas:,}\n"
            f"👑 Admin: {admin_nombre} (@{obtener_username(admin_id)})\n"
            f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        await enviar_notificacion(
            bot=context.bot,
            mensaje=mensaje_grupo,
            topic_id=TOPICO_CONFIRMACION_RETIRO,
            parse_mode='Markdown'
        )

        # ============================================================
        # 📝 EDITAR CAPTION DE LA FOTO
        # ============================================================
        try:
            caption_text = query.message.caption or ""
            await query.edit_message_caption(
                caption=caption_text + "\n\n✅ *RETIRO CONFIRMADO POR EL ADMIN*",
                reply_markup=None,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"No se pudo editar caption (probablemente no es una foto): {e}")
            try:
                await query.message.reply_text("✅ Retiro confirmado (no se pudo editar la foto).")
            except:
                pass

        # ============================================================
        # 📨 NOTIFICAR AL USUARIO
        # ============================================================
        keyboard = [
            [InlineKeyboardButton("📸 Solicitar comprobante", callback_data=f"retiros_comprobante_{solicitud_id}")]
        ]
        try:
            await context.bot.send_message(
                chat_id=int(usuario_id),
                text=(
                    f"✅ *¡RETIRO CONFIRMADO!*\n\n"
                    f"🆔 ID: <code>{solicitud_id}</code>\n"
                    f"💰 Fichas retiradas: *{monto_fichas:,}*\n"
                    f"👑 Administrador: @{obtener_username(admin_id)}\n"
                    f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
                    f"Tu retiro ha sido registrado exitosamente.\n"
                    f"Si deseas un comprobante, presiona el botón."
                ),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        except Exception as e:
            logger.error(f"Error notificando al usuario {usuario_id}: {e}")

        # ============================================================
        # ✅ CONFIRMACIÓN AL ADMIN
        # ============================================================
        await query.message.reply_text(
            f"✅ *RETIRO CONFIRMADO EXITOSAMENTE*\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"👤 Usuario: @{obtener_username(usuario_id)}\n"
            f"💰 Fichas retiradas: *{monto_fichas:,}*\n"
            f"💵 Descontado del saldo: {desc_saldo:,}\n"
            f"💎 Descontado del fondo: {desc_fondo:,}\n\n"
            f"✅ Operación completada.",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"❌ Error en confirmar_retiro: {e}")
        if update.callback_query:
            try:
                await update.callback_query.message.reply_text(f"❌ Error interno: {str(e)[:200]}")
            except:
                pass

async def cancelar_retiro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("❌ cancelar_retiro() llamado")
    try:
        query = update.callback_query
        await query.answer()

        admin_id = str(query.from_user.id)
        if not es_admin(admin_id):
            await query.answer("❌ Solo administradores pueden cancelar.", show_alert=True)
            return

        solicitud_id = query.data.replace("retiros_cancelar_", "")
        solicitud = obtener_solicitud_retiro_por_id(solicitud_id)
        if not solicitud:
            await query.edit_message_text("❌ Solicitud no encontrada.")
            return

        if solicitud.get("estado") != "pendiente":
            await query.edit_message_text(
                f"❌ Esta solicitud ya fue procesada. Estado actual: {solicitud.get('estado')}"
            )
            return

        usuario_id = solicitud.get("usuario_id")

        actualizar_solicitud_retiro(solicitud_id, {
            "estado": "cancelada",
            "admin_asignado": admin_id,
            "fecha_confirmacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

        try:
            await query.edit_message_caption(
                caption=query.message.caption + "\n\n❌ *RETIRO CANCELADO POR EL ADMIN*",
                reply_markup=None,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"No se pudo editar caption: {e}")

        try:
            await context.bot.send_message(
                chat_id=int(usuario_id),
                text=(
                    f"❌ *RETIRO CANCELADO*\n\n"
                    f"🆔 ID: <code>{solicitud_id}</code>\n\n"
                    f"⚠️ Tu solicitud de retiro ha sido <b>cancelada</b> por el administrador.\n\n"
                    f"📌 Posibles razones:\n"
                    f"• La captura de saldo no era válida.\n"
                    f"• El saldo no coincidía con lo solicitado.\n"
                    f"• La captura no era clara o no era válida.\n\n"
                    f"💡 Si tienes dudas, contacta al administrador responsable.\n"
                    f"👑 Admin: @{obtener_username(admin_id)}"
                ),
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error notificando al usuario {usuario_id}: {e}")

        await query.message.reply_text(
            f"❌ *RETIRO CANCELADO*\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"👤 Usuario: @{obtener_username(usuario_id)}\n\n"
            f"📨 El usuario ha sido notificado de la cancelación.",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"❌ Error en cancelar_retiro: {e}")
        if update.callback_query:
            await update.callback_query.message.reply_text(f"❌ Error interno: {str(e)[:200]}")

# ========== COMPROBANTE ==========
async def solicitar_comprobante(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📸 solicitar_comprobante() llamado")
    query = update.callback_query
    await query.answer()

    solicitud_id = query.data.replace("retiros_comprobante_", "")
    solicitud = obtener_solicitud_retiro_por_id(solicitud_id)
    if not solicitud:
        await query.edit_message_text("❌ Solicitud no encontrada.")
        return

    admin_id = solicitud.get("admin_asignado")
    if not admin_id:
        await query.edit_message_text("❌ No hay administrador asignado a esta solicitud.")
        return

    await query.edit_message_text(
        "📸 *Solicitud de comprobante enviada.*\n\n"
        "El administrador recibirá tu solicitud y te enviará el comprobante en breve."
    )

    try:
        await context.bot.send_message(
            chat_id=int(admin_id),
            text=(
                f"📸 *El usuario solicita un comprobante del retiro*\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>\n"
                f"👤 Usuario: @{obtener_username(solicitud.get('usuario_id'))}\n\n"
                f"Por favor, envía el comprobante de la transferencia a este usuario.\n"
                f"Presiona el botón y *ENVÍA UNA FOTO*."
            ),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📤 Enviar comprobante (foto)", callback_data=f"retiros_enviar_comprobante_{solicitud_id}")]
            ])
        )
    except Exception as e:
        logger.error(f"Error notificando a admin: {e}")

async def enviar_comprobante(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📤 enviar_comprobante() llamado")
    query = update.callback_query
    await query.answer()

    admin_id = str(query.from_user.id)
    if not es_admin(admin_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return ConversationHandler.END

    solicitud_id = query.data.replace("retiros_enviar_comprobante_", "")
    solicitud = obtener_solicitud_retiro_por_id(solicitud_id)
    if not solicitud:
        await query.edit_message_text("❌ Solicitud no encontrada.")
        return ConversationHandler.END

    context.user_data['enviando_comprobante'] = solicitud_id
    await query.edit_message_text(
        "📤 *Enviar comprobante*\n\n"
        "📸 *ENVÍA UNA FOTO* con el comprobante de la transferencia.\n"
        "La foto se reenviará automáticamente al usuario.\n\n"
        "❌ Escribe /cancelar para cancelar."
    )
    return ESPERANDO_COMPROBANTE

async def recibir_comprobante_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📥 recibir_comprobante_handler() llamado (foto)")
    solicitud_id = context.user_data.get('enviando_comprobante')
    if not solicitud_id:
        await update.message.reply_text("❌ No hay solicitud de comprobante activa.")
        return ConversationHandler.END

    solicitud = obtener_solicitud_retiro_por_id(solicitud_id)
    if not solicitud:
        await update.message.reply_text("❌ Solicitud no encontrada.")
        context.user_data.pop('enviando_comprobante', None)
        return ConversationHandler.END

    admin_id = str(update.effective_user.id)
    if not es_admin(admin_id):
        await update.message.reply_text("❌ Solo administradores pueden enviar comprobantes.")
        context.user_data.pop('enviando_comprobante', None)
        return ConversationHandler.END

    usuario_id = solicitud.get("usuario_id")
    if not usuario_id:
        await update.message.reply_text("❌ El usuario no está especificado en la solicitud.")
        context.user_data.pop('enviando_comprobante', None)
        return ConversationHandler.END

    if not update.message.photo:
        await update.message.reply_text("❌ Por favor, envía una foto como comprobante.")
        return ESPERANDO_COMPROBANTE

    photo = update.message.photo[-1]
    file_id = photo.file_id
    caption = update.message.caption or "📸 Comprobante de retiro"

    try:
        await context.bot.send_photo(
            chat_id=int(usuario_id),
            photo=file_id,
            caption=caption
        )
        await update.message.reply_text("✅ Comprobante enviado al usuario.")
        logger.info(f"📸 Comprobante enviado al usuario {usuario_id}")
    except Exception as e:
        logger.error(f"❌ Error enviando comprobante al usuario {usuario_id}: {e}")
        await update.message.reply_text(f"❌ Error al enviar el comprobante: {str(e)[:200]}")

    context.user_data.pop('enviando_comprobante', None)
    return ConversationHandler.END

# ========== CALLBACK CENTRAL ==========
async def callback_retiros(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    logger.info(f"📞 callback_retiros: {data}")

    if data.startswith("retiros_confirmar_"):
        await confirmar_retiro(update, context)
    elif data.startswith("retiros_cancelar_"):
        await cancelar_retiro(update, context)
    elif data.startswith("retiros_comprobante_"):
        await solicitar_comprobante(update, context)
    elif data.startswith("retiros_enviar_comprobante_"):
        return await enviar_comprobante(update, context)
    else:
        await query.answer("Opción no válida", show_alert=True)

# ========== CONVERSATION HANDLERS ==========
def get_conversation_handler():
    return ConversationHandler(
        entry_points=[CallbackQueryHandler(iniciar_retiro, pattern="^menu_retirar$")],
        states={
            MONTO_RETIRO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_monto_retiro)
            ],
            ESPERANDO_CONTRASENA_RETIRO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_contrasena_retiro)
            ],
            ESPERANDO_BOTON_FOTO: [
                CallbackQueryHandler(enviar_foto_retiro_inicio, pattern="^retiros_enviar_foto_inicio$")
            ],
            ESPERANDO_FOTO_RETIRO: [
                MessageHandler(filters.PHOTO, recibir_foto_retiro_handler)
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_retiro_conv),
            CallbackQueryHandler(volver_menu_retiro_conv, pattern="^menu_volver$")
        ],
        name="retiro_fichas",
        persistent=False,
        allow_reentry=True,
    )

def get_conversation_handlers():
    comprobante_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(enviar_comprobante, pattern="^retiros_enviar_comprobante_")],
        states={
            ESPERANDO_COMPROBANTE: [
                MessageHandler(filters.PHOTO, recibir_comprobante_handler)
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_retiro_conv),
            CallbackQueryHandler(volver_menu_retiro_conv, pattern="^menu_volver$")
        ],
        name="retiro_comprobante",
        persistent=False,
        allow_reentry=True,
    )
    return [get_conversation_handler(), comprobante_handler]

__all__ = [
    'callback_retiros',
    'get_conversation_handlers',
    'obtener_solicitudes_retiro_pendientes',
    'obtener_solicitud_retiro_por_id',
]
# modules/compras.py
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler, CommandHandler, MessageHandler, filters, CallbackQueryHandler

from database import (
    obtener_perfil, guardar_perfil,
    obtener_compras, guardar_compras, crear_solicitud_compra,
    obtener_solicitud_por_id, actualizar_solicitud,
    obtener_solicitudes_pendientes, obtener_solicitudes_usuario,
    es_admin, obtener_admins,
    agregar_registro_historial_compra,
    registrar_ingreso, registrar_movimiento_banco
)
from config import TOPICO_CONFIRMACION_COMPRA
from modules import menu
from modules.notificaciones import enviar_notificacion

logger = logging.getLogger(__name__)

MONTO_COMPRA = 100
ESPERANDO_FOTO_COMPRA = 102

def obtener_username(user_id, perfil=None):
    if not perfil:
        perfil = obtener_perfil(user_id)
    return perfil.get("telegram_username", f"Usuario_{user_id}") if perfil else f"Usuario_{user_id}"

def obtener_nombre_club(user_id, perfil=None):
    if not perfil:
        perfil = obtener_perfil(user_id)
    return perfil.get("club_nombre", "Socio") if perfil else "Socio"

# ========== FALLBACKS (vuelven al menú principal) ==========
async def cancelar_compra_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: cancela la compra y muestra el menú principal."""
    logger.info("❌ Compra cancelada por fallback (/cancelar)")
    context.user_data.pop('compra_admin_ids', None)
    context.user_data.pop('compra_usuario_id', None)
    context.user_data.pop('compra_perfil', None)
    context.user_data.pop('solicitud_compra_foto_id', None)
    try:
        await menu.mostrar_menu_principal(update, context)
    except Exception as e:
        logger.error(f"Error mostrando menú desde fallback cancelar compra: {e}")
    return ConversationHandler.END

async def volver_menu_compra_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: vuelve al menú principal desde callback menu_volver."""
    logger.info("🔙 Volviendo al menú desde compra (callback menu_volver)")
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass
    context.user_data.pop('compra_admin_ids', None)
    context.user_data.pop('compra_usuario_id', None)
    context.user_data.pop('compra_perfil', None)
    context.user_data.pop('solicitud_compra_foto_id', None)
    try:
        await menu.mostrar_menu_principal(update, context)
    except Exception as e:
        logger.error(f"Error mostrando menú desde fallback volver compra: {e}")
    return ConversationHandler.END

# ========== FUNCIONES PRINCIPALES ==========
async def iniciar_compra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("🚀 iniciar_compra() llamado")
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
                "Para comprar fichas necesitas tener registrados:\n"
                "💳 Número de tarjeta magnética\n"
                "📱 Teléfono de contacto\n\n"
                "Usa el botón *Configuración* en tu perfil para registrarlos."
            )
            keyboard = [[InlineKeyboardButton("🔙 Volver al menú", callback_data="menu_volver")]]
            await query.edit_message_text(mensaje, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))
            return ConversationHandler.END

        admins = obtener_admins()
        if not admins:
            await query.edit_message_text(
                "❌ No hay administradores registrados en el sistema.\n"
                "Contacta al administrador del bot.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_volver")]])
            )
            return ConversationHandler.END

        if es_admin(user_id):
            admins_activos = [user_id]
        else:
            admins_activos = [aid for aid in admins if aid != user_id]
            if not admins_activos:
                await query.edit_message_text(
                    "❌ No hay administradores disponibles para procesar tu compra.\n"
                    "Contacta al administrador del club.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="menu_volver")]])
                )
                return ConversationHandler.END

        context.user_data['compra_admin_ids'] = admins_activos
        context.user_data['compra_usuario_id'] = user_id
        context.user_data['compra_perfil'] = perfil

        mensaje = (
            f"🌀 ───────────────────── 🌀\n"
            f"💰 *COMPRA DE FICHAS*\n"
            f"🌀 ───────────────────── 🌀\n\n"
            f"👤 Usuario: {obtener_nombre_club(user_id, perfil)} (@{obtener_username(user_id, perfil)})\n"
            f"💳 Tarjeta: `{tarjeta}`\n"
            f"📱 Teléfono: {telefono}\n\n"
            f"📝 Escribe el *NÚMERO DE FICHAS* que deseas comprar:\n"
            f"└─ <i>Ejemplo: 500</i>\n\n"
            f"💡 Recuerda que deberás realizar una transferencia real\n"
            f"al administrador que tome tu solicitud.\n\n"
            f"🌀 ───────────────────── 🌀"
        )
        keyboard = [[InlineKeyboardButton("◀️ Cancelar", callback_data="menu_volver")]]
        await query.edit_message_text(mensaje, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))
        logger.info(f"📤 Devolviendo estado MONTO_COMPRA ({MONTO_COMPRA}) para usuario {user_id}")
        return MONTO_COMPRA

    except Exception as e:
        logger.error(f"❌ Error en iniciar_compra: {e}", exc_info=True)
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")
        return ConversationHandler.END

async def recibir_monto_compra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("💰 recibir_monto_compra() llamado")
    logger.info(f"📝 Mensaje recibido: {update.message.text}")
    try:
        texto = update.message.text.strip()
        try:
            monto = int(texto)
        except ValueError:
            await update.message.reply_text("❌ Por favor, ingresa un número válido.")
            return MONTO_COMPRA

        if monto <= 49:
            await update.message.reply_text("❌ El monto minimo es 50.")
            return MONTO_COMPRA
        if monto >= 5001:
            await update.message.reply_text("❌ El monto máximo es 5,000 fichas.")
            return MONTO_COMPRA

        user_id = str(update.effective_user.id)
        perfil = context.user_data.get('compra_perfil') or obtener_perfil(user_id)
        if not perfil:
            await update.message.reply_text("❌ No estás registrado. Usa /start.")
            return ConversationHandler.END

        tarjeta = perfil.get("tarjeta_magnetica", "No registrada")
        telefono = perfil.get("telefono", "No registrado")
        nombre_club = perfil.get("club_nombre", "Socio")

        solicitud = crear_solicitud_compra(
            usuario_id=user_id,
            usuario_nombre=nombre_club,
            monto_fichas=monto,
            tarjeta_usuario=tarjeta,
            telefono_usuario=telefono
        )
        solicitud_id = solicitud["id"]
        context.user_data['solicitud_id'] = solicitud_id

        admin_ids = context.user_data.get('compra_admin_ids', [])
        for admin_id in admin_ids:
            try:
                await context.bot.send_message(
                    chat_id=int(admin_id),
                    text=(
                        f"📥 *NUEVA SOLICITUD DE COMPRA DE FICHAS*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"🆔 ID: <code>{solicitud_id}</code>\n"
                        f"👤 Usuario: @{obtener_username(user_id, perfil)}\n"
                        f"📛 Nombre en club: {nombre_club}\n"
                        f"💰 Fichas solicitadas: *{monto:,}*\n"
                        f"💳 Tarjeta: `{tarjeta}`\n"
                        f"📱 Teléfono: {telefono}\n"
                        f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
                        f"💡 El primer administrador que tome la solicitud será el responsable.\n"
                        f"🔹 <i>Una vez tomada, el usuario recibirá tus datos para hacer la transferencia.</i>"
                    ),
                    parse_mode="Markdown",
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton("📥 TOMAR SOLICITUD", callback_data=f"compras_tomar_{solicitud_id}")
                    ]])
                )
            except Exception as e:
                logger.error(f"❌ Error notificando a admin {admin_id}: {e}")

        mensaje = (
            f"✅ *SOLICITUD DE COMPRA CREADA*\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"💰 Fichas solicitadas: *{monto:,}*\n\n"
            f"⏳ Estado: *PENDIENTE*\n\n"
            f"📨 Se ha notificado a todos los administradores.\n"
            f"En cuanto un administrador tome tu solicitud, recibirás sus datos\n"
            f"para realizar la transferencia real.\n\n"
            f"<i>Recuerda que deberás enviar una captura de la transferencia</i>"
        )
        keyboard = [[InlineKeyboardButton("🏠 Volver al menú", callback_data="menu_volver")]]
        await update.message.reply_text(mensaje, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

        context.user_data.pop('compra_admin_ids', None)
        context.user_data.pop('compra_usuario_id', None)
        context.user_data.pop('compra_perfil', None)
        logger.info(f"✅ Compra creada con ID {solicitud_id} para usuario {user_id}")
        return ConversationHandler.END

    except Exception as e:
        logger.error(f"❌ Error en recibir_monto_compra: {e}", exc_info=True)
        await update.message.reply_text(f"❌ Error interno: {str(e)[:200]}")
        return ConversationHandler.END

async def tomar_solicitud_compra(update: Update, context: ContextTypes.DEFAULT_TYPE, solicitud_id: str = None):
    """
    Toma una solicitud de compra.
    - Si se pasa solicitud_id, se usa directamente (llamada desde panel).
    - Si no, se extrae del callback_query.data (notificación).
    """
    logger.info("📥 tomar_solicitud_compra() llamado")
    try:
        query = update.callback_query
        await query.answer()

        admin_id = str(query.from_user.id)
        if not es_admin(admin_id):
            await query.answer("❌ Solo administradores pueden tomar solicitudes.", show_alert=True)
            return

        if solicitud_id is None:
            solicitud_id = query.data.replace("compras_tomar_", "")
            if not solicitud_id or solicitud_id == query.data:
                await query.edit_message_text("❌ No se pudo identificar la solicitud.")
                return

        solicitud = obtener_solicitud_por_id(solicitud_id)
        if not solicitud:
            await query.edit_message_text("❌ Solicitud no encontrada.")
            return

        if solicitud.get("estado") != "pendiente":
            await query.edit_message_text(f"❌ Esta solicitud ya fue tomada o cancelada. Estado: {solicitud.get('estado')}")
            return

        if solicitud.get("admin_asignado") is not None:
            await query.edit_message_text("❌ Esta solicitud ya tiene un administrador asignado.")
            return

        admin_perfil = obtener_perfil(admin_id)
        if not admin_perfil:
            await query.edit_message_text("❌ No se encontró tu perfil. Contacta al administrador principal.")
            return

        tarjeta_admin = admin_perfil.get("tarjeta_magnetica", "No registrada")
        telefono_admin = admin_perfil.get("telefono", "No registrado")
        nombre_admin = admin_perfil.get("club_nombre", "Admin")

        if tarjeta_admin == "No registrada" or telefono_admin == "No registrado":
            await query.answer(
                "❌ No tienes datos de pago registrados (tarjeta y teléfono). "
                "Configúralos primero en el Panel Admin > Configurar mis datos.",
                show_alert=True
            )
            return

        actualizar_solicitud(solicitud_id, {"admin_asignado": admin_id, "estado": "esperando_foto"})

        usuario_id = solicitud.get("usuario_id")
        monto = solicitud.get("monto_fichas")

        try:
            await context.bot.send_message(
                chat_id=int(usuario_id),
                text=(
                    f"📥 *TU SOLICITUD HA SIDO TOMADA*\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"🆔 ID: <code>{solicitud_id}</code>\n"
                    f"💰 Fichas: *{monto:,}*\n\n"
                    f"👤 *Administrador responsable:*\n"
                    f"   📛 {nombre_admin}\n"
                    f"   💳 Tarjeta: `{tarjeta_admin}`\n"
                    f"   📱 Teléfono: {telefono_admin}\n\n"
                    f"📌 *Instrucciones para completar tu compra:*\n"
                    f"───────────────────────────\n"
                    f"1️⃣ Realiza la transferencia del monto acordado\n"
                    f"   a la tarjeta del administrador mostrada arriba.\n"
                    f"2️⃣ Toma una *captura de pantalla* de la transferencia.\n"
                    f"3️⃣ Presiona el botón *📸 ENVIAR FOTO* y envía la captura.\n\n"
                    f"⚠️ La foto será enviada al administrador para confirmar el pago.\n"
                    f"⏳ Una vez confirmado, recibirás tus fichas."
                ),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("📸 ENVIAR FOTO", callback_data=f"compras_enviar_foto_{solicitud_id}")
                ]])
            )
        except Exception as e:
            logger.error(f"❌ Error enviando instrucciones al usuario {usuario_id}: {e}")
            await query.edit_message_text(
                f"⚠️ No se pudo notificar al usuario, pero la solicitud está en espera de foto.\n"
                f"El usuario puede usar el botón en el menú o contactar al admin.\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>",
                parse_mode="Markdown"
            )

        await query.edit_message_text(
            f"✅ *SOLICITUD TOMADA CON ÉXITO*\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"👤 Usuario: @{obtener_username(usuario_id)}\n"
            f"💰 Fichas: *{monto:,}*\n\n"
            f"📨 Se han enviado tus datos de contacto al usuario con el botón para enviar la foto.\n"
            f"📸 El usuario debe presionar 'ENVIAR FOTO' y enviar la captura.\n"
            f"Te notificaremos cuando llegue la foto.",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"❌ Error en tomar_solicitud_compra: {e}", exc_info=True)
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

async def enviar_foto_compra_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📸 enviar_foto_compra_inicio() llamado")
    query = update.callback_query
    await query.answer()
    user_id = str(query.from_user.id)
    solicitud_id = query.data.replace("compras_enviar_foto_", "")

    solicitud = obtener_solicitud_por_id(solicitud_id)
    if not solicitud:
        await query.edit_message_text("❌ Solicitud no encontrada.")
        return ConversationHandler.END

    if solicitud.get("usuario_id") != user_id:
        await query.answer("❌ Esta solicitud no te pertenece.", show_alert=True)
        return ConversationHandler.END

    if solicitud.get("estado") != "esperando_foto":
        estado = solicitud.get("estado")
        await query.edit_message_text(
            f"❌ Esta solicitud no está en estado 'esperando_foto', está en '{estado}'.\n"
            "Si crees que es un error, contacta a un administrador."
        )
        return ConversationHandler.END

    context.user_data['solicitud_compra_foto_id'] = solicitud_id

    mensaje = (
        f"📸 *ENVÍA TU CAPTURA DE TRANSFERENCIA*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🆔 ID: <code>{solicitud_id}</code>\n\n"
        f"📎 Por favor, envía la captura de pantalla de la transferencia que realizaste.\n"
        f"Debe mostrarse el monto y la confirmación del pago.\n\n"
        f"⚠️ La foto será enviada al administrador para confirmar el pago.\n"
        f"⏳ Una vez confirmado, recibirás tus fichas.\n\n"
        f"📎 *Envía la foto ahora*"
    )
    keyboard = [[InlineKeyboardButton("❌ Cancelar", callback_data="menu_volver")]]
    await query.edit_message_text(mensaje, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))
    return ESPERANDO_FOTO_COMPRA

async def recibir_foto_compra_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("📸 recibir_foto_compra_handler() llamado")
    user_id = str(update.effective_user.id)
    solicitud_id = context.user_data.get('solicitud_compra_foto_id')
    if not solicitud_id:
        await update.message.reply_text("❌ No hay solicitud activa. Vuelve a intentarlo.")
        return ConversationHandler.END

    solicitud = obtener_solicitud_por_id(solicitud_id)
    if not solicitud:
        await update.message.reply_text("❌ Solicitud no encontrada.")
        context.user_data.pop('solicitud_compra_foto_id', None)
        return ConversationHandler.END

    if solicitud.get("usuario_id") != user_id:
        await update.message.reply_text("❌ Esta solicitud no te pertenece.")
        context.user_data.pop('solicitud_compra_foto_id', None)
        return ConversationHandler.END

    if solicitud.get("estado") != "esperando_foto":
        await update.message.reply_text(
            f"❌ Esta solicitud ya no está en 'esperando_foto' (estado: {solicitud.get('estado')}).\n"
            "Si crees que es un error, contacta a un administrador."
        )
        context.user_data.pop('solicitud_compra_foto_id', None)
        return ConversationHandler.END

    admin_id = solicitud.get("admin_asignado")
    if not admin_id:
        admins = obtener_admins()
        admin_id = admins[0] if admins else None
        if not admin_id:
            await update.message.reply_text("❌ No hay administradores disponibles.")
            context.user_data.pop('solicitud_compra_foto_id', None)
            return ConversationHandler.END
        actualizar_solicitud(solicitud_id, {"admin_asignado": admin_id})

    photo = update.message.photo[-1]
    file = await photo.get_file()
    file_id = file.file_id

    actualizar_solicitud(solicitud_id, {"foto_id": file_id, "estado": "foto_enviada"})

    try:
        await context.bot.send_photo(
            chat_id=int(admin_id),
            photo=file_id,
            caption=(
                f"📸 *NUEVA CAPTURA DE TRANSFERENCIA*\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>\n"
                f"👤 Usuario: @{obtener_username(user_id)}\n"
                f"💰 Fichas a entregar: *{solicitud.get('monto_fichas', 0):,}*\n"
                f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
                f"✅ Verifica que la transferencia coincida con el monto.\n"
                f"🔹 Si es correcto, confirma la compra."
            ),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("✅ CONFIRMAR COMPRA", callback_data=f"compras_confirmar_{solicitud_id}"),
                    InlineKeyboardButton("❌ CANCELAR COMPRA", callback_data=f"compras_cancelar_{solicitud_id}")
                ]
            ])
        )
        logger.info(f"📸 Foto enviada al admin {admin_id} para solicitud {solicitud_id}")
    except Exception as e:
        logger.error(f"❌ Error enviando foto al admin {admin_id}: {e}")
        admins = obtener_admins()
        fallback_admin = admins[0] if admins else None
        if fallback_admin and str(fallback_admin) != str(admin_id):
            try:
                await context.bot.send_photo(
                    chat_id=int(fallback_admin),
                    photo=file_id,
                    caption=(
                        f"📸 *NUEVA CAPTURA DE TRANSFERENCIA*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"🆔 ID: <code>{solicitud_id}</code>\n"
                        f"👤 Usuario: @{obtener_username(user_id)}\n"
                        f"💰 Fichas a entregar: *{solicitud.get('monto_fichas', 0):,}*\n"
                        f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
                        f"⚠️ *NOTA:* El admin original no pudo ser contactado.\n"
                        f"✅ Verifica que la transferencia coincida con el monto.\n"
                        f"🔹 Si es correcto, confirma la compra."
                    ),
                    parse_mode="Markdown",
                    reply_markup=InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton("✅ CONFIRMAR COMPRA", callback_data=f"compras_confirmar_{solicitud_id}"),
                            InlineKeyboardButton("❌ CANCELAR COMPRA", callback_data=f"compras_cancelar_{solicitud_id}")
                        ]
                    ])
                )
                logger.info(f"📸 Foto enviada al admin principal como fallback")
            except Exception as e2:
                logger.error(f"❌ Error también con admin principal: {e2}")
                await update.message.reply_text(
                    "❌ No se pudo enviar la foto a ningún administrador.\n"
                    "Contacta al administrador principal manualmente."
                )
                context.user_data.pop('solicitud_compra_foto_id', None)
                return ConversationHandler.END

    await update.message.reply_text(
        f"✅ *CAPTURA ENVIADA*\n\n"
        f"📸 Tu captura de transferencia ha sido enviada al administrador.\n"
        f"⏳ El administrador verificará el pago y confirmará tu compra.\n"
        f"Recibirás una notificación cuando sea confirmada."
    )

    context.user_data.pop('solicitud_compra_foto_id', None)
    return ConversationHandler.END

async def confirmar_compra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("✅ confirmar_compra() llamado")
    try:
        query = update.callback_query
        await query.answer()

        admin_id = str(query.from_user.id)
        if not es_admin(admin_id):
            await query.answer("❌ Solo administradores pueden confirmar.", show_alert=True)
            return

        solicitud_id = query.data.replace("compras_confirmar_", "")
        solicitud = obtener_solicitud_por_id(solicitud_id)
        if not solicitud:
            await query.edit_message_text("❌ Solicitud no encontrada.")
            return

        if solicitud.get("estado") != "foto_enviada":
            await query.edit_message_text(f"❌ Esta solicitud no está en estado 'foto_enviada'. Estado actual: {solicitud.get('estado')}")
            return

        if solicitud.get("admin_asignado") != admin_id:
            await query.answer("❌ No eres el administrador responsable de esta solicitud.", show_alert=True)
            return

        usuario_id = solicitud.get("usuario_id")
        monto_fichas = solicitud.get("monto_fichas")

        actualizar_solicitud(solicitud_id, {
            "estado": "completada",
            "fecha_confirmacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

        usuario_perfil = obtener_perfil(usuario_id)
        usuario_nombre = usuario_perfil.get("club_nombre", "Socio") if usuario_perfil else "Socio"
        usuario_username = usuario_perfil.get("telegram_username", "sin_username") if usuario_perfil else "sin_username"
        admin_perfil = obtener_perfil(admin_id)
        admin_nombre = admin_perfil.get("club_nombre", "Admin") if admin_perfil else "Admin"

        agregar_registro_historial_compra(
            usuario_id=usuario_id,
            usuario_nombre=usuario_nombre,
            usuario_username=usuario_username,
            admin_id=admin_id,
            admin_nombre=admin_nombre,
            monto_fichas=monto_fichas
        )

        registrar_ingreso(admin_id, monto_fichas)  # Aumenta recibido del admin

        # ============================================================
        # 💰 MOVIMIENTO DE BANCO
        # El usuario "paga" (origen) → el admin "recibe" (destino)
        # El admin recibe el monto íntegro como saldo (no fondo)
        # ============================================================
        registrar_movimiento_banco(
            tipo="compra",
            origen_id=usuario_id,
            origen_nombre=usuario_nombre,
            destino_id=admin_id,
            destino_nombre=admin_nombre,
            monto=monto_fichas,
            detalle=f"Compra confirmada por {admin_nombre}",
            descuento_saldo=0,
            descuento_fondo=0
        )
        logger.info(f"📜 Registro añadido al historial: {usuario_id} compró {monto_fichas} fichas con admin {admin_id}")

        # ============================================================
        # 📢 NOTIFICACIÓN AL GRUPO (TÓPICO COMPRAS)
        # ============================================================
        mensaje_grupo = (
            f"✅ *Compra confirmada*\n"
            f"👤 Usuario: {usuario_nombre} (@{usuario_username})\n"
            f"💰 Fichas: {monto_fichas:,}\n"
            f"👑 Admin: {admin_nombre} (@{obtener_username(admin_id)})\n"
            f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        await enviar_notificacion(
            bot=context.bot,
            mensaje=mensaje_grupo,
            topic_id=TOPICO_CONFIRMACION_COMPRA,
            parse_mode='Markdown'
        )

        try:
            await query.edit_message_caption(
                caption=query.message.caption + "\n\n✅ *COMPRA CONFIRMADA POR EL ADMIN*",
                reply_markup=None,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"No se pudo editar caption: {e}")

        try:
            await context.bot.send_message(
                chat_id=int(usuario_id),
                text=(
                    f"✅ *¡COMPRA CONFIRMADA!*\n\n"
                    f"🆔 ID: <code>{solicitud_id}</code>\n"
                    f"💰 Fichas compradas: *{monto_fichas:,}*\n"
                    f"👑 Administrador: @{obtener_username(admin_id)}\n"
                    f"📅 Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
                    f"¡Tu compra ha sido registrada exitosamente!"
                ),
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error notificando al usuario {usuario_id}: {e}")

        await query.message.reply_text(
            f"✅ *COMPRA CONFIRMADA EXITOSAMENTE*\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"👤 Usuario: @{obtener_username(usuario_id)}\n"
            f"💰 Fichas registradas: *{monto_fichas:,}*\n\n"
            f"✅ Operación completada.",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"❌ Error en confirmar_compra: {e}", exc_info=True)
        if update.callback_query:
            await update.callback_query.message.reply_text(f"❌ Error interno: {str(e)[:200]}")

async def cancelar_compra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("❌ cancelar_compra() llamado")
    try:
        query = update.callback_query
        await query.answer()

        admin_id = str(query.from_user.id)
        if not es_admin(admin_id):
            await query.answer("❌ Solo administradores pueden cancelar.", show_alert=True)
            return

        solicitud_id = query.data.replace("compras_cancelar_", "")
        solicitud = obtener_solicitud_por_id(solicitud_id)
        if not solicitud:
            await query.edit_message_text("❌ Solicitud no encontrada.")
            return

        if solicitud.get("estado") != "foto_enviada":
            await query.edit_message_text(f"❌ Esta solicitud no está en estado 'foto_enviada'. Estado actual: {solicitud.get('estado')}")
            return

        if solicitud.get("admin_asignado") != admin_id:
            await query.answer("❌ No eres el administrador responsable de esta solicitud.", show_alert=True)
            return

        usuario_id = solicitud.get("usuario_id")

        actualizar_solicitud(solicitud_id, {
            "estado": "cancelada",
            "fecha_confirmacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

        try:
            await query.edit_message_caption(
                caption=query.message.caption + "\n\n❌ *COMPRA CANCELADA POR EL ADMIN*",
                reply_markup=None,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"No se pudo editar caption: {e}")

        try:
            await context.bot.send_message(
                chat_id=int(usuario_id),
                text=(
                    f"❌ *COMPRA CANCELADA*\n\n"
                    f"🆔 ID: <code>{solicitud_id}</code>\n\n"
                    f"⚠️ Tu solicitud de compra ha sido <b>cancelada</b> por el administrador.\n\n"
                    f"📌 Posibles razones:\n"
                    f"• La transferencia no fue verificada correctamente.\n"
                    f"• El monto no coincide con el solicitado.\n"
                    f"• La captura no era clara o no era válida.\n\n"
                    f"💡 Si tienes dudas, contacta al administrador responsable.\n"
                    f"👑 Admin: @{obtener_username(admin_id)}"
                ),
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error notificando al usuario {usuario_id}: {e}")

        await query.message.reply_text(
            f"❌ *COMPRA CANCELADA*\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"👤 Usuario: @{obtener_username(usuario_id)}\n\n"
            f"📨 El usuario ha sido notificado de la cancelación.",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"❌ Error en cancelar_compra: {e}", exc_info=True)
        if update.callback_query:
            await update.callback_query.message.reply_text(f"❌ Error interno: {str(e)[:200]}")

async def callback_compras(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    logger.info(f"📞 callback_compras: {data}")

    if data.startswith("compras_tomar_"):
        await tomar_solicitud_compra(update, context)
    elif data.startswith("compras_confirmar_"):
        await confirmar_compra(update, context)
    elif data.startswith("compras_cancelar_"):
        await cancelar_compra(update, context)
    else:
        await query.answer("Opción no válida", show_alert=True)

# ========== CONVERSATION HANDLERS ==========
def get_conversation_handler():
    logger.info("📝 Registrando ConversationHandler de compra (MONTO_COMPRA)")
    return ConversationHandler(
        entry_points=[CallbackQueryHandler(iniciar_compra, pattern="^menu_comprar$")],
        states={
            MONTO_COMPRA: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_monto_compra)
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_compra_conv),
            CallbackQueryHandler(volver_menu_compra_conv, pattern="^menu_volver$")
        ],
        name="compra_fichas",
        persistent=False,
        allow_reentry=True,
    )

def get_conversation_handlers():
    logger.info("📝 Registrando ConversationHandler de foto (ESPERANDO_FOTO_COMPRA)")
    foto_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(enviar_foto_compra_inicio, pattern="^compras_enviar_foto_")],
        states={
            ESPERANDO_FOTO_COMPRA: [
                MessageHandler(filters.PHOTO, recibir_foto_compra_handler)
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_compra_conv),
            CallbackQueryHandler(volver_menu_compra_conv, pattern="^menu_volver$")
        ],
        name="compra_foto",
        persistent=False,
        allow_reentry=True,
    )
    return [get_conversation_handler(), foto_handler]

__all__ = [
    'callback_compras',
    'get_conversation_handlers',
    'tomar_solicitud_compra',  # Exportado para admin_panel
]
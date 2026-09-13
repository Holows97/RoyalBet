# modules/banco.py
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, filters, CallbackQueryHandler
)

from database import (
    es_admin, obtener_admins, obtener_perfil,
    obtener_saldo_admin,
    obtener_recibido_admin, obtener_retirado_admin,
    obtener_fondo_admin, obtener_total_disponible_admin,
    agregar_fondo_admin, transferir_con_fondo,
    extraer_dinero, registrar_movimiento_banco,
    obtener_historial_banco
)

logger = logging.getLogger(__name__)

# ========== FUNCIÓN LOCAL DE USUARIO ==========
def obtener_username(user_id, perfil=None):
    """Obtiene el username de Telegram desde el perfil."""
    if not perfil:
        perfil = obtener_perfil(user_id)
    return perfil.get("telegram_username", f"Usuario_{user_id}") if perfil else f"Usuario_{user_id}"

# ========== ESTADOS ==========
AGREGAR_FONDO_SELECCIONAR = 610
AGREGAR_FONDO_INGRESAR_MONTO = 611
AGREGAR_FONDO_CONFIRMAR = 612

TRANSFERIR_SELECCIONAR = 620
TRANSFERIR_INGRESAR_MONTO = 621
TRANSFERIR_CONFIRMAR = 622

EXTRAER_INGRESAR_MONTO = 631
EXTRAER_CONFIRMAR = 632

# ========== CANCELACIÓN ==========
async def cancelar_operacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "❌ Operación cancelada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
    else:
        await update.message.reply_text(
            "❌ Operación cancelada.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
    return ConversationHandler.END

# ========== MENÚ PRINCIPAL DEL BANCO ==========
async def menu_banco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    admins = obtener_admins()
    total_recibido = 0
    total_retirado = 0
    total_fondo = 0
    detalles = []

    for uid in admins:
        recibido = obtener_recibido_admin(uid)
        retirado = obtener_retirado_admin(uid)
        fondo = obtener_fondo_admin(uid)
        saldo = recibido - retirado
        disponible = saldo + fondo
        total_recibido += recibido
        total_retirado += retirado
        total_fondo += fondo
        nombre = obtener_username(uid)
        detalles.append((nombre, disponible, saldo, fondo, recibido, retirado))

    total_saldo = total_recibido - total_retirado
    total_disponible = total_saldo + total_fondo

    mensaje = (
        f"🏦 <b>BANCO - RESUMEN GLOBAL</b>\n"
        f"══════════════════════\n"
        f"📊 <b>DISPONIBLE:          {total_disponible:,} fichas</b>\n"
        f"💵 Saldo Real: {total_saldo:,} fichas\n"
        f"💎 Fondo Real: {total_fondo:,} fichas\n\n"
                
        f"💰 Recibido: {total_recibido:,} fichas\n"
        f"📤 Retirado: {total_retirado:,} fichas\n\n"
                
        f"👑 <b>Desglose por administrador:</b>\n"
    )

    # Mostrar detalles de cada admin (solo los primeros 10 para no saturar)
    for nombre, disponible, saldo, fondo, recibido, retirado in detalles[:10]:
        mensaje +=(
            f"══════════════════════\n"
            f"    <b>- {nombre}:  disponible {disponible:,} $</b>\n"
            f"    <b>       💼 Saldo: {saldo:,}     🏛 Fondo: {fondo:,}</b>\n"
            f"══════════════════════\n"
        )
    if len(detalles) > 10:
        mensaje += f"   ... y {len(detalles)-10} administradores más.\n"

    teclado = [
        [InlineKeyboardButton("➕ Agregar fondo", callback_data="banco_agregar_fondo")],
        [InlineKeyboardButton("🔄 Transferir dinero", callback_data="banco_transferir")],
        [InlineKeyboardButton("🏧 Extraer dinero", callback_data="banco_extraer")],
        [InlineKeyboardButton("📜 Historial", callback_data="banco_historial")],
        [InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")]
    ]
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

# ========== AGREGAR FONDO ==========
async def agregar_fondo_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    admins = obtener_admins()
    if not admins:
        await query.edit_message_text("❌ No hay administradores disponibles.")
        return

    mensaje = "➕ <b>Agregar fondo</b>\n\nSelecciona el administrador destino (incluyéndote a ti mismo):"
    teclado = []
    for uid in admins:
        perfil = obtener_perfil(uid)
        nombre = perfil.get("club_nombre", f"Usuario {uid}") if perfil else f"Usuario {uid}"
        username = perfil.get("telegram_username")
        teclado.append([InlineKeyboardButton(f"📤 {username}", callback_data=f"banco_agregar_fondo_select_{uid}")])
    teclado.append([InlineKeyboardButton("🔙 Cancelar", callback_data="admin_banco")])

    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")
    return AGREGAR_FONDO_SELECCIONAR

async def agregar_fondo_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)
    destino_id = query.data.replace("banco_agregar_fondo_select_", "")

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    context.user_data['agregar_fondo_destino'] = destino_id
    mensaje = (
        f"➕ Agregar fondo\n"
        f"Destino: @{obtener_username(destino_id)}\n\n"
        f"Escribe el monto a agregar (fichas):"
    )
    await query.edit_message_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="admin_banco")]]))
    return AGREGAR_FONDO_INGRESAR_MONTO

async def agregar_fondo_monto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin_id = str(update.effective_user.id)
    destino_id = context.user_data.get('agregar_fondo_destino')
    if not destino_id:
        await update.message.reply_text("❌ Sesión expirada.")
        return ConversationHandler.END

    try:
        monto = int(update.message.text.strip())
        if monto <= 0:
            await update.message.reply_text("❌ El monto debe ser mayor a 0.")
            return AGREGAR_FONDO_INGRESAR_MONTO
    except ValueError:
        await update.message.reply_text("❌ Ingresa un número válido.")
        return AGREGAR_FONDO_INGRESAR_MONTO

    context.user_data['agregar_fondo_monto'] = monto
    destino_nombre = obtener_username(destino_id)
    mensaje = (
        f"➕ <b>Confirmar agregar fondo</b>\n\n"
        f"📥 Destino: @{destino_nombre}\n"
        f"💰 Monto: <b>{monto:,}</b> fichas\n\n"
        f"¿Confirmar?"
    )
    teclado = [
        [InlineKeyboardButton("✅ Confirmar", callback_data="banco_agregar_fondo_confirmar")],
        [InlineKeyboardButton("❌ Cancelar", callback_data="admin_banco")]
    ]
    await update.message.reply_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(teclado))
    return AGREGAR_FONDO_CONFIRMAR

async def agregar_fondo_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)
    destino_id = context.user_data.get('agregar_fondo_destino')
    monto = context.user_data.get('agregar_fondo_monto')

    if not destino_id or not monto:
        await query.edit_message_text("❌ Sesión expirada.")
        return ConversationHandler.END

    agregar_fondo_admin(destino_id, monto)
    origen_nombre = obtener_username(admin_id)
    destino_nombre = obtener_username(destino_id)

    registrar_movimiento_banco(
        tipo="fondo",
        origen_id=admin_id,
        origen_nombre=origen_nombre,
        destino_id=destino_id,
        destino_nombre=destino_nombre,
        monto=monto,
        detalle=f"Fondo acreditado por {origen_nombre}"
    )

    await query.edit_message_text(
        f"✅ Fondo agregado exitosamente.\n\n"
        f"📥 Destino: @{destino_nombre}\n"
        f"💰 Monto: {monto:,} fichas\n\n"
        f"Fondo actual de @{destino_nombre}: {obtener_fondo_admin(destino_id):,} fichas.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
    )
    context.user_data.pop('agregar_fondo_destino', None)
    context.user_data.pop('agregar_fondo_monto', None)
    return ConversationHandler.END

# ========== TRANSFERIR DINERO ==========
async def transferir_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    total_disponible = obtener_total_disponible_admin(admin_id)
    if total_disponible <= 0:
        await query.edit_message_text(
            f"❌ No tienes saldo disponible para transferir.\n"
            f"Total disponible: {total_disponible:,} fichas.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
        return

    admins = obtener_admins()
    admins_excluyendo_actual = [uid for uid in admins if uid != admin_id]
    if not admins_excluyendo_actual:
        await query.edit_message_text(
            "❌ No hay otros administradores para transferir.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
        return

    mensaje = f"🔄 <b>Transferir dinero</b>\nTotal disponible: {total_disponible:,} fichas\n\nSelecciona el administrador destinatario:"
    teclado = []
    for uid in admins_excluyendo_actual:
        perfil = obtener_perfil(uid)
        nombre = perfil.get("club_nombre", f"Usuario {uid}") if perfil else f"Usuario {uid}"
        username = perfil.get("telegram_username")
        teclado.append([InlineKeyboardButton(f"📤 {username}", callback_data=f"banco_transferir_select_{uid}")])
    teclado.append([InlineKeyboardButton("🔙 Cancelar", callback_data="admin_banco")])

    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")
    return TRANSFERIR_SELECCIONAR

async def transferir_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)
    destino_id = query.data.replace("banco_transferir_select_", "")

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    total_disponible = obtener_total_disponible_admin(admin_id)
    context.user_data['transferir_destino'] = destino_id
    mensaje = (
        f"🔄 Transferir dinero\n"
        f"Destino: @{obtener_username(destino_id)}\n"
        f"Total disponible: {total_disponible:,} fichas\n\n"
        f"Escribe el monto a transferir (número entero):"
    )
    await query.edit_message_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="admin_banco")]]))
    return TRANSFERIR_INGRESAR_MONTO

async def transferir_monto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin_id = str(update.effective_user.id)
    destino_id = context.user_data.get('transferir_destino')
    if not destino_id:
        await update.message.reply_text("❌ Sesión expirada.")
        return ConversationHandler.END

    try:
        monto = int(update.message.text.strip())
        if monto <= 0:
            await update.message.reply_text("❌ El monto debe ser mayor a 0.")
            return TRANSFERIR_INGRESAR_MONTO
    except ValueError:
        await update.message.reply_text("❌ Ingresa un número válido.")
        return TRANSFERIR_INGRESAR_MONTO

    total_disponible = obtener_total_disponible_admin(admin_id)
    if monto > total_disponible:
        await update.message.reply_text(f"❌ Saldo insuficiente. Tienes {total_disponible:,} fichas disponibles.")
        return TRANSFERIR_INGRESAR_MONTO

    context.user_data['transferir_monto'] = monto
    saldo_actual = obtener_saldo_admin(admin_id)
    descuento_saldo = min(monto, saldo_actual)
    descuento_fondo = monto - descuento_saldo

    destino_nombre = obtener_username(destino_id)
    mensaje = (
        f"🔄 <b>Confirmar transferencia</b>\n\n"
        f"📤 Origen: @{obtener_username(admin_id)}\n"
        f"📥 Destino: @{destino_nombre}\n"
        f"💰 Monto: <b>{monto:,}</b> fichas\n"
        f"💵 Descuento del saldo: {descuento_saldo:,}\n"
        f"💎 Descuento del fondo: {descuento_fondo:,}\n\n"
        f"¿Confirmar?"
    )
    teclado = [
        [InlineKeyboardButton("✅ Confirmar", callback_data="banco_transferir_confirmar")],
        [InlineKeyboardButton("❌ Cancelar", callback_data="admin_banco")]
    ]
    await update.message.reply_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(teclado))
    return TRANSFERIR_CONFIRMAR

async def transferir_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)
    destino_id = context.user_data.get('transferir_destino')
    monto = context.user_data.get('transferir_monto')

    if not destino_id or not monto:
        await query.edit_message_text("❌ Sesión expirada.")
        return ConversationHandler.END

    exito, mensaje, desc_saldo, desc_fondo = transferir_con_fondo(admin_id, destino_id, monto)
    if exito:
        origen_nombre = obtener_username(admin_id)
        destino_nombre = obtener_username(destino_id)
        registrar_movimiento_banco(
            tipo="transferencia",
            origen_id=admin_id,
            origen_nombre=origen_nombre,
            destino_id=destino_id,
            destino_nombre=destino_nombre,
            monto=monto,
            detalle=f"Transferencia de {origen_nombre} a {destino_nombre}",
            descuento_saldo=desc_saldo,
            descuento_fondo=desc_fondo
        )
        await query.edit_message_text(
            f"✅ Transferencia exitosa.\n\n"
            f"📤 Origen: @{origen_nombre}\n"
            f"📥 Destino: @{destino_nombre}\n"
            f"💰 Monto: {monto:,} fichas\n"
            f"💵 Descontado del saldo: {desc_saldo:,}\n"
            f"💎 Descontado del fondo: {desc_fondo:,}\n\n"
            f"Total disponible actual: {obtener_total_disponible_admin(admin_id):,} fichas.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
    else:
        await query.edit_message_text(f"❌ Error: {mensaje}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]]))

    context.user_data.pop('transferir_destino', None)
    context.user_data.pop('transferir_monto', None)
    return ConversationHandler.END

# ========== EXTRAER DINERO ==========
async def extraer_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    total_disponible = obtener_total_disponible_admin(admin_id)
    if total_disponible <= 0:
        await query.edit_message_text(
            f"❌ No tienes saldo para extraer.\n"
            f"Total disponible: {total_disponible:,} fichas.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
        return

    mensaje = (
        f"🏧 <b>Extraer dinero</b>\n"
        f"Total disponible: {total_disponible:,} fichas\n\n"
        f"Escribe el monto a extraer (número entero):"
    )
    await query.edit_message_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="admin_banco")]]))
    return EXTRAER_INGRESAR_MONTO

async def extraer_monto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin_id = str(update.effective_user.id)

    try:
        monto = int(update.message.text.strip())
        if monto <= 0:
            await update.message.reply_text("❌ El monto debe ser mayor a 0.")
            return EXTRAER_INGRESAR_MONTO
    except ValueError:
        await update.message.reply_text("❌ Ingresa un número válido.")
        return EXTRAER_INGRESAR_MONTO

    total_disponible = obtener_total_disponible_admin(admin_id)
    if monto > total_disponible:
        await update.message.reply_text(f"❌ Saldo insuficiente. Tienes {total_disponible:,} fichas disponibles.")
        return EXTRAER_INGRESAR_MONTO

    context.user_data['extraer_monto'] = monto
    saldo_actual = obtener_saldo_admin(admin_id)
    descuento_saldo = min(monto, saldo_actual)
    descuento_fondo = monto - descuento_saldo

    mensaje = (
        f"🏧 <b>Confirmar extracción</b>\n\n"
        f"👤 Admin: @{obtener_username(admin_id)}\n"
        f"💰 Monto: <b>{monto:,}</b> fichas\n"
        f"💵 Descuento del saldo: {descuento_saldo:,}\n"
        f"💎 Descuento del fondo: {descuento_fondo:,}\n\n"
        f"¿Confirmar?"
    )
    teclado = [
        [InlineKeyboardButton("✅ Confirmar", callback_data="banco_extraer_confirmar")],
        [InlineKeyboardButton("❌ Cancelar", callback_data="admin_banco")]
    ]
    await update.message.reply_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(teclado))
    return EXTRAER_CONFIRMAR

async def extraer_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)
    monto = context.user_data.get('extraer_monto')

    if not monto:
        await query.edit_message_text("❌ Sesión expirada.")
        return ConversationHandler.END

    exito, mensaje, desc_saldo, desc_fondo = extraer_dinero(admin_id, monto)
    if exito:
        admin_nombre = obtener_username(admin_id)
        registrar_movimiento_banco(
            tipo="extraccion",
            origen_id=admin_id,
            origen_nombre=admin_nombre,
            destino_id=None,
            destino_nombre=None,
            monto=monto,
            detalle=f"Extracción de {admin_nombre}",
            descuento_saldo=desc_saldo,
            descuento_fondo=desc_fondo
        )
        await query.edit_message_text(
            f"✅ Extracción exitosa.\n\n"
            f"👤 Admin: @{admin_nombre}\n"
            f"💰 Monto: {monto:,} fichas\n"
            f"💵 Descontado del saldo: {desc_saldo:,}\n"
            f"💎 Descontado del fondo: {desc_fondo:,}\n\n"
            f"Total disponible actual: {obtener_total_disponible_admin(admin_id):,} fichas.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]])
        )
    else:
        await query.edit_message_text(f"❌ Error: {mensaje}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")]]))

    context.user_data.pop('extraer_monto', None)
    return ConversationHandler.END

# ========== HISTORIAL ==========
async def historial_banco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    pagina = context.user_data.get('historial_banco_pagina', 0)
    items_por_pagina = 10
    movimientos, total = obtener_historial_banco(limite=items_por_pagina, offset=pagina * items_por_pagina)
    total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
    if pagina < 0: pagina = 0
    if pagina >= total_paginas: pagina = total_paginas - 1

    mensaje = f"📜 <b>HISTORIAL DEL BANCO</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
    if not movimientos:
        mensaje += "📭 No hay movimientos registrados."
    else:
        for mov in movimientos:
            fecha = mov.get("fecha", "")
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d %H:%M:%S")
                fecha_formateada = dt.strftime("%d/%m/%Y %H:%M")
            except:
                fecha_formateada = fecha

            tipo = mov.get("tipo", "")
            monto = mov.get("monto", 0)
            detalle = mov.get("detalle", "")

            if tipo == "fondo":
                origen = mov.get("origen_nombre", "?")
                destino = mov.get("destino_nombre", "?")
                mensaje += f"💰 <b>Fondo</b> {fecha_formateada}\n   {origen} → {destino}\n   {monto:,} fichas\n   {detalle}\n\n"
            elif tipo == "transferencia":
                origen = mov.get("origen_nombre", "?")
                destino = mov.get("destino_nombre", "?")
                desc_saldo = mov.get("descuento_saldo", 0)
                desc_fondo = mov.get("descuento_fondo", 0)
                mensaje += f"🔄 <b>Transferencia</b> {fecha_formateada}\n   {origen} → {destino}\n   {monto:,} fichas (Saldo: {desc_saldo:,}, Fondo: {desc_fondo:,})\n\n"
            elif tipo == "extraccion":
                origen = mov.get("origen_nombre", "?")
                desc_saldo = mov.get("descuento_saldo", 0)
                desc_fondo = mov.get("descuento_fondo", 0)
                mensaje += f"🏧 <b>Extracción</b> {fecha_formateada}\n   {origen}\n   {monto:,} fichas (Saldo: {desc_saldo:,}, Fondo: {desc_fondo:,})\n\n"
            elif tipo == "compra":
                origen = mov.get("origen_nombre", "?")
                destino = mov.get("destino_nombre", "?")
                mensaje += f"💰 <b>Compra</b> {fecha_formateada}\n   {origen} → {destino}\n   {monto:,} fichas\n   {detalle}\n\n"
            elif tipo == "retiro":
                origen = mov.get("origen_nombre", "?")
                destino = mov.get("destino_nombre", "?")
                desc_saldo = mov.get("descuento_saldo", 0)
                desc_fondo = mov.get("descuento_fondo", 0)
                mensaje += f"🏧 <b>Retiro</b> {fecha_formateada}\n   {origen} → {destino}\n   {monto:,} fichas (Saldo: {desc_saldo:,}, Fondo: {desc_fondo:,})\n\n"

    teclado = []
    nav = []
    if pagina > 0:
        nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"banco_historial_page:{pagina-1}"))
    if pagina < total_paginas - 1:
        nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"banco_historial_page:{pagina+1}"))
    if nav:
        teclado.append(nav)
    teclado.append([InlineKeyboardButton("🔙 Volver al banco", callback_data="admin_banco")])

    context.user_data['historial_banco_pagina'] = pagina
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

async def historial_pagina(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    pagina = int(query.data.split(":")[1])
    context.user_data['historial_banco_pagina'] = pagina
    await historial_banco(update, context)

# ========== CONVERSATION HANDLER ==========
def get_banco_handler():
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(menu_banco, pattern="^admin_banco$"),
            CallbackQueryHandler(agregar_fondo_inicio, pattern="^banco_agregar_fondo$"),
            CallbackQueryHandler(transferir_inicio, pattern="^banco_transferir$"),
            CallbackQueryHandler(extraer_inicio, pattern="^banco_extraer$"),
            CallbackQueryHandler(historial_banco, pattern="^banco_historial$"),
            CallbackQueryHandler(historial_pagina, pattern="^banco_historial_page:"),
            CallbackQueryHandler(agregar_fondo_select, pattern="^banco_agregar_fondo_select_"),
            CallbackQueryHandler(transferir_select, pattern="^banco_transferir_select_"),
            CallbackQueryHandler(agregar_fondo_confirmar, pattern="^banco_agregar_fondo_confirmar$"),
            CallbackQueryHandler(transferir_confirmar, pattern="^banco_transferir_confirmar$"),
            CallbackQueryHandler(extraer_confirmar, pattern="^banco_extraer_confirmar$"),
        ],
        states={
            AGREGAR_FONDO_SELECCIONAR: [
                CallbackQueryHandler(agregar_fondo_select, pattern="^banco_agregar_fondo_select_"),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            AGREGAR_FONDO_INGRESAR_MONTO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, agregar_fondo_monto),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            AGREGAR_FONDO_CONFIRMAR: [
                CallbackQueryHandler(agregar_fondo_confirmar, pattern="^banco_agregar_fondo_confirmar$"),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            TRANSFERIR_SELECCIONAR: [
                CallbackQueryHandler(transferir_select, pattern="^banco_transferir_select_"),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            TRANSFERIR_INGRESAR_MONTO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, transferir_monto),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            TRANSFERIR_CONFIRMAR: [
                CallbackQueryHandler(transferir_confirmar, pattern="^banco_transferir_confirmar$"),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            EXTRAER_INGRESAR_MONTO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, extraer_monto),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
            EXTRAER_CONFIRMAR: [
                CallbackQueryHandler(extraer_confirmar, pattern="^banco_extraer_confirmar$"),
                CallbackQueryHandler(menu_banco, pattern="^admin_banco$")
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_operacion),
            CallbackQueryHandler(cancelar_operacion, pattern="^admin_banco$")
        ],
        name="banco_operaciones",
        persistent=False,
        allow_reentry=True,
        per_message=False
    )

__all__ = [
    'menu_banco',
    'get_banco_handler'
]
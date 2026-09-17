# modules/menu.py
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from database import (
    obtener_perfil, es_admin,
    obtener_total_compras_usuario, obtener_total_retiros_usuario,
    obtener_historial_usuario, obtener_solicitudes_activas_usuario
)
from modules.noticias import formatear_noticia_para_menu

# ========== VERSIÓN DEL BOT ==========
BOT_VERSION = "v1.3.0"


async def mostrar_menu_principal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    perfil = obtener_perfil(user_id)
    if not perfil:
        await update.message.reply_text("❌ No estás registrado. Usa /start para registrarte.")
        return

    nombre = perfil.get("club_nombre", "Sin nombre")
    username = perfil.get("telegram_username", "sin_username")
    telegram_id = perfil.get("telegram_id", user_id)
    rol = "Administrador" if es_admin(user_id) else "Usuario"

    total_compras = obtener_total_compras_usuario(user_id)
    total_retiros = obtener_total_retiros_usuario(user_id)

    activas = obtener_solicitudes_activas_usuario(user_id)
    compras_pendientes = sum(1 for a in activas if a.get("tipo") == "compra")
    retiros_pendientes = sum(1 for a in activas if a.get("tipo") == "retiro")

    noticia_texto = formatear_noticia_para_menu()

    mensaje = (
        f"🎰 *𝗥𝗢𝗬𝗔𝗟𝗕𝗘𝗧 — 𝗠𝗘𝗡𝗨 𝗣𝗥𝗜𝗡𝗖𝗜𝗣𝗔𝗟*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    )
    if noticia_texto:
        mensaje += f"{noticia_texto}\n"

    mensaje += (
        f"👤 *{nombre}* (@{username})  │  🆔 `{telegram_id}`\n"
        f"👑 Rol: {rol}\n"
        f"🤖 {BOT_VERSION}\n\n"
        f"💸 Tus Operaciones\n"
        f"💰 Compras: *{total_compras:,}*  │  🏦 Retiros: *{total_retiros:,}*\n"
    )
    if compras_pendientes > 0:
        mensaje += f"💷 Compras pendientes: *{compras_pendientes}*\n"
    if retiros_pendientes > 0:
        mensaje += f"💴 Retiros pendientes: *{retiros_pendientes}*\n"

    mensaje += f"\n▸ ¿Qué deseas hacer?\n"

    teclado = [
        [
            InlineKeyboardButton("💰 Comprar fichas", callback_data="menu_comprar"),
            InlineKeyboardButton("🏦 Retirar fichas", callback_data="menu_retirar")
        ],
        [InlineKeyboardButton("🎫 Tickets", callback_data="menu_tickets")],
        [InlineKeyboardButton("👤 Mi Perfil", callback_data="menu_perfil")],
    ]
    if es_admin(user_id):
        teclado.append([InlineKeyboardButton("🔧 Panel Admin", callback_data="menu_admin")])

    if update.callback_query:
        await update.callback_query.edit_message_text(
            mensaje,
            reply_markup=InlineKeyboardMarkup(teclado),
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            mensaje,
            reply_markup=InlineKeyboardMarkup(teclado),
            parse_mode="Markdown"
        )


async def callback_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(update.effective_user.id)
    perfil = obtener_perfil(user_id)
    if not perfil:
        await query.edit_message_text("❌ No estás registrado. Usa /start.")
        return

    data = query.data

    if data == "menu_comprar":
        from modules.compras import iniciar_compra
        return await iniciar_compra(update, context)
    elif data == "menu_retirar":
        from modules.retiros import iniciar_retiro
        return await iniciar_retiro(update, context)
    elif data == "menu_perfil":
        await mostrar_perfil(query, perfil)
    elif data == "menu_admin":
        from modules.admin_panel import mostrar_panel_admin
        return await mostrar_panel_admin(update, context)
    elif data == "menu_tickets":
        from modules.tickets import menu_tickets_principal
        return await menu_tickets_principal(update, context)
    elif data == "menu_volver":
        await mostrar_menu_principal(update, context)
    elif data == "perfil_operaciones":
        await mostrar_historial(query, context, user_id, pagina=0)
    elif data == "perfil_pendientes":
        await mostrar_pendientes(query, context, user_id)
    elif data == "perfil_configuracion":
        await mostrar_configuracion(query, user_id)
    # NOTA: Los casos perfil_cambiar_* y perfil_password han sido eliminados
    # porque ahora son manejados directamente por los ConversationHandlers de registro.py
    elif data.startswith("historial_pagina_"):
        pagina = int(data.split("_")[2])
        await mostrar_historial(query, context, user_id, pagina)


async def mostrar_perfil(query, perfil):
    user_id = perfil.get("telegram_id", "N/A")
    username = perfil.get("telegram_username", "sin_username")
    nombre = perfil.get("club_nombre", "Sin nombre")
    rol = "Administrador" if es_admin(user_id) else "Usuario"
    tarjeta = perfil.get("tarjeta_magnetica", "No registrada")
    telefono = perfil.get("telefono", "No registrado")
    club_gg = perfil.get("club_nombre", "No registrado")
    club_id = perfil.get("club_id", "Sin ID")
    
    # 🔐 Mostrar estado real de la contraseña
    tiene_password = perfil.get("password_retiro") is not None
    contrasena = "✅ Configurada" if tiene_password else "❌ No configurada"

    texto = (
        f"👤 *𝗠𝗜 𝗣𝗘𝗥𝗙𝗜𝗟*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🆔 {user_id}\n"
        f"📧 @{username}\n"
        f"👤 {nombre}\n"
        f"👑 Rol: {rol}\n\n"
        f"📋 *𝗗𝗔𝗧𝗢𝗦 𝗣𝗘𝗥𝗦𝗢𝗡𝗔𝗟𝗘𝗦*\n"
        f"───────────────────────────\n"
        f"💳 Tarjeta Magnética: `{tarjeta}`\n"
        f"📱 Teléfono: {telefono}\n"
        f"🎮 Club GG: {club_gg} | ID: {club_id}\n"
        f"🔐 Contraseña: {contrasena}\n\n"
        f"📋 Mis operaciones: Usa el botón abajo."
    )

    teclado = [
        [InlineKeyboardButton("📋 Ver completadas", callback_data="perfil_operaciones"),
         InlineKeyboardButton("⏳ Ver pendientes", callback_data="perfil_pendientes")],
        [InlineKeyboardButton("⚙️ Configuración", callback_data="perfil_configuracion")],
        [InlineKeyboardButton("🔙 Volver al menú principal", callback_data="menu_volver")]
    ]

    await query.edit_message_text(
        texto,
        reply_markup=InlineKeyboardMarkup(teclado),
        parse_mode="Markdown"
    )


async def mostrar_configuracion(query, user_id):
    """Submenú de configuración con campos separados"""
    perfil = obtener_perfil(user_id)
    if not perfil:
        await query.edit_message_text("❌ No estás registrado.")
        return

    tiene_password = perfil.get("password_retiro") is not None
    texto_password = "🔐 Cambiar contraseña de retiro" if tiene_password else "🔐 Establecer contraseña de retiro"

    mensaje = (
        f"⚙️ *𝗖𝗢𝗡𝗙𝗜𝗚𝗨𝗥𝗔𝗖𝗜𝗢́𝗡*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Selecciona el dato que deseas cambiar:\n"
    )
    teclado = [
        [InlineKeyboardButton("📝 Cambiar nombre", callback_data="perfil_cambiar_nombre")],
        [InlineKeyboardButton("🔢 Cambiar ID de socio", callback_data="perfil_cambiar_club_id")],
        [InlineKeyboardButton("💳 Cambiar tarjeta magnética", callback_data="perfil_cambiar_tarjeta")],
        [InlineKeyboardButton("📱 Cambiar teléfono", callback_data="perfil_cambiar_telefono")],
        [InlineKeyboardButton(texto_password, callback_data="perfil_password")],
        [InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")]
    ]
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="Markdown")


# ================== HISTORIAL (COMPLETADAS) ==================
async def mostrar_historial(query, context, user_id, pagina=0):
    ITEMS_POR_PAGINA = 7
    
    historial, total_historial = obtener_historial_usuario(user_id, limite=ITEMS_POR_PAGINA, offset=pagina * ITEMS_POR_PAGINA)
    
    total_paginas = max(1, (total_historial + ITEMS_POR_PAGINA - 1) // ITEMS_POR_PAGINA)
    if pagina < 0:
        pagina = 0
    if pagina >= total_paginas:
        pagina = total_paginas - 1

    mensaje = (
        f"📋 *𝗛𝗜𝗦𝗧𝗢𝗥𝗜𝗔𝗟 𝗖𝗢𝗠𝗣𝗟𝗘𝗧𝗔𝗗𝗢* (Página {pagina+1}/{total_paginas})\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    )

    if historial:
        for r in historial:
            emoji = "💰" if r["tipo"] == "compra" else "🏦"
            tipo_texto = "COMPRA" if r["tipo"] == "compra" else "RETIRO"
            fecha = r.get("fecha", "Fecha desconocida")
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d %H:%M:%S")
                fecha_formateada = dt.strftime("%d/%m/%Y %H:%M")
            except:
                fecha_formateada = fecha
            
            mensaje += (
                f"{emoji} *{tipo_texto}*\n"
                f"   📅 {fecha_formateada}\n"
                f"   💰 {r['monto_fichas']:,} fichas\n"
                f"   👑 Admin: @{obtener_username(r.get('admin_id'))}\n"
                f"   🆔 `{r['id'][:12]}...`\n"
                f"───────────────────────────\n"
            )
    else:
        mensaje += "📭 No hay operaciones completadas.\n"

    teclado = []
    nav = []
    if pagina > 0:
        nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"historial_pagina_{pagina-1}"))
    if pagina < total_paginas - 1:
        nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"historial_pagina_{pagina+1}"))
    if nav:
        teclado.append(nav)
    
    teclado.append([InlineKeyboardButton("⏳ Ver pendientes", callback_data="perfil_pendientes")])
    teclado.append([InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")])
    
    await query.edit_message_text(
        mensaje,
        reply_markup=InlineKeyboardMarkup(teclado),
        parse_mode="Markdown"
    )


# ================== PENDIENTES (ACTIVAS) ==================
async def mostrar_pendientes(query, context, user_id):
    activas = obtener_solicitudes_activas_usuario(user_id)
    
    mensaje = (
        f"⏳ *𝗢𝗣𝗘𝗥𝗔𝗖𝗜𝗢𝗡𝗘𝗦 𝗣𝗘𝗡𝗗𝗜𝗘𝗡𝗧𝗘𝗦*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    )
    
    teclado_acciones = []

    if not activas:
        mensaje += "📭 No tienes operaciones pendientes en este momento.\n"
    else:
        for a in activas:
            emoji_tipo = "💰" if a["tipo"] == "compra" else "🏦"
            tipo_texto = "COMPRA" if a["tipo"] == "compra" else "RETIRO"
            estado = a["estado"]
            emoji_estado = {
                "pendiente": "🟡",
                "en_proceso": "🟠",
                "esperando_foto": "🟣",
                "foto_enviada": "🔵"
            }.get(estado, "⚪")
            mensaje += f"{emoji_tipo} *{tipo_texto}* {emoji_estado} *{estado.replace('_', ' ').upper()}*\n"
            mensaje += f"   🆔 `{a['id'][:12]}...`\n"
            mensaje += f"   💰 {a['monto_fichas']:,} fichas\n"
            fecha = a.get("fecha", "")
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d %H:%M:%S")
                fecha_formateada = dt.strftime("%d/%m/%Y %H:%M")
            except:
                fecha_formateada = fecha
            mensaje += f"   📅 {fecha_formateada}\n"
            
            if estado == "esperando_foto":
                callback_data = f"compras_enviar_foto_{a['id']}" if a["tipo"] == "compra" else f"retiros_enviar_foto_{a['id']}"
                teclado_acciones.append([
                    InlineKeyboardButton(f"📸 Enviar foto ({tipo_texto})", callback_data=callback_data)
                ])
            elif estado == "pendiente":
                mensaje += "   ⏳ Esperando que un admin tome tu solicitud.\n"
            elif estado == "foto_enviada":
                mensaje += "   ✅ Foto enviada, esperando confirmación del admin.\n"
            elif estado == "en_proceso":
                mensaje += "   🔄 Solicitud en proceso.\n"
            mensaje += "───────────────────────────\n"
        mensaje += "\n"

    teclado_final = []
    if teclado_acciones:
        teclado_final.extend(teclado_acciones)
    
    teclado_final.append([InlineKeyboardButton("✅ Ver completadas", callback_data="perfil_operaciones")])
    teclado_final.append([InlineKeyboardButton("🔙 Volver al perfil", callback_data="menu_perfil")])
    
    await query.edit_message_text(
        mensaje,
        reply_markup=InlineKeyboardMarkup(teclado_final),
        parse_mode="Markdown"
    )


def obtener_username(user_id, perfil=None):
    from database import obtener_perfil
    if not perfil:
        perfil = obtener_perfil(str(user_id))
    return perfil.get("telegram_username", f"Usuario_{user_id}") if perfil else f"Usuario_{user_id}"
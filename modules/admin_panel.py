# modules/admin_panel.py
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, filters, CallbackQueryHandler
)

from database import (
    obtener_perfil, guardar_perfil,
    obtener_solicitudes_pendientes, obtener_solicitud_por_id,
    actualizar_solicitud,
    es_admin, obtener_admins, agregar_admin, eliminar_admin,
    obtener_total_disponible_admin,
    obtener_solicitudes_cambio_pendientes,
    obtener_solicitud_cambio_por_id,
    actualizar_solicitud_cambio,
    obtener_todos_usuarios,
    eliminar_perfil,
    eliminar_solicitudes_usuario,
    cargar_historial_compras,
    cargar_historial_retiros
)
from modules import retiros, compras, banco

logger = logging.getLogger(__name__)

# ========== ESTADOS PARA CONFIGURACIÓN ==========
CONFIG_TARJETA = 200
CONFIG_TELEFONO = 201

# ========== ESTADO PARA AGREGAR ADMIN POR ID ==========
ESPERANDO_ID_ADMIN = 210

# ========== AUXILIARES ==========
def obtener_username(user_id, perfil=None):
    if not perfil:
        perfil = obtener_perfil(user_id)
    return perfil.get("telegram_username", f"Usuario_{user_id}") if perfil else f"Usuario_{user_id}"

async def cancelar_config_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: vuelve al panel principal."""
    query = update.callback_query
    if query:
        await query.answer()
    # Delegar en mostrar_panel_admin (maneja tanto query como mensaje)
    await mostrar_panel_admin(update, context)
    return ConversationHandler.END

async def volver_admin_config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fallback: vuelve al panel principal."""
    await mostrar_panel_admin(update, context)
    return ConversationHandler.END

# ========== PANEL PRINCIPAL ==========
async def mostrar_panel_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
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
            await edit_func("❌ No tienes permisos.")
            return

        perfil = obtener_perfil(user_id)
        if not perfil:
            await edit_func("❌ No estás registrado. Usa /start.")
            return

        tarjeta = perfil.get("tarjeta_magnetica", "No registrada")
        telefono = perfil.get("telefono", "No registrado")
        datos_completos = tarjeta != "No registrada" and telefono != "No registrado"

        pendientes_compra = obtener_solicitudes_pendientes()
        total_pendientes_compra = len(pendientes_compra)
        pendientes_retiro = retiros.obtener_solicitudes_retiro_pendientes()
        total_pendientes_retiro = len(pendientes_retiro)

        saldo_total = obtener_total_disponible_admin(user_id)

        mensaje = (
            f"🔧 <b>PANEL DE ADMINISTRACIÓN</b>\n"
            f"═══════════════════════════════\n\n"
            f"👤 Admin: {perfil.get('club_nombre', 'Admin')} (@{obtener_username(user_id, perfil)})\n"
            f"💵 Saldo banco: <b>{saldo_total:,}</b> fichas\n"
            f"📊 Compras pendientes: <b>{total_pendientes_compra}</b>\n"
            f"📤 Retiros pendientes: <b>{total_pendientes_retiro}</b>\n"
            f"💳 Datos de pago: {'✅ Completos' if datos_completos else '❌ Incompletos'}\n\n"
            f"📌 Selecciona una opción:"
        )

        teclado = [
            [
                InlineKeyboardButton("⏳ Pendientes", callback_data="admin_pendientes"),
                InlineKeyboardButton("📜 Historial", callback_data="admin_historial_general")
            ],
            [InlineKeyboardButton("🏦 Banco", callback_data="admin_banco")],
            [InlineKeyboardButton("🔄 Solicitudes de cambio", callback_data="admin_cambios")],
            [
                InlineKeyboardButton("🎫 Tickets", callback_data="admin_tickets"),
                InlineKeyboardButton("📢 Noticias", callback_data="noticia_menu")
            ],
            [InlineKeyboardButton("👑 Gestionar usuarios", callback_data="admin_gestionar_usuarios")],
        ]
        if not datos_completos:
            teclado.append([InlineKeyboardButton("⚠️ CONFIGURAR MIS DATOS (obligatorio)", callback_data="admin_configurar_datos")])
        else:
            teclado.append([InlineKeyboardButton("⚙️ Configurar mis datos", callback_data="admin_configurar_datos")])
        teclado.append([InlineKeyboardButton("🔙 Volver al menú principal", callback_data="menu_volver")])

        if query:
            try:
                await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")
            except TelegramError as e:
                if "Message is not modified" not in str(e):
                    raise e
        else:
            await update.message.reply_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

    except Exception as e:
        logger.error(f"❌ Error en mostrar_panel_admin: {e}")
        if update.callback_query:
            try:
                await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")
            except Exception:
                pass

# ========== GESTIÓN DE USUARIOS ==========
async def gestionar_usuarios(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    usuarios = obtener_todos_usuarios()
    if not usuarios:
        mensaje = "📭 No hay usuarios registrados."
        keyboard = [[InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")]]
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    pagina = context.user_data.get('admin_usuarios_pagina', 0)
    items_por_pagina = 5
    total = len(usuarios)
    total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
    if pagina < 0: pagina = 0
    if pagina >= total_paginas: pagina = total_paginas - 1
    inicio = pagina * items_por_pagina
    fin = min(inicio + items_por_pagina, total)

    admins = obtener_admins()

    mensaje = f"👑 <b>GESTIONAR USUARIOS</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
    teclado = []

    for i, perfil in enumerate(usuarios[inicio:fin], start=inicio+1):
        user_id = perfil.get("telegram_id", "N/A")
        username = perfil.get("telegram_username", "sin_username")
        nombre_club = perfil.get("club_nombre", "Sin nombre")
        club_id = perfil.get("club_id", "N/A")
        tarjeta = perfil.get("tarjeta_magnetica", "No registrada")
        telefono = perfil.get("telefono", "No registrado")
        es_administrador = str(user_id) in admins

        rol_texto = "Administrador" if es_administrador else "Usuario"
        mensaje += (
            f"{i}. {nombre_club} (@{username}) [ID: <code>{user_id}</code>]\n"
            f"   📛 {nombre_club} | 🆔 Club: {club_id}\n"
            f"   👑 Rol: {rol_texto}\n"
            f"   💳 Tarjeta: {tarjeta}\n"
            f"   📱 Teléfono: {telefono}\n\n"
        )

    nav = []
    if pagina > 0:
        nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_usuarios_page:{pagina-1}"))
    if pagina < total_paginas - 1:
        nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_usuarios_page:{pagina+1}"))
    if nav:
        teclado.append(nav)

    teclado.append([
        InlineKeyboardButton("➕ Agregar administrador", callback_data="admin_agregar_list"),
        InlineKeyboardButton("❌ Eliminar/Quitar admin", callback_data="admin_eliminar_list")
    ])
    teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])

    context.user_data['admin_usuarios_pagina'] = pagina
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

async def admin_usuarios_pagina(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    pagina = int(query.data.split(":")[1])
    context.user_data['admin_usuarios_pagina'] = pagina
    await gestionar_usuarios(update, context)

# ========== SUBMENÚ: AGREGAR ADMINISTRADOR ==========
async def admin_agregar_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    todos = obtener_todos_usuarios()
    admins = obtener_admins()
    usuarios = [u for u in todos if str(u.get("telegram_id")) not in admins]

    if not usuarios:
        mensaje = "📭 No hay usuarios disponibles para agregar como administradores."
        keyboard = [[InlineKeyboardButton("🔙 Volver a gestión de usuarios", callback_data="admin_gestionar_usuarios")]]
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    pagina = context.user_data.get('admin_agregar_pagina', 0)
    items_por_pagina = 5
    total = len(usuarios)
    total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
    if pagina < 0: pagina = 0
    if pagina >= total_paginas: pagina = total_paginas - 1
    inicio = pagina * items_por_pagina
    fin = min(inicio + items_por_pagina, total)

    mensaje = f"➕ <b>AGREGAR ADMINISTRADOR</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
    teclado = []

    for i, perfil in enumerate(usuarios[inicio:fin], start=inicio+1):
        user_id = perfil.get("telegram_id")
        username = perfil.get("telegram_username", "sin_username")
        nombre = perfil.get("club_nombre", "Sin nombre")
        mensaje += f"{i}. {nombre} (@{username}) [ID: <code>{user_id}</code>]\n"
        teclado.append([InlineKeyboardButton(f"➕ Agregar a {username}", callback_data=f"admin_agregar_admin_{user_id}")])

    nav = []
    if pagina > 0:
        nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_agregar_page:{pagina-1}"))
    if pagina < total_paginas - 1:
        nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_agregar_page:{pagina+1}"))
    if nav:
        teclado.append(nav)

    teclado.append([InlineKeyboardButton("➕ Agregar por ID", callback_data="admin_agregar_por_id")])
    teclado.append([InlineKeyboardButton("🔙 Volver a gestión de usuarios", callback_data="admin_gestionar_usuarios")])

    context.user_data['admin_agregar_pagina'] = pagina
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

async def admin_agregar_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    pagina = int(query.data.split(":")[1])
    context.user_data['admin_agregar_pagina'] = pagina
    await admin_agregar_list(update, context)

# ========== AGREGAR ADMIN POR ID (ahora es entry point de un ConversationHandler) ==========
async def admin_agregar_por_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inicia el flujo de agregar admin por ID. Ahora es entry point de un ConversationHandler."""
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return ConversationHandler.END

    texto = (
        "➕ <b>AGREGAR ADMINISTRADOR POR ID</b>\n\n"
        "Escribe el <b>ID de Telegram</b> del usuario que deseas agregar.\n"
        "El usuario debe estar registrado en el bot.\n\n"
        "Escribe el ID o /cancelar para cancelar."
    )
    await query.edit_message_text(
        texto,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancelar", callback_data="admin_agregar_list")]])
    )
    return ESPERANDO_ID_ADMIN

async def recibir_id_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe el ID por mensaje. Ya no depende de esperando_admin_id."""
    user_id = str(update.effective_user.id)
    if not es_admin(user_id):
        await update.message.reply_text("❌ No tienes permisos.")
        return ConversationHandler.END

    nuevo_id = update.message.text.strip()
    if not nuevo_id.isdigit():
        await update.message.reply_text("❌ El ID debe ser un número. Inténtalo de nuevo o /cancelar.")
        return ESPERANDO_ID_ADMIN

    perfil = obtener_perfil(nuevo_id)
    if not perfil:
        await update.message.reply_text("❌ Ese usuario no está registrado en el bot. Debe usar /start primero.")
        return ESPERANDO_ID_ADMIN

    if agregar_admin(nuevo_id):
        await update.message.reply_text(
            f"✅ Administrador agregado con éxito.\nID: <code>{nuevo_id}</code>",
            parse_mode="HTML"
        )
        try:
            await context.bot.send_message(
                chat_id=int(nuevo_id),
                text=f"👑 Has sido nombrado administrador por @{obtener_username(user_id)}."
            )
        except Exception as e:
            logger.error(f"Error notificando al usuario {nuevo_id}: {e}")
    else:
        await update.message.reply_text(f"⚠️ El usuario {nuevo_id} ya es administrador.")

    await update.message.reply_text(
        "Usa el botón para volver a la lista de agregar administradores.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("➕ Agregar administrador", callback_data="admin_agregar_list")]])
    )
    return ConversationHandler.END

async def admin_agregar_admin_directo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    user_id = query.data.replace("admin_agregar_admin_", "")
    perfil = obtener_perfil(user_id)
    if not perfil:
        await query.edit_message_text("❌ Ese usuario no está registrado.")
        return

    if agregar_admin(user_id):
        try:
            await context.bot.send_message(
                chat_id=int(user_id),
                text=f"👑 Has sido nombrado administrador por @{obtener_username(admin_id)}."
            )
        except Exception as e:
            logger.error(f"Error notificando al usuario {user_id}: {e}")

        await query.edit_message_text(
            f"✅ Administrador {user_id} agregado correctamente.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="admin_agregar_list")]])
        )
    else:
        await query.edit_message_text("❌ El usuario ya es administrador.")

# ========== SUBMENÚ: ELIMINAR / QUITAR ADMINISTRADOR ==========
async def admin_eliminar_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    todos = obtener_todos_usuarios()
    if not todos:
        mensaje = "📭 No hay usuarios registrados."
        keyboard = [[InlineKeyboardButton("🔙 Volver a gestión de usuarios", callback_data="admin_gestionar_usuarios")]]
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    pagina = context.user_data.get('admin_eliminar_pagina', 0)
    items_por_pagina = 5
    total = len(todos)
    total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
    if pagina < 0: pagina = 0
    if pagina >= total_paginas: pagina = total_paginas - 1
    inicio = pagina * items_por_pagina
    fin = min(inicio + items_por_pagina, total)

    admins = obtener_admins()
    mensaje = f"❌ <b>ELIMINAR USUARIO / QUITAR ADMINISTRADOR</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
    teclado = []

    for i, perfil in enumerate(todos[inicio:fin], start=inicio+1):
        user_id = perfil.get("telegram_id")
        username = perfil.get("telegram_username", "sin_username")
        nombre = perfil.get("club_nombre", "Sin nombre")
        es_administrador = str(user_id) in admins

        mensaje += f"{i}. {nombre} (@{username}) [ID: <code>{user_id}</code>] - Rol: {'Administrador' if es_administrador else 'Usuario'}\n"

        if es_administrador:
            if len(admins) > 1 and str(user_id) != admin_id:
                teclado.append([InlineKeyboardButton(f"❌ Admin a {username}", callback_data=f"admin_quitar_admin_{user_id}")])
            else:
                mensaje += "   (No se puede quitar al único administrador o a ti mismo)\n"
        else:
            if str(user_id) != admin_id:
                teclado.append([InlineKeyboardButton(f"❌ Eliminar {username}", callback_data=f"admin_eliminar_usuario_{user_id}")])
            else:
                mensaje += "   (No puedes eliminarte a ti mismo)\n"
        mensaje += "\n"

    nav = []
    if pagina > 0:
        nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_eliminar_page:{pagina-1}"))
    if pagina < total_paginas - 1:
        nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_eliminar_page:{pagina+1}"))
    if nav:
        teclado.append(nav)

    teclado.append([InlineKeyboardButton("🔙 Volver a gestión de usuarios", callback_data="admin_gestionar_usuarios")])

    context.user_data['admin_eliminar_pagina'] = pagina
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

async def admin_eliminar_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    pagina = int(query.data.split(":")[1])
    context.user_data['admin_eliminar_pagina'] = pagina
    await admin_eliminar_list(update, context)

# ========== QUITAR ADMINISTRADOR ==========
async def admin_quitar_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    user_id = query.data.replace("admin_quitar_admin_", "")
    admins = obtener_admins()
    if user_id not in admins:
        await query.edit_message_text("❌ Ese usuario no es administrador.")
        return
    if len(admins) <= 1:
        await query.edit_message_text("❌ No puedes quitar al único administrador.")
        return
    if user_id == admin_id:
        await query.edit_message_text("❌ No puedes quitarte a ti mismo el rol de administrador.")
        return

    eliminar_admin(user_id)

    try:
        await context.bot.send_message(
            chat_id=int(user_id),
            text=f"👑 Has sido removido del cargo de administrador por @{obtener_username(admin_id)}."
        )
    except Exception as e:
        logger.error(f"Error notificando al usuario {user_id}: {e}")

    await query.edit_message_text(
        f"✅ Administrador {user_id} removido correctamente.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="admin_eliminar_list")]])
    )

# ========== ELIMINAR USUARIO ==========
async def admin_eliminar_usuario(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    user_id = query.data.replace("admin_eliminar_usuario_", "")
    if user_id == admin_id:
        await query.answer("❌ No puedes eliminarte a ti mismo.", show_alert=True)
        return

    # 🛡️ Bloqueo: no eliminar si es el único admin
    admins = obtener_admins()
    if es_admin(user_id) and len(admins) <= 1:
        await query.answer("❌ No puedes eliminar al único administrador.", show_alert=True)
        return

    perfil = obtener_perfil(user_id)
    if not perfil:
        await query.edit_message_text("❌ Usuario no encontrado.")
        return

    nombre = perfil.get("club_nombre", "Usuario")
    username = perfil.get("telegram_username", "sin_username")

    mensaje = (
        f"⚠️ <b>¿Eliminar usuario?</b>\n\n"
        f"Usuario: {nombre} (@{username})\n"
        f"ID: <code>{user_id}</code>\n\n"
        f"Esta acción eliminará el perfil y todas sus solicitudes.\n"
        f"¿Estás seguro?"
    )
    keyboard = [
        [
            InlineKeyboardButton("✅ Sí, eliminar", callback_data=f"admin_confirmar_eliminar_{user_id}"),
            InlineKeyboardButton("❌ Cancelar", callback_data="admin_eliminar_list")
        ]
    ]
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

async def admin_confirmar_eliminar_usuario(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    user_id = query.data.replace("admin_confirmar_eliminar_", "")
    if user_id == admin_id:
        await query.edit_message_text("❌ No puedes eliminarte a ti mismo.")
        return

    # 🛡️ Bloqueo defensivo: no eliminar si es el único admin
    admins = obtener_admins()
    if es_admin(user_id) and len(admins) <= 1:
        await query.edit_message_text(
            "❌ No puedes eliminar al único administrador.\n"
            "Añade otro administrador antes de eliminar a este.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="admin_eliminar_list")]])
        )
        return

    eliminar_solicitudes_usuario(user_id)
    if eliminar_perfil(user_id):
        # Eliminar rol de admin si lo tenía (ya validado arriba que no es el único)
        if es_admin(user_id):
            eliminar_admin(user_id)

        await query.edit_message_text(
            f"✅ Usuario {user_id} eliminado correctamente.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="admin_eliminar_list")]])
        )
    else:
        await query.edit_message_text("❌ No se pudo eliminar el usuario.")

# ========== SUB-VISTA: PENDIENTES (con toggle) ==========
async def admin_pendientes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(query.from_user.id)

    if not es_admin(user_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    tab = context.user_data.get('pendientes_tab', 'compras')
    keyboard = [
        [
            InlineKeyboardButton(
                "💰 COMPRAS" if tab == 'compras' else " COMPRAS",
                callback_data="admin_pendientes_tab_compras"
            ),
            InlineKeyboardButton(
                "🏦 RETIROS" if tab == 'retiros' else " RETIROS",
                callback_data="admin_pendientes_tab_retiros"
            )
        ]
    ]

    if tab == 'compras':
        await ver_solicitudes_pendientes(update, context, keyboard=keyboard)
    else:
        await ver_retiros_pendientes(update, context, keyboard=keyboard)

async def admin_pendientes_tab(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tab = query.data.replace("admin_pendientes_tab_", "")
    current_tab = context.user_data.get('pendientes_tab', 'compras')
    if tab == current_tab:
        await query.answer("Ya estás en esta pestaña")
        return
    context.user_data['pendientes_tab'] = tab
    await admin_pendientes(update, context)

# ========== LISTADO DE COMPRAS PENDIENTES ==========
async def ver_solicitudes_pendientes(update: Update, context: ContextTypes.DEFAULT_TYPE, keyboard=None):
    try:
        query = update.callback_query
        user_id = str(query.from_user.id)

        if not es_admin(user_id):
            await query.edit_message_text("❌ No tienes permisos.")
            return

        pendientes = obtener_solicitudes_pendientes()
        if not pendientes:
            mensaje = "📭 No hay compras pendientes."
            teclado = keyboard if keyboard else []
            teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
            await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado))
            return

        pagina = context.user_data.get('admin_pagina', 0)
        total = len(pendientes)
        items_por_pagina = 5
        total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
        if pagina < 0: pagina = 0
        if pagina >= total_paginas: pagina = total_paginas - 1
        inicio = pagina * items_por_pagina
        fin = min(inicio + items_por_pagina, total)

        mensaje = f"📋 <b>COMPRAS PENDIENTES</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
        teclado = keyboard if keyboard else []
        for s in pendientes[inicio:fin]:
            estado = s.get("estado")
            emoji = {"pendiente": "🟡", "en_proceso": "🟠", "esperando_foto": "🟣", "foto_enviada": "🔵"}.get(estado, "⚪")
            usuario_nombre = s.get("usuario_nombre", "Socio")
            monto = s.get("monto_fichas", 0)
            mensaje += f"{emoji} <b>ID:</b> <code>{s.get('id')[:10]}...</code>\n   👤 {usuario_nombre}\n   💰 {monto:,} fichas\n   📊 Estado: <b>{estado.replace('_', ' ').upper()}</b>\n"
            if estado == "pendiente":
                teclado.append([InlineKeyboardButton(f"📥 Tomar compra de {usuario_nombre}", callback_data=f"admin_tomar_{s.get('id')}")])
            elif estado in ["en_proceso", "esperando_foto", "foto_enviada"]:
                teclado.append([InlineKeyboardButton(f"👀 Ver detalle", callback_data=f"admin_detalle_{s.get('id')}")])
            mensaje += "\n"

        nav = []
        if pagina > 0:
            nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_pagina_{pagina-1}"))
        if pagina < total_paginas - 1:
            nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_pagina_{pagina+1}"))
        if nav:
            teclado.append(nav)

        teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
        context.user_data['admin_pagina'] = pagina
        try:
            await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")
        except TelegramError as e:
            if "Message is not modified" not in str(e):
                raise e

    except Exception as e:
        logger.error(f"❌ Error en ver_solicitudes_pendientes: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== LISTADO DE RETIROS PENDIENTES ==========
async def ver_retiros_pendientes(update: Update, context: ContextTypes.DEFAULT_TYPE, keyboard=None):
    try:
        query = update.callback_query
        user_id = str(query.from_user.id)

        if not es_admin(user_id):
            await query.edit_message_text("❌ No tienes permisos.")
            return

        pendientes = retiros.obtener_solicitudes_retiro_pendientes()
        if not pendientes:
            mensaje = "📭 No hay retiros pendientes."
            teclado = keyboard if keyboard else []
            teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
            await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado))
            return

        pagina = context.user_data.get('admin_retiro_pagina', 0)
        total = len(pendientes)
        items_por_pagina = 5
        total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
        if pagina < 0: pagina = 0
        if pagina >= total_paginas: pagina = total_paginas - 1
        inicio = pagina * items_por_pagina
        fin = min(inicio + items_por_pagina, total)

        mensaje = f"📤 <b>RETIROS PENDIENTES</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
        teclado = keyboard if keyboard else []
        for s in pendientes[inicio:fin]:
            estado = s.get("estado")
            emoji = "🟡" if estado == "pendiente" else "⚪"
            usuario_nombre = s.get("usuario_nombre", "Socio")
            monto = s.get("monto_fichas", 0)
            mensaje += f"{emoji} <b>ID:</b> <code>{s.get('id')[:10]}...</code>\n   👤 {usuario_nombre}\n   💰 {monto:,} fichas\n   📊 Estado: <b>{estado.replace('_', ' ').upper()}</b>\n"
            teclado.append([InlineKeyboardButton(f"👀 Ver detalle", callback_data=f"admin_retiro_detalle_{s.get('id')}")])
            mensaje += "\n"

        nav = []
        if pagina > 0:
            nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_retiro_page:{pagina-1}"))
        if pagina < total_paginas - 1:
            nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_retiro_page:{pagina+1}"))
        if nav:
            teclado.append(nav)

        teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
        context.user_data['admin_retiro_pagina'] = pagina
        try:
            await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")
        except TelegramError as e:
            if "Message is not modified" not in str(e):
                raise e

    except Exception as e:
        logger.error(f"❌ Error en ver_retiros_pendientes: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== DETALLE DE RETIRO ==========
async def admin_retiro_detalle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        query = update.callback_query
        await query.answer()
        admin_id = str(query.from_user.id)

        if not es_admin(admin_id):
            await query.answer("❌ No tienes permisos.", show_alert=True)
            return

        solicitud_id = query.data.replace("admin_retiro_detalle_", "")
        solicitud = retiros.obtener_solicitud_retiro_por_id(solicitud_id)
        if not solicitud:
            await query.edit_message_text("❌ Solicitud no encontrada.")
            return

        if solicitud.get("estado") != "pendiente":
            await query.edit_message_text(f"❌ Esta solicitud ya fue procesada (estado: {solicitud.get('estado')}).")
            return

        usuario_id = solicitud.get("usuario_id")
        monto = solicitud.get("monto_fichas", 0)
        tarjeta = solicitud.get("tarjeta_usuario", "No registrada")
        telefono = solicitud.get("telefono_usuario", "No registrado")
        fecha = solicitud.get("fecha_solicitud", "")
        try:
            dt = datetime.strptime(fecha, "%Y-%m-%d %H:%M:%S")
            fecha_formateada = dt.strftime("%d/%m/%Y %H:%M")
        except:
            fecha_formateada = fecha

        mensaje = (
            f"📤 <b>DETALLE DE RETIRO</b>\n"
            f"═══════════════════════════════\n\n"
            f"🆔 ID: <code>{solicitud_id}</code>\n"
            f"👤 Usuario: @{obtener_username(usuario_id)}\n"
            f"📛 Nombre: {solicitud.get('usuario_nombre', 'Socio')}\n"
            f"💰 Monto: <b>{monto:,}</b> fichas\n"
            f"💳 Tarjeta: <code>{tarjeta}</code>\n"
            f"📱 Teléfono: {telefono}\n"
            f"📅 Fecha: {fecha_formateada}\n"
            f"📊 Estado: <b>PENDIENTE</b>\n\n"
            f"Acciones disponibles:"
        )

        keyboard = [
            [
                InlineKeyboardButton("✅ CONFIRMAR RETIRO", callback_data=f"retiros_confirmar_{solicitud_id}"),
                InlineKeyboardButton("❌ CANCELAR RETIRO", callback_data=f"retiros_cancelar_{solicitud_id}")
            ],
            [InlineKeyboardButton("🔙 Volver a pendientes", callback_data="admin_pendientes")]
        ]

        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

    except Exception as e:
        logger.error(f"❌ Error en admin_retiro_detalle: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== SUB-VISTA: HISTORIAL (con toggle) ==========
async def admin_historial_general(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(query.from_user.id)

    if not es_admin(user_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    tab = context.user_data.get('historial_tab', 'compras')
    keyboard = [
        [
            InlineKeyboardButton(
                "💰 COMPRAS" if tab == 'compras' else " COMPRAS",
                callback_data="admin_historial_tab_compras"
            ),
            InlineKeyboardButton(
                "🏦 RETIROS" if tab == 'retiros' else " RETIROS",
                callback_data="admin_historial_tab_retiros"
            )
        ]
    ]

    if tab == 'compras':
        await ver_historial_compras(update, context, keyboard=keyboard)
    else:
        await ver_historial_retiros(update, context, keyboard=keyboard)

async def admin_historial_tab(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tab = query.data.replace("admin_historial_tab_", "")
    current_tab = context.user_data.get('historial_tab', 'compras')
    if tab == current_tab:
        await query.answer("Ya estás en esta pestaña")
        return
    context.user_data['historial_tab'] = tab
    await admin_historial_general(update, context)

# ========== VER HISTORIAL DE COMPRAS ==========
async def ver_historial_compras(update: Update, context: ContextTypes.DEFAULT_TYPE, keyboard=None):
    try:
        query = update.callback_query
        user_id = str(query.from_user.id)

        if not es_admin(user_id):
            await query.edit_message_text("❌ No tienes permisos.")
            return

        historial = cargar_historial_compras()
        registros = historial.get("registros", [])
        registros.sort(key=lambda x: x.get("fecha_confirmacion", ""), reverse=True)

        if not registros:
            mensaje = "📭 No hay compras completadas en el historial."
            teclado = keyboard if keyboard else []
            teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
            await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado))
            return

        pagina = context.user_data.get('historial_pagina', 0)
        total = len(registros)
        items_por_pagina = 7
        total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
        if pagina < 0: pagina = 0
        if pagina >= total_paginas: pagina = total_paginas - 1
        inicio = pagina * items_por_pagina
        fin = min(inicio + items_por_pagina, total)

        mensaje = f"📜 <b>HISTORIAL DE COMPRAS</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
        teclado = keyboard if keyboard else []

        for r in registros[inicio:fin]:
            usuario_nombre = r.get("usuario_nombre", "Socio")
            usuario_username = r.get("usuario_username", "sin_username")
            admin_nombre = r.get("admin_nombre", "Admin")
            admin_id = r.get("admin_id", "?")
            monto = r.get("monto_fichas", 0)
            fecha = r.get("fecha_confirmacion", "Fecha desconocida")
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d %H:%M:%S")
                fecha_formateada = dt.strftime("%d/%m/%Y %H:%M")
            except:
                fecha_formateada = fecha

            mensaje += (
                f"👑 <b>Admin:</b> {admin_nombre} (@{obtener_username(admin_id)})\n"
                f"📅 <b>Fecha:</b> {fecha_formateada}\n"
                f"💰 <b>Fichas:</b> {monto:,}\n"
                f"👤 <b>Usuario:</b> {usuario_nombre} (@{usuario_username})\n"
                f"───────────────────────────────\n"
            )

        nav = []
        if pagina > 0:
            nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_historial_page:{pagina-1}"))
        if pagina < total_paginas - 1:
            nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_historial_page:{pagina+1}"))
        if nav:
            teclado.append(nav)

        teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
        context.user_data['historial_pagina'] = pagina
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

    except Exception as e:
        logger.error(f"❌ Error en ver_historial_compras: {e}")

async def cambiar_pagina_historial(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        query = update.callback_query
        await query.answer()
        pagina = int(query.data.split(":")[1])
        context.user_data['historial_pagina'] = pagina
        await admin_historial_general(update, context)
    except Exception as e:
        logger.error(f"❌ Error en cambiar_pagina_historial: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== VER HISTORIAL DE RETIROS ==========
async def ver_historial_retiros(update: Update, context: ContextTypes.DEFAULT_TYPE, keyboard=None):
    try:
        query = update.callback_query
        user_id = str(query.from_user.id)

        if not es_admin(user_id):
            await query.edit_message_text("❌ No tienes permisos.")
            return

        historial = cargar_historial_retiros()
        registros = historial.get("registros", [])
        registros.sort(key=lambda x: x.get("fecha_confirmacion", ""), reverse=True)

        if not registros:
            mensaje = "📭 No hay retiros completados en el historial."
            teclado = keyboard if keyboard else []
            teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
            await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado))
            return

        pagina = context.user_data.get('historial_retiro_pagina', 0)
        total = len(registros)
        items_por_pagina = 7
        total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
        if pagina < 0: pagina = 0
        if pagina >= total_paginas: pagina = total_paginas - 1
        inicio = pagina * items_por_pagina
        fin = min(inicio + items_por_pagina, total)

        mensaje = f"📜 <b>HISTORIAL DE RETIROS</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
        teclado = keyboard if keyboard else []

        for r in registros[inicio:fin]:
            usuario_nombre = r.get("usuario_nombre", "Socio")
            usuario_username = r.get("usuario_username", "sin_username")
            admin_nombre = r.get("admin_nombre", "Admin")
            admin_id = r.get("admin_id", "?")
            monto = r.get("monto_fichas", 0)
            fecha = r.get("fecha_confirmacion", "Fecha desconocida")
            try:
                dt = datetime.strptime(fecha, "%Y-%m-%d %H:%M:%S")
                fecha_formateada = dt.strftime("%d/%m/%Y %H:%M")
            except:
                fecha_formateada = fecha

            mensaje += (
                f"👑 <b>Admin:</b> {admin_nombre} (@{obtener_username(admin_id)})\n"
                f"📅 <b>Fecha:</b> {fecha_formateada}\n"
                f"💰 <b>Fichas retiradas:</b> {monto:,}\n"
                f"👤 <b>Usuario:</b> {usuario_nombre} (@{usuario_username})\n"
                f"───────────────────────────────\n"
            )

        nav = []
        if pagina > 0:
            nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_retiro_historial_page:{pagina-1}"))
        if pagina < total_paginas - 1:
            nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_retiro_historial_page:{pagina+1}"))
        if nav:
            teclado.append(nav)

        teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
        context.user_data['historial_retiro_pagina'] = pagina
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

    except Exception as e:
        logger.error(f"❌ Error en ver_historial_retiros: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

async def cambiar_pagina_historial_retiros(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        query = update.callback_query
        await query.answer()
        pagina = int(query.data.split(":")[1])
        context.user_data['historial_retiro_pagina'] = pagina
        await admin_historial_general(update, context)
    except Exception as e:
        logger.error(f"❌ Error en cambiar_pagina_historial_retiros: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== SOLICITUDES DE CAMBIO ==========
async def admin_cambios_listar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(query.from_user.id)

    if not es_admin(user_id):
        await query.edit_message_text("❌ No tienes permisos.")
        return

    solicitudes = obtener_solicitudes_cambio_pendientes()
    if not solicitudes:
        mensaje = "📭 No hay solicitudes de cambio pendientes."
        keyboard = [[InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")]]
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    pagina = context.user_data.get('admin_cambio_pagina', 0)
    total = len(solicitudes)
    items_por_pagina = 5
    total_paginas = max(1, (total + items_por_pagina - 1) // items_por_pagina)
    if pagina < 0: pagina = 0
    if pagina >= total_paginas: pagina = total_paginas - 1
    inicio = pagina * items_por_pagina
    fin = min(inicio + items_por_pagina, total)

    mensaje = f"🔄 <b>SOLICITUDES DE CAMBIO PENDIENTES</b> (Página {pagina+1}/{total_paginas})\n═══════════════════════════════\n\n"
    teclado = []
    for s in solicitudes[inicio:fin]:
        usuario_nombre = s.get("usuario_nombre", "Socio")
        usuario_username = s.get("usuario_username", "sin_username")
        mensaje += (
            f"🆔 ID: <code>{s.get('id')[:10]}...</code>\n"
            f"👤 {usuario_nombre} (@{usuario_username})\n"
            f"📅 Fecha: {s.get('fecha_solicitud')[:16]}\n\n"
        )
        teclado.append([InlineKeyboardButton(f"📝 Ver solicitud", callback_data=f"admin_cambio_ver_{s.get('id')}")])

    nav = []
    if pagina > 0:
        nav.append(InlineKeyboardButton("⬅️ Anterior", callback_data=f"admin_cambio_page:{pagina-1}"))
    if pagina < total_paginas - 1:
        nav.append(InlineKeyboardButton("➡️ Siguiente", callback_data=f"admin_cambio_page:{pagina+1}"))
    if nav:
        teclado.append(nav)

    teclado.append([InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")])
    context.user_data['admin_cambio_pagina'] = pagina
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(teclado), parse_mode="HTML")

async def admin_cambio_pagina(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    pagina = int(query.data.split(":")[1])
    context.user_data['admin_cambio_pagina'] = pagina
    await admin_cambios_listar(update, context)

async def admin_cambio_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    solicitud_id = query.data.replace("admin_cambio_ver_", "")
    solicitud = obtener_solicitud_cambio_por_id(solicitud_id)
    if not solicitud:
        await query.edit_message_text("❌ Solicitud no encontrada.")
        return

    usuario_id = solicitud.get("usuario_id")
    usuario_nombre = solicitud.get("usuario_nombre")
    usuario_username = solicitud.get("usuario_username")
    actuales = solicitud.get("datos_actuales", {})
    nuevos = solicitud.get("datos_nuevos", {})

    mensaje = (
        f"🔄 <b>DETALLE DE SOLICITUD DE CAMBIO</b>\n"
        f"═══════════════════════════════\n\n"
        f"🆔 ID: <code>{solicitud_id}</code>\n"
        f"👤 Usuario: @{usuario_username} ({usuario_nombre})\n"
        f"📅 Fecha: {solicitud.get('fecha_solicitud')}\n\n"
        f"📌 <b>Datos actuales:</b>\n"
        f"📛 Nombre: {actuales.get('club_nombre', 'N/A')}\n"
        f"🔢 ID: {actuales.get('club_id', 'N/A')}\n"
        f"💳 Tarjeta: {actuales.get('tarjeta_magnetica', 'N/A')}\n"
        f"📱 Teléfono: {actuales.get('telefono', 'N/A')}\n\n"
        f"📌 <b>Nuevos datos:</b>\n"
        f"📛 Nombre: {nuevos.get('club_nombre', 'N/A')}\n"
        f"🔢 ID: {nuevos.get('club_id', 'N/A')}\n"
        f"💳 Tarjeta: {nuevos.get('tarjeta_magnetica', 'N/A')}\n"
        f"📱 Teléfono: {nuevos.get('telefono', 'N/A')}\n\n"
        f"¿Qué acción deseas tomar?"
    )

    keyboard = [
        [
            InlineKeyboardButton("✅ APROBAR", callback_data=f"admin_cambio_aprobar_{solicitud_id}"),
            InlineKeyboardButton("❌ RECHAZAR", callback_data=f"admin_cambio_rechazar_{solicitud_id}")
        ],
        [InlineKeyboardButton("🔙 Volver a solicitudes", callback_data="admin_cambios")]
    ]
    await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")

async def admin_cambio_aprobar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    solicitud_id = query.data.replace("admin_cambio_aprobar_", "")
    solicitud = obtener_solicitud_cambio_por_id(solicitud_id)
    if not solicitud:
        await query.edit_message_text("❌ Solicitud no encontrada.")
        return

    if solicitud.get("estado") != "pendiente":
        await query.edit_message_text(f"❌ Esta solicitud ya fue procesada (estado: {solicitud.get('estado')}).")
        return

    usuario_id = solicitud.get("usuario_id")
    nuevos_datos = solicitud.get("datos_nuevos", {})

    perfil = obtener_perfil(usuario_id)
    if not perfil:
        await query.edit_message_text("❌ El usuario ya no existe.")
        return

    perfil["club_nombre"] = nuevos_datos.get("club_nombre")
    perfil["club_id"] = nuevos_datos.get("club_id")
    perfil["tarjeta_magnetica"] = nuevos_datos.get("tarjeta_magnetica")
    perfil["telefono"] = nuevos_datos.get("telefono")
    guardar_perfil(usuario_id, perfil)

    actualizar_solicitud_cambio(solicitud_id, {
        "estado": "aprobada",
        "admin_asignado": admin_id,
        "fecha_procesamiento": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })

    try:
        await context.bot.send_message(
            chat_id=int(usuario_id),
            text=(
                f"✅ *Cambio de datos aprobado*\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>\n"
                f"👑 Administrador: @{obtener_username(admin_id)}\n\n"
                f"Tus datos han sido actualizados correctamente."
            ),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Error notificando al usuario {usuario_id}: {e}")

    await query.edit_message_text(
        f"✅ Solicitud de cambio aprobada.\n\n"
        f"🆔 ID: <code>{solicitud_id}</code>\n"
        f"👤 Usuario: @{solicitud.get('usuario_username')}\n"
        f"📌 Datos actualizados correctamente.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="admin_cambios")]])
    )

async def admin_cambio_rechazar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_id = str(query.from_user.id)

    if not es_admin(admin_id):
        await query.answer("❌ No tienes permisos.", show_alert=True)
        return

    solicitud_id = query.data.replace("admin_cambio_rechazar_", "")
    solicitud = obtener_solicitud_cambio_por_id(solicitud_id)
    if not solicitud:
        await query.edit_message_text("❌ Solicitud no encontrada.")
        return

    if solicitud.get("estado") != "pendiente":
        await query.edit_message_text(f"❌ Esta solicitud ya fue procesada (estado: {solicitud.get('estado')}).")
        return

    usuario_id = solicitud.get("usuario_id")

    actualizar_solicitud_cambio(solicitud_id, {
        "estado": "rechazada",
        "admin_asignado": admin_id,
        "fecha_procesamiento": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })

    try:
        await context.bot.send_message(
            chat_id=int(usuario_id),
            text=(
                f"❌ *Cambio de datos rechazado*\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>\n"
                f"👑 Administrador: @{obtener_username(admin_id)}\n\n"
                f"Tu solicitud de cambio de datos ha sido rechazada.\n"
                f"Si tienes dudas, contacta al administrador."
            ),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Error notificando al usuario {usuario_id}: {e}")

    await query.edit_message_text(
        f"❌ Solicitud de cambio rechazada.\n\n"
        f"🆔 ID: <code>{solicitud_id}</code>\n"
        f"👤 Usuario: @{solicitud.get('usuario_username')}\n"
        f"El usuario ha sido notificado.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver", callback_data="admin_cambios")]])
    )

# ========== TOMAR SOLICITUD DE COMPRA ==========
async def tomar_solicitud_desde_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        query = update.callback_query
        await query.answer()

        admin_id = str(query.from_user.id)
        if not es_admin(admin_id):
            await query.answer("❌ No tienes permisos.", show_alert=True)
            return

        solicitud_id = query.data.replace("admin_tomar_", "")
        if not solicitud_id or solicitud_id == query.data:
            await query.edit_message_text("❌ No se pudo identificar la solicitud.")
            return

        if solicitud_id.startswith("compra_"):
            await compras.tomar_solicitud_compra(update, context, solicitud_id=solicitud_id)
        else:
            await query.edit_message_text("❌ Tipo de solicitud no reconocido para tomar.")
            return

    except Exception as e:
        logger.error(f"❌ Error en tomar_solicitud_desde_panel: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== CONFIGURACIÓN DE DATOS DEL ADMIN ==========
async def configurar_datos_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        query = update.callback_query
        await query.answer()
        user_id = str(query.from_user.id)

        if not es_admin(user_id):
            await query.answer("❌ No tienes permisos.", show_alert=True)
            return ConversationHandler.END

        perfil = obtener_perfil(user_id)
        if not perfil:
            await query.edit_message_text("❌ No estás registrado. Usa /start.")
            return ConversationHandler.END

        tarjeta_actual = perfil.get("tarjeta_magnetica", "No registrada")
        telefono_actual = perfil.get("telefono", "No registrado")

        mensaje = (
            f"⚙️ <b>CONFIGURAR MIS DATOS DE PAGO</b>\n"
            f"═══════════════════════════════\n\n"
            f"📌 Estos datos serán enviados a los jugadores cuando tomes una solicitud.\n\n"
            f"💳 Tarjeta actual: <code>{tarjeta_actual}</code>\n"
            f"📱 Teléfono actual: {telefono_actual}\n\n"
            f"📝 <b>Paso 1:</b> Escribe tu <b>NUEVO NÚMERO DE TARJETA</b> (o la misma si no cambia):\n"
            f"└─ <i>Ejemplo: 1234-5678-9012-3456</i>"
        )
        keyboard = [[InlineKeyboardButton("◀️ Cancelar", callback_data="menu_admin")]]
        await query.edit_message_text(mensaje, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return CONFIG_TARJETA

    except Exception as e:
        logger.error(f"❌ Error en configurar_datos_admin: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")
        return ConversationHandler.END

async def recibir_tarjeta_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tarjeta = update.message.text.strip()
    if len(tarjeta) < 4:
        await update.message.reply_text("❌ El número de tarjeta es muy corto. Inténtalo de nuevo:")
        return CONFIG_TARJETA

    context.user_data['admin_nueva_tarjeta'] = tarjeta
    mensaje = (
        f"✅ Tarjeta guardada temporalmente.\n\n"
        f"📝 <b>Paso 2:</b> Escribe tu <b>NUEVO NÚMERO DE TELÉFONO</b> (o el mismo):\n"
        f"└─ <i>Ejemplo: +34 600 000 000</i>"
    )
    await update.message.reply_text(mensaje, parse_mode="HTML")
    return CONFIG_TELEFONO

async def recibir_telefono_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telefono = update.message.text.strip()
    if len(telefono) < 7:
        await update.message.reply_text("❌ El teléfono es muy corto. Inténtalo de nuevo:")
        return CONFIG_TELEFONO

    user_id = str(update.effective_user.id)
    tarjeta = context.user_data.get('admin_nueva_tarjeta')
    if not tarjeta:
        await update.message.reply_text("❌ Error: no se encontró la tarjeta. Vuelve a intentarlo.")
        return ConversationHandler.END

    perfil = obtener_perfil(user_id)
    if not perfil:
        await update.message.reply_text("❌ No estás registrado. Usa /start.")
        return ConversationHandler.END

    perfil["tarjeta_magnetica"] = tarjeta
    perfil["telefono"] = telefono
    guardar_perfil(user_id, perfil)

    await update.message.reply_text(
        f"✅ <b>Datos actualizados correctamente</b>\n\n"
        f"💳 Tarjeta: <code>{tarjeta}</code>\n"
        f"📱 Teléfono: {telefono}\n\n"
        f"Ahora puedes tomar solicitudes. Los jugadores verán estos datos.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Volver al panel", callback_data="menu_admin")]])
    )

    context.user_data.pop('admin_nueva_tarjeta', None)
    return ConversationHandler.END

# ========== CALLBACK CENTRAL DEL PANEL ==========
async def callback_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "menu_admin":
        await mostrar_panel_admin(update, context)
    elif data == "admin_pendientes":
        await admin_pendientes(update, context)
    elif data.startswith("admin_pendientes_tab_"):
        await admin_pendientes_tab(update, context)
    elif data == "admin_historial_general":
        await admin_historial_general(update, context)
    elif data.startswith("admin_historial_tab_"):
        await admin_historial_tab(update, context)
    elif data.startswith("admin_historial_page:"):
        await cambiar_pagina_historial(update, context)
    elif data.startswith("admin_retiro_historial_page:"):
        await cambiar_pagina_historial_retiros(update, context)
    elif data.startswith("admin_pagina_"):
        pagina = int(data.split("_")[2])
        context.user_data['admin_pagina'] = pagina
        await admin_pendientes(update, context)
    elif data.startswith("admin_retiro_page:"):
        pagina = int(data.split(":")[1])
        context.user_data['admin_retiro_pagina'] = pagina
        await admin_pendientes(update, context)
    elif data == "admin_cambios":
        await admin_cambios_listar(update, context)
    elif data.startswith("admin_cambio_page:"):
        await admin_cambio_pagina(update, context)
    elif data.startswith("admin_cambio_ver_"):
        await admin_cambio_ver(update, context)
    elif data.startswith("admin_cambio_aprobar_"):
        await admin_cambio_aprobar(update, context)
    elif data.startswith("admin_cambio_rechazar_"):
        await admin_cambio_rechazar(update, context)
    elif data == "admin_gestionar_usuarios":
        await gestionar_usuarios(update, context)
    elif data.startswith("admin_usuarios_page:"):
        await admin_usuarios_pagina(update, context)
    elif data == "admin_agregar_list":
        await admin_agregar_list(update, context)
    elif data.startswith("admin_agregar_page:"):
        await admin_agregar_page(update, context)
    # Nota: "admin_agregar_por_id" es ahora entry point del ConversationHandler,
    # pero lo mantenemos aquí como fallback por si se pierde el estado.
    elif data == "admin_agregar_por_id":
        await admin_agregar_por_id(update, context)
    elif data.startswith("admin_agregar_admin_"):
        await admin_agregar_admin_directo(update, context)
    elif data == "admin_eliminar_list":
        await admin_eliminar_list(update, context)
    elif data.startswith("admin_eliminar_page:"):
        await admin_eliminar_page(update, context)
    elif data.startswith("admin_quitar_admin_"):
        await admin_quitar_admin(update, context)
    elif data.startswith("admin_eliminar_usuario_"):
        await admin_eliminar_usuario(update, context)
    elif data.startswith("admin_confirmar_eliminar_"):
        await admin_confirmar_eliminar_usuario(update, context)
    elif data == "admin_banco":
        return await banco.menu_banco(update, context)
    elif data.startswith("admin_tomar_"):
        await tomar_solicitud_desde_panel(update, context)
    elif data == "admin_configurar_datos":
        return await configurar_datos_admin(update, context)
    elif data.startswith("admin_detalle_"):
        solicitud_id = data.replace("admin_detalle_", "")
        solicitud = obtener_solicitud_por_id(solicitud_id)
        if solicitud:
            mensaje = (
                f"📋 <b>Detalle de compra</b>\n═══════════════════════════════\n\n"
                f"🆔 ID: <code>{solicitud_id}</code>\n"
                f"👤 Usuario: {solicitud.get('usuario_nombre')}\n"
                f"💰 Fichas: {solicitud.get('monto_fichas'):,}\n"
                f"📊 Estado: <b>{solicitud.get('estado').upper()}</b>\n"
                f"👑 Admin asignado: {solicitud.get('admin_asignado') or 'Ninguno'}\n"
                f"📅 Fecha: {solicitud.get('fecha_solicitud')}"
            )
        else:
            mensaje = "❌ Solicitud no encontrada."
        keyboard = [[InlineKeyboardButton("🔙 Volver", callback_data="admin_pendientes")]]
        await query.edit_message_text(mensaje, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="HTML")
    elif data.startswith("admin_retiro_detalle_"):
        await admin_retiro_detalle(update, context)

# ========== CONVERSATION HANDLERS ==========
def get_config_handler():
    return ConversationHandler(
        entry_points=[CallbackQueryHandler(configurar_datos_admin, pattern="^admin_configurar_datos$")],
        states={
            CONFIG_TARJETA: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_tarjeta_admin)
            ],
            CONFIG_TELEFONO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_telefono_admin)
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_config_admin),
            CallbackQueryHandler(volver_admin_config, pattern="^menu_admin$")
        ],
        name="config_admin_datos",
        persistent=False,
        allow_reentry=True,
        per_message=True
    )

def get_agregar_admin_handler():
    """ConversationHandler para 'Agregar admin por ID'."""
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(admin_agregar_por_id, pattern="^admin_agregar_por_id$")
        ],
        states={
            ESPERANDO_ID_ADMIN: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_id_admin)
            ],
        },
        fallbacks=[
            CommandHandler("cancelar", cancelar_config_admin),
            CallbackQueryHandler(cancelar_config_admin, pattern="^admin_agregar_list$")
        ],
        name="agregar_admin_por_id",
        persistent=False,
        allow_reentry=True,
        per_message=False
    )
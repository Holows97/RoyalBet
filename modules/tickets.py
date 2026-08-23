# modules/tickets.py
import logging
import json
import os
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler, CommandHandler, MessageHandler, filters, CallbackQueryHandler

from database import load_json, save_json
from database import obtener_perfil, guardar_perfil, es_admin, obtener_admins
from config import DATA_DIR

# Configurar logger
logger = logging.getLogger(__name__)

# ========== CONSTANTES ==========
TICKETS_FILE = os.path.join(DATA_DIR, "tickets.json")

# Estados de conversación
TITULO_TICKET, DESCRIPCION_TICKET, CHAT_TICKET = range(3)

# ========== FUNCIONES DE PERSISTENCIA ==========

def inicializar_tickets():
    """Crea el archivo de tickets si no existe"""
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(TICKETS_FILE):
        with open(TICKETS_FILE, "w", encoding="utf-8") as f:
            json.dump({"tickets": {}, "ultimo_id": 0}, f, indent=4, ensure_ascii=False)
        logger.info("✅ Archivo de tickets inicializado")

inicializar_tickets()

def cargar_tickets():
    data, _ = load_json(TICKETS_FILE, default={"tickets": {}, "ultimo_id": 0})
    return data

def guardar_tickets(data):
    _, sha = load_json(TICKETS_FILE, default={"tickets": {}, "ultimo_id": 0})
    return save_json(TICKETS_FILE, data, sha=sha)

def obtener_ticket(ticket_id):
    """Obtiene un ticket por su ID"""
    data = cargar_tickets()
    return data["tickets"].get(str(ticket_id))

def guardar_ticket(ticket_id, ticket_data):
    """Guarda un ticket específico (actualiza)"""
    data = cargar_tickets()
    data["tickets"][str(ticket_id)] = ticket_data
    return guardar_tickets(data)

def eliminar_ticket(ticket_id):
    """Elimina un ticket por su ID"""
    data = cargar_tickets()
    if str(ticket_id) in data["tickets"]:
        del data["tickets"][str(ticket_id)]
        return guardar_tickets(data)
    return False

# ========== FUNCIONES DE NEGOCIO ==========

def obtener_username(user_id):
    """Obtiene el username de Telegram desde el perfil"""
    perfil = obtener_perfil(str(user_id))
    if perfil:
        return perfil.get("telegram_username", f"user_{user_id}")
    return f"user_{user_id}"

def obtener_nombre_club(user_id):
    """Obtiene el nombre en el club desde el perfil"""
    perfil = obtener_perfil(str(user_id))
    if perfil:
        return perfil.get("club_nombre", "Socio")
    return "Socio"

def usuario_tiene_ticket_activo(user_id):
    """Verifica si el usuario tiene un ticket activo (PENDIENTE o EN_CURSO)"""
    data = cargar_tickets()
    for tid, ticket in data["tickets"].items():
        if ticket.get("user_id") == user_id and ticket.get("estado") in ["PENDIENTE", "EN_CURSO"]:
            return True, ticket
    return False, None

def obtener_tickets_usuario(user_id):
    """Obtiene todos los tickets activos de un usuario"""
    data = cargar_tickets()
    tickets = []
    for tid, ticket in data["tickets"].items():
        if ticket.get("user_id") == user_id and ticket.get("estado") in ["PENDIENTE", "EN_CURSO"]:
            ticket["id"] = int(tid)
            tickets.append(ticket)
    return tickets

def crear_ticket(user_id, username, titulo, descripcion):
    """Crea un nuevo ticket"""
    data = cargar_tickets()
    nuevo_id = data["ultimo_id"] + 1
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    ticket = {
        "id": nuevo_id,
        "user_id": user_id,
        "username": username,
        "titulo": titulo,
        "descripcion": descripcion,
        "estado": "PENDIENTE",
        "admin_id": None,
        "admin_username": None,
        "fecha_creacion": ahora,
        "fecha_aceptacion": None,
        "mensajes": []
    }
    
    data["tickets"][str(nuevo_id)] = ticket
    data["ultimo_id"] = nuevo_id
    guardar_tickets(data)
    logger.info(f"✅ Ticket #{nuevo_id} creado por {username}")
    return ticket

def aceptar_ticket(ticket_id, admin_id, admin_username):
    """Acepta un ticket pendiente"""
    ticket = obtener_ticket(ticket_id)
    if not ticket or ticket.get("estado") != "PENDIENTE":
        return False
    
    ticket["estado"] = "EN_CURSO"
    ticket["admin_id"] = admin_id
    ticket["admin_username"] = admin_username
    ticket["fecha_aceptacion"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return guardar_ticket(ticket_id, ticket)

def agregar_mensaje(ticket_id, de, texto):
    """Agrega un mensaje al chat del ticket"""
    ticket = obtener_ticket(ticket_id)
    if not ticket:
        return False
    if "mensajes" not in ticket:
        ticket["mensajes"] = []
    ticket["mensajes"].append({
        "de": de,
        "texto": texto,
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })
    return guardar_ticket(ticket_id, ticket)

def obtener_tickets_pendientes():
    """Obtiene todos los tickets en estado PENDIENTE"""
    data = cargar_tickets()
    pendientes = []
    for tid, ticket in data["tickets"].items():
        if ticket.get("estado") == "PENDIENTE":
            ticket["id"] = int(tid)
            pendientes.append(ticket)
    return pendientes

def obtener_tickets_en_curso():
    """Obtiene todos los tickets en estado EN_CURSO"""
    data = cargar_tickets()
    en_curso = []
    for tid, ticket in data["tickets"].items():
        if ticket.get("estado") == "EN_CURSO":
            ticket["id"] = int(tid)
            en_curso.append(ticket)
    return en_curso

# ========== FUNCIONES DE FORMATO (Markdown) ==========

def formatear_ticket_resumen(ticket):
    """Formato resumen para listas"""
    estado = ticket.get("estado")
    emoji = "🟡" if estado == "PENDIENTE" else "🔵"
    estado_texto = "PENDIENTE" if estado == "PENDIENTE" else "EN CURSO"
    fecha = ticket.get("fecha_creacion", "")[:16]
    return f"{emoji} *#{ticket['id']}* - {ticket['titulo'][:30]}\n   📅 {fecha} | {estado_texto}"

def formatear_ticket_completo(ticket):
    """Formato completo de un ticket"""
    estado = ticket.get("estado")
    emoji = "🟡" if estado == "PENDIENTE" else "🔵"
    estado_texto = "PENDIENTE" if estado == "PENDIENTE" else "EN CURSO"
    
    texto = (
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n"
        f"🎫 *TICKET #{ticket['id']}*\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
        f"📌 *Titulo:* {ticket['titulo']}\n"
        f"📝 *Descripción:*\n{ticket['descripcion']}\n\n"
        f"👤 *Usuario:* @{ticket['username']}\n"
        f"📅 *Creado:* {ticket['fecha_creacion'][:16]}\n"
        f"📊 *Estado:* {emoji} {estado_texto}\n"
    )
    if ticket.get("admin_username"):
        texto += f"👑 *Admin:* @{ticket['admin_username']}\n"
        texto += f"📅 *Aceptado:* {ticket.get('fecha_aceptacion', '')[:16]}\n"
    return texto

def formatear_chat(ticket):
    """Formato del chat del ticket"""
    if not ticket.get("mensajes"):
        return "📭 No hay mensajes en este ticket.\n\nEscribe tu primer mensaje usando el botón ✏️ ESCRIBIR."
    
    texto = f"💬 *CHAT DEL TICKET #{ticket['id']}*\n━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    for msg in ticket["mensajes"][-30:]:
        if msg["de"] == "usuario":
            icono = "👤"
            nombre = f"@{ticket['username']}"
        else:
            icono = "👑"
            nombre = f"@{ticket['admin_username']}"
        fecha = msg["fecha"][5:16]
        texto += f"{icono} *{nombre}* [{fecha}]:\n{msg['texto']}\n\n"
    return texto

# ========== FUNCIONES ASÍNCRONAS PARA FALLBACKS ==========
async def cancelar_ticket_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancela la creación o el chat del ticket."""
    return ConversationHandler.END

# ========== MENÚ PRINCIPAL DE TICKETS ==========

async def menu_tickets_principal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """🎫 Muestra el menú principal del sistema de tickets"""
    try:
        query = update.callback_query
        if query:
            await query.answer()
            user_id = query.from_user.id
            send_func = query.edit_message_text
        else:
            user_id = update.effective_user.id
            send_func = update.message.reply_text

        username = obtener_username(user_id)
        tickets = obtener_tickets_usuario(user_id)
        tiene_activo, ticket_activo = usuario_tiene_ticket_activo(user_id)
        
        pendientes_count = sum(1 for t in tickets if t.get("estado") == "PENDIENTE")
        en_curso_count = sum(1 for t in tickets if t.get("estado") == "EN_CURSO")
        
        texto = (
            f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n"
            f"🎫 *SISTEMA DE TICKETS* - @{username}\n"
            f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
            f"📊 *TUS TICKETS:*\n"
            f"   🟡 Pendientes: {pendientes_count}\n"
            f"   🔵 En curso: {en_curso_count}\n"
            f"   📦 Total: {len(tickets)}\n\n"
        )
        if tiene_activo:
            texto += f"📌 *TICKET ACTIVO:*\n"
            texto += f"   #{ticket_activo['id']} - {ticket_activo['titulo'][:40]}\n"
            texto += f"   Estado: {'🟡 PENDIENTE' if ticket_activo['estado'] == 'PENDIENTE' else '🔵 EN CURSO'}\n\n"
        else:
            texto += f"✅ No tienes tickets activos.\n\n"
        texto += f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
        
        keyboard = []
        if not tiene_activo:
            keyboard.append([InlineKeyboardButton("➕ CREAR TICKET", callback_data="ticket_nuevo")])
        if tickets:
            keyboard.append([InlineKeyboardButton("📋 VER MIS TICKETS", callback_data="ticket_mis_tickets")])
        if tiene_activo:
            keyboard.append([InlineKeyboardButton("💬 CONTINUAR CHAT", callback_data=f"ticket_chat_{ticket_activo['id']}")])
        keyboard.append([InlineKeyboardButton("◀️ VOLVER", callback_data="menu_volver")])
        
        if query:
            await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
        else:
            await update.message.reply_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
            
    except Exception as e:
        logger.error(f"❌ Error en menu_tickets_principal: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

# ========== CREAR TICKET ==========

async def ticket_nuevo_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inicia la creación de un nuevo ticket"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    tiene_activo, _ = usuario_tiene_ticket_activo(user_id)
    if tiene_activo:
        await query.edit_message_text(
            "❌ Ya tienes un ticket activo.\n\n"
            "Debes esperar a que sea atendido o cerrarlo para crear uno nuevo.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")]])
        )
        return ConversationHandler.END
    
    texto = (
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n"
        f"📝 *CREAR TICKET - PASO 1/2*\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
        f"Escribe el *TÍTULO* de tu problema:\n"
        f"• Mínimo 5 caracteres\n"
        f"• Máximo 100 caracteres\n\n"
        f"_Ejemplo: Problema con mi cuenta_\n\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
    )
    await query.edit_message_text(text=texto, parse_mode="Markdown")
    return TITULO_TICKET

async def ticket_recibir_titulo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe el título y pide la descripción"""
    titulo = update.message.text.strip()
    if len(titulo) < 5 or len(titulo) > 100:
        await update.message.reply_text("❌ El título debe tener entre 5 y 100 caracteres.\n\nEscribe otro título:")
        return TITULO_TICKET
    
    context.user_data['ticket_titulo'] = titulo
    texto = (
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n"
        f"📝 *CREAR TICKET - PASO 2/2*\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
        f"📌 *Título:* {titulo}\n\n"
        f"Escribe la *DESCRIPCIÓN* detallada:\n"
        f"• Mínimo 10 caracteres\n"
        f"• Máximo 1000 caracteres\n\n"
        f"_Describe tu problema con detalles..._\n\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
    )
    await update.message.reply_text(text=texto, parse_mode="Markdown")
    return DESCRIPCION_TICKET

async def ticket_recibir_descripcion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe la descripción y crea el ticket"""
    descripcion = update.message.text.strip()
    if len(descripcion) < 10 or len(descripcion) > 1000:
        await update.message.reply_text("❌ La descripción debe tener entre 10 y 1000 caracteres.\n\nEscribe otra descripción:")
        return DESCRIPCION_TICKET
    
    user = update.effective_user
    user_id = user.id
    username = user.username or str(user_id)
    titulo = context.user_data.get('ticket_titulo')
    
    tiene_activo, _ = usuario_tiene_ticket_activo(user_id)
    if tiene_activo:
        await update.message.reply_text("❌ Ya tienes un ticket activo en este universo.")
        context.user_data.pop('ticket_titulo', None)
        return ConversationHandler.END
    
    ticket = crear_ticket(user_id, username, titulo, descripcion)
    
    await update.message.reply_text(
        f"✅ *TICKET CREADO*\n\n"
        f"🎫 Ticket #{ticket['id']}\n"
        f"📌 Título: {titulo}\n"
        f"📊 Estado: 🟡 PENDIENTE\n\n"
        f"Un administrador revisará tu ticket pronto.\n"
        f"Recibirás una notificación cuando sea aceptado.\n\n"
        f"Usa el botón para volver a tickets.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🎫 VER MIS TICKETS", callback_data="menu_tickets")]])
    )
    
    # Notificar a todos los administradores usando obtener_admins()
    for admin_id in obtener_admins():
        if str(admin_id) == str(user_id):
            continue
        try:
            await context.bot.send_message(
                chat_id=int(admin_id),
                text=(
                    f"📨 *NUEVO TICKET PENDIENTE*\n\n"
                    f"🎫 #{ticket['id']}\n"
                    f"👤 @{username}\n"
                    f"📌 {titulo}\n\n"
                    f"📝 {descripcion[:200]}{'...' if len(descripcion)>200 else ''}\n\n"
                    f"Usa el panel de administración (🔧 Panel Admin) y ve a 'GESTIONAR TICKETS' para aceptarlo."
                ),
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error notificando a admin {admin_id}: {e}")
    
    context.user_data.pop('ticket_titulo', None)
    return ConversationHandler.END

# ========== CHAT DEL TICKET ==========

async def ticket_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Muestra el chat de un ticket"""
    query = update.callback_query
    data = query.data
    
    partes = data.split("_")
    ticket_id = int(partes[-1])
    
    user_id = query.from_user.id
    ticket = obtener_ticket(ticket_id)
    
    if not ticket:
        await query.edit_message_text("❌ Ticket no encontrado.")
        return
    
    es_usuario = ticket["user_id"] == user_id
    es_admin_asignado = ticket.get("admin_id") == user_id
    es_admin_global = es_admin(str(user_id))
    
    # Permitir ver si es el usuario dueño, el admin asignado, o cualquier admin global
    if not es_usuario and not es_admin_asignado and not es_admin_global:
        await query.answer("❌ No tienes permiso para ver este ticket.", show_alert=True)
        return
    
    if ticket["estado"] == "PENDIENTE" and es_usuario:
        await query.edit_message_text(
            f"🟡 *TICKET #{ticket_id} EN ESPERA*\n\n"
            f"Tu ticket está pendiente de ser aceptado por un administrador.\n"
            f"Recibirás una notificación cuando alguien lo acepte.\n\n"
            f"Paciencia...",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")]])
        )
        return
    
    context.user_data['chat_ticket_id'] = ticket_id
    origen = "usuario" if es_usuario else "admin"
    
    texto_chat = formatear_chat(ticket)
    keyboard = [
        [InlineKeyboardButton("✏️ ESCRIBIR", callback_data=f"ticket_escribir_{ticket_id}")],
        [InlineKeyboardButton("🔄 ACTUALIZAR", callback_data=f"ticket_chat_{ticket_id}")],
    ]
    # Si es admin global o el admin asignado, mostrar botones de admin
    if es_admin_global or es_admin_asignado:
        keyboard.append([InlineKeyboardButton("❌ RECHAZAR TICKET", callback_data=f"ticket_rechazar_{ticket_id}")])
        keyboard.append([InlineKeyboardButton("🔒 CERRAR TICKET", callback_data=f"ticket_cerrar_{ticket_id}")])
    else:
        keyboard.append([InlineKeyboardButton("🔒 CERRAR TICKET", callback_data=f"ticket_cerrar_{ticket_id}")])
    keyboard.append([InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")])
    
    await query.edit_message_text(
        text=texto_chat,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def ticket_escribir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inicia la escritura de un mensaje en el ticket"""
    query = update.callback_query
    await query.answer()
    
    ticket_id = int(query.data.split("_")[2])
    ticket = obtener_ticket(ticket_id)
    if not ticket:
        await query.edit_message_text("❌ Ticket no encontrado.")
        return ConversationHandler.END
    
    if ticket["estado"] != "EN_CURSO":
        await query.edit_message_text(
            "❌ Este ticket no está activo para chatear.\n"
            "Espera a que un administrador lo acepte.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")]])
        )
        return ConversationHandler.END
    
    context.user_data['chat_escribiendo'] = ticket_id
    
    texto = (
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n"
        f"✏️ *ESCRIBIR MENSAJE*\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
        f"Ticket #{ticket_id}\n\n"
        f"Escribe tu mensaje:\n\n"
        f"_Puedes usar formato Markdown: *negrita*, _cursiva_, etc._\n\n"
        f"Escribe /cancelar para volver\n\n"
        f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
    )
    await query.edit_message_text(text=texto, parse_mode="Markdown")
    return CHAT_TICKET

async def ticket_enviar_mensaje(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Envía un mensaje al chat del ticket"""
    ticket_id = context.user_data.get('chat_escribiendo')
    if not ticket_id:
        return ConversationHandler.END
    
    texto = update.message.text.strip()
    if not texto:
        await update.message.reply_text("❌ El mensaje no puede estar vacío.")
        return CHAT_TICKET
    
    if texto.lower() == "/cancelar":
        await update.message.reply_text("❌ Envío cancelado.")
        context.user_data.pop('chat_escribiendo', None)
        return ConversationHandler.END
    
    user_id = update.effective_user.id
    ticket = obtener_ticket(ticket_id)
    if not ticket:
        await update.message.reply_text("❌ Ticket no encontrado.")
        return ConversationHandler.END
    
    if ticket["estado"] != "EN_CURSO":
        await update.message.reply_text("❌ Este ticket ya no está activo.")
        return ConversationHandler.END
    
    # Verificar permisos: dueño del ticket, admin asignado o admin global
    if user_id == ticket["user_id"]:
        de = "usuario"
        receptor_id = ticket.get("admin_id")
    elif user_id == ticket.get("admin_id") or es_admin(str(user_id)):
        # Permitir que cualquier admin global responda
        de = "admin"
        # Si el ticket no tiene admin asignado, asignar a este admin
        if ticket.get("admin_id") is None:
            ticket["admin_id"] = user_id
            ticket["admin_username"] = obtener_username(user_id)
            guardar_ticket(ticket_id, ticket)
        receptor_id = ticket["user_id"]
    else:
        await update.message.reply_text("❌ No tienes permiso.")
        return ConversationHandler.END
    
    # Agregar mensaje al ticket
    agregar_mensaje(ticket_id, de, texto)
    
    # Confirmar al usuario que envió el mensaje
    await update.message.reply_text(
        "✅ Mensaje enviado.",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("💬 VOLVER AL CHAT", callback_data=f"ticket_chat_{ticket_id}")
        ]])
    )
    
    # Notificar al receptor
    if receptor_id:
        try:
            await context.bot.send_message(
                chat_id=receptor_id,
                text=(
                    f"📨 *Nuevo mensaje en ticket #{ticket_id}*\n\n"
                    f"De: {'👤 Usuario' if de=='usuario' else '👑 Admin'}\n\n"
                    f"{texto[:200]}{'...' if len(texto)>200 else ''}\n\n"
                    f"Usa el botón para responder:"
                ),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("💬 RESPONDER", callback_data=f"ticket_chat_{ticket_id}")
                ]])
            )
        except Exception as e:
            logger.error(f"Error notificando a {receptor_id}: {e}")
    else:
        # Si no hay admin asignado (ticket pendiente), notificar a todos los admins
        if de == "usuario":
            for admin_id in obtener_admins():
                if str(admin_id) == str(user_id):
                    continue
                try:
                    await context.bot.send_message(
                        chat_id=int(admin_id),
                        text=(
                            f"📨 *Nuevo mensaje en ticket #{ticket_id}*\n\n"
                            f"👤 Usuario: @{ticket['username']}\n"
                            f"{texto[:200]}{'...' if len(texto)>200 else ''}\n\n"
                            f"Usa el panel de administración para aceptar el ticket."
                        ),
                        parse_mode="Markdown"
                    )
                except Exception as e:
                    logger.error(f"Error notificando a admin {admin_id}: {e}")
    
    context.user_data.pop('chat_escribiendo', None)
    return ConversationHandler.END

# ========== ADMIN - GESTIÓN DE TICKETS ==========

async def admin_tickets_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Panel de administración de tickets (solo admins)"""
    try:
        query = update.callback_query
        await query.answer()
        
        user_id = str(query.from_user.id)
        if not es_admin(user_id):
            await query.answer("⛔ Acceso denegado. Solo administradores.", show_alert=True)
            return
        
        pendientes = obtener_tickets_pendientes()
        en_curso = obtener_tickets_en_curso()
        
        texto = (
            f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n"
            f"👑 *ADMINISTRACIÓN DE TICKETS*\n"
            f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
            f"🟡 *PENDIENTES:* {len(pendientes)}\n"
            f"🔵 *EN CURSO:* {len(en_curso)}\n\n"
            f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
        )
        
        keyboard = [
            [InlineKeyboardButton(f"🟡 PENDIENTES ({len(pendientes)})", callback_data="admin_tickets_pendientes")],
            [InlineKeyboardButton(f"🔵 EN CURSO ({len(en_curso)})", callback_data="admin_tickets_en_curso")],
            [InlineKeyboardButton("◀️ VOLVER", callback_data="menu_admin")]
        ]
        
        await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Error en admin_tickets_panel: {e}")
        if update.callback_query:
            await update.callback_query.edit_message_text(f"❌ Error interno: {str(e)[:200]}")

async def admin_tickets_listar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lista tickets pendientes o en curso (solo admins)"""
    query = update.callback_query
    await query.answer()
    
    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return
    
    estado = query.data.replace("admin_tickets_", "")
    if estado == "pendientes":
        tickets = obtener_tickets_pendientes()
        titulo = "TICKETS PENDIENTES 🟡"
    else:
        tickets = obtener_tickets_en_curso()
        titulo = "TICKETS EN CURSO 🔵"
    
    if not tickets:
        await query.edit_message_text(
            f"📭 No hay {titulo.lower()}.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="admin_tickets")]])
        )
        return
    
    texto = f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n👑 *{titulo}* ({len(tickets)})\n🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
    keyboard = []
    for ticket in tickets[:10]:
        texto += f"{formatear_ticket_resumen(ticket)}\n"
        keyboard.append([InlineKeyboardButton(
            f"🎫 Ver #{ticket['id']} - {ticket['titulo'][:25]}",
            callback_data=f"admin_ticket_ver_{ticket['id']}"
        )])
    
    if len(tickets) > 10:
        texto += f"\n... y {len(tickets)-10} más\n"
    
    texto += f"\n🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
    keyboard.append([InlineKeyboardButton("◀️ VOLVER", callback_data="admin_tickets")])
    
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

async def admin_ticket_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Muestra el detalle de un ticket para el admin (solo admins)"""
    query = update.callback_query
    await query.answer()
    
    user_id = str(query.from_user.id)
    if not es_admin(user_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return
    
    ticket_id = int(query.data.split("_")[3])
    ticket = obtener_ticket(ticket_id)
    if not ticket:
        await query.edit_message_text("❌ Ticket no encontrado.")
        return
    
    texto = formatear_ticket_completo(ticket)
    keyboard = [
        [InlineKeyboardButton("💬 IR AL CHAT", callback_data=f"ticket_chat_{ticket_id}")],
    ]
    if ticket["estado"] == "PENDIENTE":
        keyboard.insert(0, [
            InlineKeyboardButton("✅ ACEPTAR TICKET", callback_data=f"ticket_aceptar_{ticket_id}"),
            InlineKeyboardButton("❌ RECHAZAR", callback_data=f"ticket_rechazar_{ticket_id}")
        ])
    keyboard.append([InlineKeyboardButton("◀️ VOLVER", callback_data="admin_tickets")])
    
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

async def ticket_aceptar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin acepta un ticket pendiente (solo admins)"""
    query = update.callback_query
    await query.answer()
    
    admin_id = str(query.from_user.id)
    if not es_admin(admin_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return
    
    ticket_id = int(query.data.split("_")[2])
    admin_username = obtener_username(admin_id)
    
    ticket = obtener_ticket(ticket_id)
    if not ticket or ticket["estado"] != "PENDIENTE":
        await query.edit_message_text("❌ Ticket no válido o ya fue aceptado.")
        return
    
    aceptar_ticket(ticket_id, admin_id, admin_username)
    
    try:
        await context.bot.send_message(
            chat_id=ticket["user_id"],
            text=(
                f"✅ *¡TICKET ACEPTADO!*\n\n"
                f"🎫 Ticket #{ticket_id}\n"
                f"👑 Admin: @{admin_username}\n\n"
                f"Tu ticket ha sido aceptado. Ahora pueden chatear directamente.\n\n"
                f"Usa el botón para ir al chat:"
            ),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("💬 IR AL CHAT", callback_data=f"ticket_chat_{ticket_id}")
            ]])
        )
    except Exception as e:
        logger.error(f"Error notificando a usuario: {e}")
    
    await query.edit_message_text(
        f"✅ Ticket #{ticket_id} aceptado.\n\nAhora puedes chatear con @{ticket['username']}.",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("💬 IR AL CHAT", callback_data=f"ticket_chat_{ticket_id}")
        ]])
    )

async def ticket_rechazar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin rechaza un ticket pendiente (solo admins)"""
    query = update.callback_query
    await query.answer()
    
    admin_id = str(query.from_user.id)
    if not es_admin(admin_id):
        await query.answer("⛔ Acceso denegado.", show_alert=True)
        return
    
    ticket_id = int(query.data.split("_")[2])
    ticket = obtener_ticket(ticket_id)
    if not ticket:
        await query.edit_message_text("❌ Ticket no encontrado.")
        return
    
    user_id = ticket["user_id"]
    eliminar_ticket(ticket_id)
    
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"❌ *TICKET RECHAZADO*\n\nTicket #{ticket_id}\nTu ticket ha sido rechazado.\nPuedes crear uno nuevo si lo necesitas.",
            parse_mode="Markdown"
        )
    except Exception as e:
        logger.error(f"Error notificando a usuario: {e}")
    
    await query.edit_message_text(
        f"❌ Ticket #{ticket_id} rechazado y eliminado.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="admin_tickets")]])
    )

async def ticket_cerrar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cierra un ticket (usuario o admin)"""
    query = update.callback_query
    await query.answer()
    
    ticket_id = int(query.data.split("_")[2])
    user_id = query.from_user.id
    ticket = obtener_ticket(ticket_id)
    if not ticket:
        await query.edit_message_text("❌ Ticket no encontrado.")
        return
    
    es_usuario = ticket["user_id"] == user_id
    es_admin_user = es_admin(str(user_id))
    es_admin_ticket = ticket.get("admin_id") == user_id
    
    if not es_usuario and not es_admin_ticket and not es_admin_user:
        await query.answer("❌ No tienes permiso para cerrar este ticket.", show_alert=True)
        return
    
    otro_id = ticket["admin_id"] if es_usuario else ticket["user_id"]
    eliminar_ticket(ticket_id)
    
    if otro_id:
        try:
            await context.bot.send_message(
                chat_id=otro_id,
                text=f"🔒 *TICKET CERRADO*\n\nTicket #{ticket_id}\nHa sido cerrado por {'el usuario' if es_usuario else 'el administrador'}.",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error notificando: {e}")
    
    await query.edit_message_text(
        f"🔒 Ticket #{ticket_id} cerrado.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")]])
    )

# ========== MIS TICKETS (USUARIO) ==========

async def ticket_mis_tickets(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Muestra la lista de tickets del usuario"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    tickets = obtener_tickets_usuario(user_id)
    
    if not tickets:
        await query.edit_message_text(
            "📭 No tienes tickets activos.",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("➕ CREAR TICKET", callback_data="ticket_nuevo"),
                InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")
            ]])
        )
        return
    
    texto = f"🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n📋 *MIS TICKETS*\n🌀 ━━━━━━━━━━━━━━━━━━━ 🌀\n\n"
    keyboard = []
    for ticket in tickets:
        texto += f"{formatear_ticket_resumen(ticket)}\n"
        keyboard.append([InlineKeyboardButton(
            f"💬 Ticket #{ticket['id']}",
            callback_data=f"ticket_chat_{ticket['id']}"
        )])
    
    texto += f"\n🌀 ━━━━━━━━━━━━━━━━━━━ 🌀"
    keyboard.append([InlineKeyboardButton("➕ NUEVO TICKET", callback_data="ticket_nuevo")])
    keyboard.append([InlineKeyboardButton("◀️ VOLVER", callback_data="menu_tickets")])
    
    await query.edit_message_text(text=texto, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

# ========== CALLBACK CENTRAL ==========

async def callback_tickets(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manejador central de callbacks de tickets (solo para los que no son entry points de ConversationHandlers)"""
    query = update.callback_query
    data = query.data
    
    # Estos casos ya no deberían llegar porque el patrón en main.py los excluye,
    # pero los mantenemos por si acaso.
    if data == "ticket_nuevo":
        return await ticket_nuevo_inicio(update, context)
    if data.startswith("ticket_escribir_"):
        return await ticket_escribir(update, context)
    
    # Casos que sí son manejados por este callback
    if data == "menu_tickets":
        await menu_tickets_principal(update, context)
    elif data == "ticket_mis_tickets":
        await ticket_mis_tickets(update, context)
    elif data.startswith("ticket_chat_"):
        await ticket_chat(update, context)
    elif data.startswith("ticket_aceptar_"):
        await ticket_aceptar(update, context)
    elif data.startswith("ticket_rechazar_"):
        await ticket_rechazar(update, context)
    elif data.startswith("ticket_cerrar_"):
        await ticket_cerrar(update, context)
    elif data == "admin_tickets":
        await admin_tickets_panel(update, context)
    elif data.startswith("admin_tickets_"):
        await admin_tickets_listar(update, context)
    elif data.startswith("admin_ticket_ver_"):
        await admin_ticket_ver(update, context)
    else:
        await query.answer("Opción no válida", show_alert=True)
    
    return ConversationHandler.END

# ========== CONVERSATION HANDLERS ==========

# Configuramos per_message=False para que los MessageHandler sean rastreados correctamente
ticket_creacion_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(ticket_nuevo_inicio, pattern="^ticket_nuevo$")],
    states={
        TITULO_TICKET: [MessageHandler(filters.TEXT & ~filters.COMMAND, ticket_recibir_titulo)],
        DESCRIPCION_TICKET: [MessageHandler(filters.TEXT & ~filters.COMMAND, ticket_recibir_descripcion)],
    },
    fallbacks=[CommandHandler("cancelar", cancelar_ticket_conv)],
    name="ticket_creacion",
    persistent=False,
    per_message=False
)

ticket_chat_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(ticket_escribir, pattern="^ticket_escribir_")],
    states={CHAT_TICKET: [MessageHandler(filters.TEXT & ~filters.COMMAND, ticket_enviar_mensaje)]},
    fallbacks=[CommandHandler("cancelar", cancelar_ticket_conv)],
    name="ticket_chat",
    persistent=False,
    per_message=False
)

def get_conversation_handlers():
    """Devuelve los ConversationHandlers para tickets"""
    return [ticket_creacion_conv, ticket_chat_conv]

__all__ = [
    'callback_tickets',
    'get_conversation_handlers',
    'menu_tickets_principal',
    'admin_tickets_panel',
    'obtener_tickets_pendientes',
    'obtener_tickets_en_curso',
]

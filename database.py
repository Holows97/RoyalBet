# database.py
import json
import os
import shutil
import logging
import random
import base64
import time
from datetime import datetime
import requests
from config import DATA_DIR, GITHUB_TOKEN, GITHUB_OWNER, GITHUB_REPO, GITHUB_SYNC, GITHUB_BASE_PATH

logger = logging.getLogger(__name__)

# ========== PERSISTENCIA HÍBRIDA (LOCAL / GITHUB) ==========

USAR_GITHUB = GITHUB_SYNC and GITHUB_TOKEN and GITHUB_OWNER and GITHUB_REPO
HEADERS = {"Accept": "application/vnd.github.v3+json"}
if GITHUB_TOKEN:
    HEADERS["Authorization"] = f"token {GITHUB_TOKEN}"

def _get_file_from_github(path):
    """Obtiene un archivo desde GitHub. Retorna (contenido, sha) o (None, None) si no existe."""
    if not USAR_GITHUB:
        return None, None
    url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/contents/{path}"
    try:
        r = requests.get(url, headers=HEADERS)
        if r.status_code == 200:
            data = r.json()
            content = base64.b64decode(data["content"]).decode("utf-8")
            return content, data.get("sha")
        if r.status_code == 404:
            return None, None
        r.raise_for_status()
    except Exception as e:
        logger.error(f"Error al leer {path} desde GitHub: {e}")
        return None, None
    return None, None

def _put_file_to_github(path, content_str, sha=None, message=None):
    """Guarda un archivo en GitHub. Retorna True si tuvo éxito."""
    if not USAR_GITHUB:
        return False
    url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/contents/{path}"
    b64 = base64.b64encode(content_str.encode("utf-8")).decode("utf-8")
    payload = {
        "message": message or f"Update {path} by bot {int(time.time())}",
        "content": b64,
    }
    if sha:
        payload["sha"] = sha
    try:
        r = requests.put(url, headers=HEADERS, json=payload)
        if r.status_code in (200, 201):
            return True
        r.raise_for_status()
    except Exception as e:
        logger.error(f"Error al guardar {path} en GitHub: {e}")
        return False
    return False

def load_json(filename, default=None):
    """
    Carga un archivo JSON desde el origen (local o GitHub).
    Si no existe, retorna default (por defecto {}).
    """
    if default is None:
        default = {}
    if USAR_GITHUB:
        path = GITHUB_BASE_PATH + filename
        content, sha = _get_file_from_github(path)
        if content is not None:
            try:
                return json.loads(content), sha
            except json.JSONDecodeError:
                logger.error(f"Error decodificando {filename} desde GitHub")
                return default, None
        return default, None
    else:
        filepath = os.path.join(DATA_DIR, filename)
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    return json.load(f), None
            except (json.JSONDecodeError, IOError) as e:
                logger.error(f"Error leyendo {filename} local: {e}")
                return default, None
        return default, None

def save_json(filename, data, sha=None, message=None):
    """
    Guarda un archivo JSON en el origen (local o GitHub).
    Retorna True si éxito.
    """
    if USAR_GITHUB:
        path = GITHUB_BASE_PATH + filename
        content_str = json.dumps(data, ensure_ascii=False, indent=2)
        return _put_file_to_github(path, content_str, sha=sha, message=message)
    else:
        filepath = os.path.join(DATA_DIR, filename)
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            return True
        except IOError as e:
            logger.error(f"Error guardando {filename} local: {e}")
            return False

# ========== ARCHIVOS LOCALES (rutas) ==========
USUARIOS_FILE = os.path.join(DATA_DIR, "usuarios.json")
ADMINS_FILE = os.path.join(DATA_DIR, "admins.json")
COMPRAS_FILE = os.path.join(DATA_DIR, "compras.json")
RETIROS_FILE = os.path.join(DATA_DIR, "retiros.json")
BANCO_FILE = os.path.join(DATA_DIR, "banco.json")
HISTORIAL_BANCO_FILE = os.path.join(DATA_DIR, "historial_banco.json")
CAMBIOS_FILE = os.path.join(DATA_DIR, "cambios_datos.json")

# ========== USUARIOS ==========
def cargar_usuarios():
    data, _ = load_json("usuarios.json", default={})
    return data

def guardar_usuarios(data):
    _, sha = load_json("usuarios.json", default={})
    return save_json("usuarios.json", data, sha=sha)

def obtener_perfil(user_id):
    usuarios = cargar_usuarios()
    return usuarios.get(str(user_id))

def guardar_perfil(user_id, datos):
    usuarios = cargar_usuarios()
    usuarios[str(user_id)] = datos
    guardar_usuarios(usuarios)

def obtener_todos_usuarios():
    usuarios = cargar_usuarios()
    return list(usuarios.values())

# ========== ADMINISTRADORES ==========
def cargar_admins():
    data, _ = load_json("admins.json", default={"admins": []})
    return [str(a) for a in data.get("admins", [])]

def guardar_admins(admins_list):
    data = {"admins": [str(a) for a in admins_list]}
    _, sha = load_json("admins.json", default={"admins": []})
    return save_json("admins.json", data, sha=sha)

def obtener_admins():
    return cargar_admins()

def es_admin(user_id):
    return str(user_id) in obtener_admins()

def agregar_admin(user_id):
    user_id = str(user_id)
    admins = cargar_admins()
    if user_id in admins:
        return False
    admins.append(user_id)
    guardar_admins(admins)
    logger.info(f"👑 Nuevo administrador agregado: {user_id}")
    return True

def eliminar_admin(user_id):
    user_id = str(user_id)
    admins = cargar_admins()
    if user_id not in admins:
        return False
    if len(admins) <= 1:
        return False
    admins.remove(user_id)
    guardar_admins(admins)
    return True

def asegurar_primer_admin():
    admins = obtener_admins()
    if not admins:
        usuarios = cargar_usuarios()
        if usuarios:
            primer_user_id = list(usuarios.keys())[0]
            agregar_admin(primer_user_id)
            logger.info(f"👑 Primer admin asignado: {primer_user_id}")
            return True
    return False

# ========== COMPRAS ==========
def obtener_compras():
    data, _ = load_json("compras.json", default={"solicitudes": []})
    return data

def guardar_compras(data):
    _, sha = load_json("compras.json", default={"solicitudes": []})
    return save_json("compras.json", data, sha=sha)

def crear_solicitud_compra(usuario_id, usuario_nombre, monto_fichas, tarjeta_usuario, telefono_usuario):
    compras = obtener_compras()
    solicitud_id = f"compra_{int(datetime.now().timestamp())}_{random.randint(1000, 9999)}"
    nueva = {
        "id": solicitud_id,
        "usuario_id": usuario_id,
        "usuario_nombre": usuario_nombre,
        "monto_fichas": monto_fichas,
        "estado": "pendiente",
        "admin_asignado": None,
        "fecha_solicitud": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tarjeta_usuario": tarjeta_usuario,
        "telefono_usuario": telefono_usuario,
        "foto_id": None,
        "fecha_confirmacion": None
    }
    compras["solicitudes"].append(nueva)
    guardar_compras(compras)
    return nueva

def obtener_solicitud_por_id(solicitud_id):
    compras = obtener_compras()
    for s in compras["solicitudes"]:
        if s.get("id") == solicitud_id:
            return s
    return None

def actualizar_solicitud(solicitud_id, datos):
    compras = obtener_compras()
    for idx, s in enumerate(compras["solicitudes"]):
        if s.get("id") == solicitud_id:
            compras["solicitudes"][idx].update(datos)
            guardar_compras(compras)
            return True
    return False

def obtener_solicitudes_pendientes():
    compras = obtener_compras()
    return [s for s in compras["solicitudes"] if s.get("estado") in ["pendiente", "en_proceso", "esperando_foto", "foto_enviada"]]

def obtener_solicitudes_usuario(usuario_id):
    compras = obtener_compras()
    return [s for s in compras["solicitudes"] if s.get("usuario_id") == usuario_id]

# ========== RETIROS ==========
def obtener_retiros():
    data, _ = load_json("retiros.json", default={"solicitudes": []})
    return data

def guardar_retiros(data):
    _, sha = load_json("retiros.json", default={"solicitudes": []})
    return save_json("retiros.json", data, sha=sha)

def crear_solicitud_retiro(usuario_id, usuario_nombre, monto_fichas, tarjeta_usuario, telefono_usuario):
    retiros = obtener_retiros()
    solicitud_id = f"retiro_{int(datetime.now().timestamp())}_{random.randint(1000, 9999)}"
    nueva = {
        "id": solicitud_id,
        "usuario_id": usuario_id,
        "usuario_nombre": usuario_nombre,
        "monto_fichas": monto_fichas,
        "estado": "pendiente",
        "admin_asignado": None,
        "fecha_solicitud": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tarjeta_usuario": tarjeta_usuario,
        "telefono_usuario": telefono_usuario,
        "foto_id": None,
        "fecha_confirmacion": None
    }
    retiros["solicitudes"].append(nueva)
    guardar_retiros(retiros)
    return nueva

def obtener_solicitud_retiro_por_id(solicitud_id):
    retiros = obtener_retiros()
    for s in retiros["solicitudes"]:
        if s.get("id") == solicitud_id:
            return s
    return None

def actualizar_solicitud_retiro(solicitud_id, datos):
    retiros = obtener_retiros()
    for idx, s in enumerate(retiros["solicitudes"]):
        if s.get("id") == solicitud_id:
            retiros["solicitudes"][idx].update(datos)
            guardar_retiros(retiros)
            return True
    return False

def obtener_solicitudes_retiro_pendientes():
    retiros = obtener_retiros()
    return [s for s in retiros["solicitudes"] if s.get("estado") in ["pendiente", "en_proceso", "esperando_foto", "foto_enviada"]]

def obtener_solicitudes_retiro_usuario(usuario_id):
    retiros = obtener_retiros()
    return [s for s in retiros["solicitudes"] if s.get("usuario_id") == usuario_id]

# ========== TOTALES PARA EL USUARIO ==========
def obtener_total_compras_usuario(usuario_id):
    compras = obtener_compras()
    total = 0
    for s in compras["solicitudes"]:
        if s.get("usuario_id") == usuario_id and s.get("estado") == "completada":
            total += s.get("monto_fichas", 0)
    return total

def obtener_total_retiros_usuario(usuario_id):
    retiros = obtener_retiros()
    total = 0
    for s in retiros["solicitudes"]:
        if s.get("usuario_id") == usuario_id and s.get("estado") == "completada":
            total += s.get("monto_fichas", 0)
    return total

# ========== HISTORIAL COMBINADO (completadas) ==========
def obtener_historial_usuario(usuario_id, limite=20, offset=0):
    resultado = []
    
    compras = obtener_compras()
    for s in compras["solicitudes"]:
        if s.get("usuario_id") == usuario_id and s.get("estado") == "completada":
            resultado.append({
                "tipo": "compra",
                "id": s.get("id", ""),
                "monto_fichas": s.get("monto_fichas", 0),
                "estado": s.get("estado", ""),
                "fecha": s.get("fecha_confirmacion") or s.get("fecha_solicitud", ""),
                "admin_nombre": s.get("admin_nombre", "Admin"),
                "admin_id": s.get("admin_asignado", ""),
                "usuario_nombre": s.get("usuario_nombre", ""),
                "usuario_id": s.get("usuario_id", "")
            })
    
    retiros = obtener_retiros()
    for s in retiros["solicitudes"]:
        if s.get("usuario_id") == usuario_id and s.get("estado") == "completada":
            resultado.append({
                "tipo": "retiro",
                "id": s.get("id", ""),
                "monto_fichas": s.get("monto_fichas", 0),
                "estado": s.get("estado", ""),
                "fecha": s.get("fecha_confirmacion") or s.get("fecha_solicitud", ""),
                "admin_nombre": s.get("admin_nombre", "Admin"),
                "admin_id": s.get("admin_asignado", ""),
                "usuario_nombre": s.get("usuario_nombre", ""),
                "usuario_id": s.get("usuario_id", "")
            })
    
    resultado.sort(key=lambda x: x.get("fecha", ""), reverse=True)
    total = len(resultado)
    resultado = resultado[offset:offset + limite]
    return resultado, total

def obtener_solicitudes_activas_usuario(usuario_id):
    activas = []
    estados_no_finalizados = ["pendiente", "en_proceso", "esperando_foto", "foto_enviada"]
    
    compras = obtener_compras()
    for s in compras["solicitudes"]:
        if s.get("usuario_id") == usuario_id and s.get("estado") in estados_no_finalizados:
            activas.append({
                "tipo": "compra",
                "id": s.get("id", ""),
                "monto_fichas": s.get("monto_fichas", 0),
                "estado": s.get("estado", ""),
                "fecha": s.get("fecha_solicitud", ""),
                "admin_id": s.get("admin_asignado", ""),
                "usuario_nombre": s.get("usuario_nombre", ""),
                "tarjeta": s.get("tarjeta_usuario", ""),
                "telefono": s.get("telefono_usuario", "")
            })
    
    retiros = obtener_retiros()
    for s in retiros["solicitudes"]:
        if s.get("usuario_id") == usuario_id and s.get("estado") in estados_no_finalizados:
            activas.append({
                "tipo": "retiro",
                "id": s.get("id", ""),
                "monto_fichas": s.get("monto_fichas", 0),
                "estado": s.get("estado", ""),
                "fecha": s.get("fecha_solicitud", ""),
                "admin_id": s.get("admin_asignado", ""),
                "usuario_nombre": s.get("usuario_nombre", ""),
                "tarjeta": s.get("tarjeta_usuario", ""),
                "telefono": s.get("telefono_usuario", "")
            })
    
    activas.sort(key=lambda x: x.get("fecha", ""), reverse=True)
    return activas

# ========== INICIALIZACIÓN ==========
if not os.path.exists(ADMINS_FILE) and not USAR_GITHUB:
    guardar_admins([])
asegurar_primer_admin()

# ========== BANCO ==========
def cargar_banco():
    data, _ = load_json("banco.json", default={})
    return data

def guardar_banco(data):
    _, sha = load_json("banco.json", default={})
    return save_json("banco.json", data, sha=sha)

def cargar_historial_banco():
    data, _ = load_json("historial_banco.json", default={"movimientos": []})
    return data

def guardar_historial_banco(data):
    _, sha = load_json("historial_banco.json", default={"movimientos": []})
    return save_json("historial_banco.json", data, sha=sha)

def obtener_saldo_admin(admin_id):
    data = cargar_banco()
    perfil = data.get(str(admin_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    return perfil.get("recibido", 0) - perfil.get("retirado", 0)

def obtener_recibido_admin(admin_id):
    data = cargar_banco()
    return data.get(str(admin_id), {}).get("recibido", 0)

def obtener_retirado_admin(admin_id):
    data = cargar_banco()
    return data.get(str(admin_id), {}).get("retirado", 0)

def obtener_fondo_admin(admin_id):
    data = cargar_banco()
    return data.get(str(admin_id), {}).get("fondo", 0)

def obtener_total_disponible_admin(admin_id):
    return obtener_saldo_admin(admin_id) + obtener_fondo_admin(admin_id)

def registrar_ingreso(admin_id, monto):
    data = cargar_banco()
    admin_data = data.get(str(admin_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    admin_data["recibido"] += monto
    data[str(admin_id)] = admin_data
    guardar_banco(data)

def registrar_egreso(admin_id, monto):
    data = cargar_banco()
    admin_data = data.get(str(admin_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    admin_data["retirado"] += monto
    data[str(admin_id)] = admin_data
    guardar_banco(data)

def agregar_fondo_admin(admin_id, monto):
    data = cargar_banco()
    admin_data = data.get(str(admin_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    admin_data["fondo"] = admin_data.get("fondo", 0) + monto
    data[str(admin_id)] = admin_data
    guardar_banco(data)
    return True

def transferir_con_fondo(origen_id, destino_id, monto):
    saldo_origen = obtener_saldo_admin(origen_id)
    fondo_origen = obtener_fondo_admin(origen_id)
    total_disponible = saldo_origen + fondo_origen

    if total_disponible < monto:
        return False, "Saldo insuficiente", 0, 0

    descuento_saldo = min(monto, saldo_origen)
    descuento_fondo = monto - descuento_saldo

    data = cargar_banco()

    admin_origen = data.get(str(origen_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    admin_origen["retirado"] += descuento_saldo
    admin_origen["fondo"] = admin_origen.get("fondo", 0) - descuento_fondo
    data[str(origen_id)] = admin_origen

    admin_destino = data.get(str(destino_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    admin_destino["recibido"] += descuento_saldo
    admin_destino["fondo"] = admin_destino.get("fondo", 0) + descuento_fondo
    data[str(destino_id)] = admin_destino

    guardar_banco(data)
    return True, "Transferencia exitosa", descuento_saldo, descuento_fondo

def extraer_dinero(admin_id, monto):
    saldo = obtener_saldo_admin(admin_id)
    fondo = obtener_fondo_admin(admin_id)
    total = saldo + fondo

    if total < monto:
        return False, "Saldo insuficiente", 0, 0

    descuento_saldo = min(monto, saldo)
    descuento_fondo = monto - descuento_saldo

    data = cargar_banco()
    admin_data = data.get(str(admin_id), {"recibido": 0, "retirado": 0, "fondo": 0})
    admin_data["retirado"] += descuento_saldo
    admin_data["fondo"] = admin_data.get("fondo", 0) - descuento_fondo
    data[str(admin_id)] = admin_data
    guardar_banco(data)

    return True, "Extracción exitosa", descuento_saldo, descuento_fondo

def registrar_movimiento_banco(tipo, origen_id, origen_nombre, destino_id, destino_nombre, monto, detalle, descuento_saldo=0, descuento_fondo=0):
    historial = cargar_historial_banco()
    movimiento = {
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tipo": tipo,
        "origen_id": str(origen_id),
        "origen_nombre": origen_nombre,
        "destino_id": str(destino_id) if destino_id else None,
        "destino_nombre": destino_nombre if destino_nombre else None,
        "monto": monto,
        "detalle": detalle,
        "descuento_saldo": descuento_saldo,
        "descuento_fondo": descuento_fondo
    }
    historial["movimientos"].insert(0, movimiento)
    if len(historial["movimientos"]) > 100:
        historial["movimientos"] = historial["movimientos"][:100]
    guardar_historial_banco(historial)

def obtener_historial_banco(limite=30, offset=0):
    historial = cargar_historial_banco()
    movimientos = historial.get("movimientos", [])
    total = len(movimientos)
    movimientos_paginados = movimientos[offset:offset+limite]
    return movimientos_paginados, total

# ========== CAMBIOS DE DATOS ==========
def cargar_cambios():
    data, _ = load_json("cambios_datos.json", default={"solicitudes": []})
    return data

def guardar_cambios(data):
    _, sha = load_json("cambios_datos.json", default={"solicitudes": []})
    return save_json("cambios_datos.json", data, sha=sha)

def crear_solicitud_cambio(usuario_id, usuario_nombre, usuario_username, datos_actuales, datos_nuevos):
    data = cargar_cambios()
    solicitud_id = f"cambio_{int(datetime.now().timestamp())}_{random.randint(1000, 9999)}"
    solicitud = {
        "id": solicitud_id,
        "usuario_id": usuario_id,
        "usuario_nombre": usuario_nombre,
        "usuario_username": usuario_username,
        "datos_actuales": datos_actuales,
        "datos_nuevos": datos_nuevos,
        "estado": "pendiente",
        "admin_asignado": None,
        "fecha_solicitud": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "fecha_procesamiento": None
    }
    data["solicitudes"].append(solicitud)
    guardar_cambios(data)
    return solicitud

def obtener_solicitudes_cambio_pendientes():
    data = cargar_cambios()
    return [s for s in data["solicitudes"] if s.get("estado") == "pendiente"]

def obtener_solicitud_cambio_por_id(solicitud_id):
    data = cargar_cambios()
    for s in data["solicitudes"]:
        if s.get("id") == solicitud_id:
            return s
    return None

def actualizar_solicitud_cambio(solicitud_id, datos):
    data = cargar_cambios()
    for idx, s in enumerate(data["solicitudes"]):
        if s.get("id") == solicitud_id:
            data["solicitudes"][idx].update(datos)
            guardar_cambios(data)
            return True
    return False

def obtener_historial_cambios_usuario(usuario_id, limite=10):
    data = cargar_cambios()
    solicitudes = [s for s in data["solicitudes"] if s.get("usuario_id") == usuario_id]
    solicitudes.sort(key=lambda x: x.get("fecha_solicitud", ""), reverse=True)
    return solicitudes[:limite]

def guardar_contrasena_retiro(user_id, password):
    perfil = obtener_perfil(user_id)
    if perfil:
        perfil["password_retiro"] = password
        guardar_perfil(user_id, perfil)
        return True
    return False

def obtener_contrasena_retiro(user_id):
    perfil = obtener_perfil(user_id)
    return perfil.get("password_retiro") if perfil else None

# ========== ELIMINAR USUARIO ==========
def eliminar_perfil(user_id):
    usuarios = cargar_usuarios()
    if str(user_id) in usuarios:
        del usuarios[str(user_id)]
        guardar_usuarios(usuarios)
        return True
    return False

def eliminar_solicitudes_usuario(user_id):
    compras = obtener_compras()
    compras["solicitudes"] = [s for s in compras["solicitudes"] if s.get("usuario_id") != str(user_id)]
    guardar_compras(compras)
    retiros = obtener_retiros()
    retiros["solicitudes"] = [s for s in retiros["solicitudes"] if s.get("usuario_id") != str(user_id)]
    guardar_retiros(retiros)
    cambios = cargar_cambios()
    cambios["solicitudes"] = [s for s in cambios["solicitudes"] if s.get("usuario_id") != str(user_id)]
    guardar_cambios(cambios)

# ========== NOTICIAS ==========
def cargar_noticias():
    data, _ = load_json("noticias.json", default={
        "activa": False,
        "titulo": "",
        "mensaje": "",
        "color": "🔴",
        "fecha_publicacion": "",
        "publicado_por": 0,
        "username_admin": "",
        "historial": [],
        "mensaje_grupo_id": None,
        "chat_grupo_id": None
    })
    return data

def guardar_noticias(data):
    _, sha = load_json("noticias.json", default={
        "activa": False,
        "titulo": "",
        "mensaje": "",
        "color": "🔴",
        "fecha_publicacion": "",
        "publicado_por": 0,
        "username_admin": "",
        "historial": [],
        "mensaje_grupo_id": None,
        "chat_grupo_id": None
    })
    return save_json("noticias.json", data, sha=sha)

# ========== TICKETS ==========
def cargar_tickets():
    data, _ = load_json("tickets.json", default={"tickets": {}, "ultimo_id": 0})
    return data

def guardar_tickets(data):
    _, sha = load_json("tickets.json", default={"tickets": {}, "ultimo_id": 0})
    return save_json("tickets.json", data, sha=sha)

def obtener_ticket(ticket_id):
    """Obtiene un ticket por su ID."""
    data = cargar_tickets()
    return data["tickets"].get(str(ticket_id))

def guardar_ticket(ticket_id, ticket_data):
    """Guarda/actualiza un ticket específico."""
    data = cargar_tickets()
    data["tickets"][str(ticket_id)] = ticket_data
    return guardar_tickets(data)

def eliminar_ticket(ticket_id):
    """Elimina un ticket por su ID."""
    data = cargar_tickets()
    if str(ticket_id) in data["tickets"]:
        del data["tickets"][str(ticket_id)]
        return guardar_tickets(data)
    return False

def crear_ticket(user_id, username, titulo, descripcion):
    """Crea un nuevo ticket y lo persiste."""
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
    """Marca un ticket pendiente como EN_CURSO y lo asigna a un admin."""
    ticket = obtener_ticket(ticket_id)
    if not ticket or ticket.get("estado") != "PENDIENTE":
        return False

    ticket["estado"] = "EN_CURSO"
    ticket["admin_id"] = admin_id
    ticket["admin_username"] = admin_username
    ticket["fecha_aceptacion"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return guardar_ticket(ticket_id, ticket)

def agregar_mensaje_ticket(ticket_id, de, texto):
    """Agrega un mensaje al chat del ticket."""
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
    """Devuelve todos los tickets en estado PENDIENTE."""
    data = cargar_tickets()
    pendientes = []
    for tid, ticket in data["tickets"].items():
        if ticket.get("estado") == "PENDIENTE":
            ticket["id"] = int(tid)
            pendientes.append(ticket)
    return pendientes

def obtener_tickets_en_curso():
    """Devuelve todos los tickets en estado EN_CURSO."""
    data = cargar_tickets()
    en_curso = []
    for tid, ticket in data["tickets"].items():
        if ticket.get("estado") == "EN_CURSO":
            ticket["id"] = int(tid)
            en_curso.append(ticket)
    return en_curso

# ========== HISTORIAL COMPRAS ==========
def cargar_historial_compras():
    data, _ = load_json("historial_compras.json", default={"registros": []})
    return data

def guardar_historial_compras(data):
    _, sha = load_json("historial_compras.json", default={"registros": []})
    return save_json("historial_compras.json", data, sha=sha)

def agregar_registro_historial_compra(usuario_id, usuario_nombre, usuario_username,
                                       admin_id, admin_nombre, monto_fichas):
    """Añade un registro al historial de compras completadas."""
    historial = cargar_historial_compras()
    registro = {
        "usuario_id": usuario_id,
        "usuario_nombre": usuario_nombre,
        "usuario_username": usuario_username,
        "admin_id": admin_id,
        "admin_nombre": admin_nombre,
        "monto_fichas": monto_fichas,
        "fecha_confirmacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    historial["registros"].append(registro)
    guardar_historial_compras(historial)
    return registro

# ========== HISTORIAL RETIROS ==========
def cargar_historial_retiros():
    data, _ = load_json("historial_retiros.json", default={"registros": []})
    return data

def guardar_historial_retiros(data):
    _, sha = load_json("historial_retiros.json", default={"registros": []})
    return save_json("historial_retiros.json", data, sha=sha)

def agregar_registro_historial_retiro(usuario_id, usuario_nombre, usuario_username,
                                       admin_id, admin_nombre, monto_fichas):
    """Añade un registro al historial de retiros completados."""
    historial = cargar_historial_retiros()
    registro = {
        "usuario_id": usuario_id,
        "usuario_nombre": usuario_nombre,
        "usuario_username": usuario_username,
        "admin_id": admin_id,
        "admin_nombre": admin_nombre,
        "monto_fichas": monto_fichas,
        "fecha_confirmacion": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    historial["registros"].append(registro)
    guardar_historial_retiros(historial)
    return registro

# ========== FICHAS ==========
def cargar_fichas():
    data, _ = load_json("fichas.json", default={})
    return data

def guardar_fichas(data):
    _, sha = load_json("fichas.json", default={})
    return save_json("fichas.json", data, sha=sha)

def obtener_fichas_usuario(user_id):
    data = cargar_fichas()
    return data.get(str(user_id))
# config.py
import os

# ========== TOKEN DEL BOT ==========
TOKEN = os.environ.get("TOKEN")
if not TOKEN:
    raise RuntimeError("La variable de entorno TOKEN no está definida.")

# ========== RUTAS ==========
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_DIR = os.path.join(BASE_DIR, "log")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

# ========== SEÑAL DE REINICIO ==========
REBOOT_SIGNAL_FILE = os.path.join(BASE_DIR, "royalbet_reboot.signal")

# ============================================================
# 📢 NOTIFICACIONES AL GRUPO CON TÓPICOS ESPECÍFICOS
# ============================================================

# ID DEL GRUPO (DEBE SER NEGATIVO PARA GRUPOS)
GRUPO_NOTIFICACIONES_ID = os.environ.get("GRUPO_NOTIFICACIONES_ID")

# 📌 ID DE CADA TÓPICO (THREAD) DENTRO DEL GRUPO
TOPICO_CONFIRMACION_COMPRA = 58    # Para confirmaciones de compra
TOPICO_CONFIRMACION_RETIRO = 34    # Para confirmaciones de retiro
TOPICO_NOTICIAS = 6               # Para noticias oficiales

# ============================================================
# PERSISTENCIA EN GITHUB
# ============================================================
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_OWNER = os.environ.get("GITHUB_OWNER")
GITHUB_REPO = os.environ.get("GITHUB_REPO")
GITHUB_SYNC = os.environ.get("GITHUB_SYNC", "false").lower() == "true"
GITHUB_BASE_PATH = os.environ.get("GITHUB_BASE_PATH", "data/")

# ============================================================
# WEBHOOK (para mantener activo en Render)
# ============================================================
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")   # Ej: "https://tu-bot.onrender.com"
PORT = int(os.environ.get("PORT", "8443"))
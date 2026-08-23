# modules/notificaciones.py
import logging
from telegram import Bot
from telegram.error import TelegramError
from config import GRUPO_NOTIFICACIONES_ID

logger = logging.getLogger(__name__)

async def enviar_notificacion(
    bot: Bot,
    mensaje: str,
    topic_id: int = None,
    parse_mode: str = "HTML",
    reply_markup = None,
    **kwargs
):
    """
    Envía un mensaje al grupo configurado, opcionalmente a un tópico.
    
    Args:
        bot: Instancia del bot de Telegram.
        mensaje: Texto del mensaje.
        topic_id: ID del tópico (thread). Si es None, va al grupo general.
        parse_mode: 'HTML' o 'Markdown'.
        reply_markup: Teclado inline opcional.
        **kwargs: Argumentos adicionales para send_message.
    
    Returns:
        Message o None si falla.
    """
    if not GRUPO_NOTIFICACIONES_ID:
        logger.error("❌ GRUPO_NOTIFICACIONES_ID no configurado en config.py")
        return None

    try:
        msg = await bot.send_message(
            chat_id=GRUPO_NOTIFICACIONES_ID,
            text=mensaje,
            parse_mode=parse_mode,
            message_thread_id=topic_id,
            reply_markup=reply_markup,
            **kwargs
        )
        logger.info(f"📨 Notificación enviada: topic={topic_id}, msg_id={msg.message_id}")
        return msg
    except TelegramError as e:
        logger.error(f"❌ Error al enviar notificación: {e}")
        return None

"""Comunicación con Telegram mediante la Bot API (solo peticiones HTTP, sin librerías extra)."""
import json

import requests

from . import config

LIMITE_MENSAJE = 4000          # Telegram acepta hasta 4096 caracteres por mensaje


def _url(metodo):
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN (créalo con @BotFather).")
    return f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{metodo}"


class ErrorTelegram(requests.RequestException):
    """Error de red sin la URL: la URL de Telegram contiene el token del bot."""


def _pedir(verbo, metodo, **opciones):
    url = _url(metodo)
    try:
        return getattr(requests, verbo)(url, **opciones).json()
    except (requests.RequestException, ValueError) as error:
        raise ErrorTelegram(f"Falló la conexión con Telegram en {metodo} ({type(error).__name__})") from None


def _exigir_ok(datos):
    if not datos.get("ok"):
        raise RuntimeError(f"Telegram rechazó el mensaje: {datos.get('description')}")
    return datos


def enviar(chat_id, texto):
    return _exigir_ok(_pedir("post", "sendMessage",
                             data={"chat_id": chat_id, "text": texto[:LIMITE_MENSAJE]}, timeout=20))


def pedir_respuesta(chat_id, texto):
    """Mensaje que abre el teclado en modo respuesta (para pedir el ticker)."""
    return _exigir_ok(_pedir("post", "sendMessage", timeout=20, data={
        "chat_id": chat_id, "text": texto, "reply_markup": json.dumps({"force_reply": True})}))


def enviar_botones(chat_id, texto, filas):
    """filas: [[(etiqueta, dato), …], …] → botones debajo del mensaje."""
    teclado = [[{"text": etiqueta, "callback_data": dato} for etiqueta, dato in fila] for fila in filas]
    return _exigir_ok(_pedir("post", "sendMessage", timeout=20, data={
        "chat_id": chat_id, "text": texto, "reply_markup": json.dumps({"inline_keyboard": teclado})}))


def confirmar_boton(callback_id):
    """Quita el relojito del botón. Si la pulsación ya es vieja, Telegram lo rechaza y no importa."""
    _pedir("post", "answerCallbackQuery", data={"callback_query_id": callback_id}, timeout=20)


def enviar_documento(chat_id, nombre, contenido):
    return _exigir_ok(_pedir("post", "sendDocument", data={"chat_id": chat_id},
                             files={"document": (nombre, contenido, "application/pdf")}, timeout=60))


def publicar_menu(comandos):
    """Registra el menú de comandos (botón ☰ de Telegram)."""
    lista = [{"command": c, "description": d} for c, d in comandos]
    return _exigir_ok(_pedir("post", "setMyCommands", data={"commands": json.dumps(lista)}, timeout=20))


def verificar_bot():
    """Devuelve el @usuario del bot o lanza un error claro si el token es inválido."""
    datos = _pedir("get", "getMe", timeout=20)
    if not datos.get("ok"):
        raise RuntimeError("Token de Telegram inválido. Revísalo con @BotFather.")
    return datos["result"]["username"]


def preparar_polling():
    """Quita un webhook previo; si existe, getUpdates no funciona."""
    _pedir("get", "deleteWebhook", timeout=20)


def obtener_mensajes(offset=None, espera=0):
    """Mensajes pendientes. Telegram los guarda hasta 24 h si nadie los lee."""
    parametros = {"timeout": espera, "allowed_updates": json.dumps(["message", "callback_query"])}
    if offset is not None:
        parametros["offset"] = offset
    datos = _pedir("get", "getUpdates", params=parametros, timeout=espera + 15)
    if not datos.get("ok"):
        raise RuntimeError(f"getUpdates falló: {datos.get('description')}")
    return datos["result"]


def confirmar_leidos(ultimo_update_id):
    """Marca como leídos todos los mensajes hasta ese id, para no procesarlos dos veces."""
    obtener_mensajes(offset=ultimo_update_id + 1)


def chat_autorizado(chat_id):
    """Solo TELEGRAM_CHAT_ID puede usar el bot; sin configurarlo, nadie."""
    return bool(config.TELEGRAM_CHAT_ID) and str(chat_id) == config.TELEGRAM_CHAT_ID

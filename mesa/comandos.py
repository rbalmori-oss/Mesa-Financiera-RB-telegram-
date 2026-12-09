"""Interpreta los mensajes de Telegram (lo comparten el bot por horario, el continuo y la revisión única)."""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import config
from .agentes import agente_recolector
from .datos import historial_yahoo
from .pipeline import normalizar_ticker, pipeline
from .telegram_io import chat_autorizado, enviar, enviar_documento, pedir_respuesta

MENU = [
    ("menu", "Ver las opciones"),
    ("analiza", "Análisis con los 3 agentes: /analiza AAPL"),
    ("precio", "Cotización rápida: /precio AAPL"),
    ("pdf", "Reporte en PDF: /pdf AAPL"),
    ("estado", "Modo, fuente de datos y horario"),
]
CON_TICKER = ("/analiza", "/precio", "/pdf")
PREGUNTA = "Escribe el ticker para {} (ejemplo: AAPL)"
PATRON_PREGUNTA = re.compile(r"Escribe el ticker para (/analiza|/precio|/pdf)\b")

AYUDA = ("🤖 Mesa Financiera de 3 agentes\n"
         + "\n".join(f"/{c} · {d}" for c, d in MENU)
         + "\nBatuta dirige: Iris (datos) → Euler (análisis) → Vera (nota)")


_consumo = {"dia": None, "usados": 0}


def consumo_de_hoy():
    hoy = datetime.now(ZoneInfo(config.ZONA)).date()
    if _consumo["dia"] != hoy:
        _consumo.update(dia=hoy, usados=0)
    return _consumo["usados"]


def apartar_uso_ia(comando):
    """True si se puede atender. Cuenta solo lo que gasta IA; se reinicia cada día o al reiniciar el bot."""
    gasta = not config.MODO_SIMULACION and (comando != "/precio" or config.FUENTE_DATOS == "alphavantage")
    if not gasta:
        return True
    if consumo_de_hoy() >= config.MAX_IA_POR_NOCHE:
        return False
    _consumo["usados"] += 1
    return True


def interpretar(mensaje):
    """Devuelve (comando, argumento). Entiende '/pdf@mi_bot AAPL' y la respuesta a la pregunta del ticker."""
    texto = (mensaje.get("text") or "").strip()
    partes = texto.split()
    if not partes:
        return "", ""
    if partes[0].startswith("/"):
        return partes[0].split("@")[0].lower(), partes[1] if len(partes) > 1 else ""
    previo = mensaje.get("reply_to_message") or {}
    pregunta = PATRON_PREGUNTA.match(previo.get("text") or "")
    if pregunta and (previo.get("from") or {}).get("is_bot"):
        return pregunta.group(1), partes[0]
    return "", ""


def texto_estado():
    modo = "SIMULACIÓN (datos ficticios)" if config.MODO_SIMULACION else "REAL"
    return (f"⚙️ Estado\nModo: {modo}\nFuente: {config.nombre_fuente()}\n"
            f"Horario automático: {config.HORA_INICIO}:00 a {config.HORA_FIN}:00 ({config.ZONA})\n"
            f"Análisis con IA hoy: {consumo_de_hoy()} de {config.MAX_IA_POR_NOCHE}")


def historial_demo():
    hoy = date.today()
    return [(hoy - timedelta(days=365 - d), round(120 + 30 * (d / 365) + (d % 29) / 4, 2))
            for d in range(0, 366, 5)]


def responder_precio(chat_id, ticker):
    ficha, _ = agente_recolector(ticker)
    if "DEMO" in ficha["fuente"] and not config.MODO_SIMULACION:
        enviar(chat_id, f"⚠️ No pude obtener datos de {ticker}. Revisa el ticker o intenta más tarde.")
        return
    cambio = ficha.get("cambio_pct")
    enviar(chat_id, f"💵 {ticker} · {ficha.get('nombre')}\n"
                    f"{ficha.get('precio')} {ficha.get('moneda') or 'USD'}"
                    f" ({'n/d' if cambio is None else cambio} % en el día)\n"
                    f"Fecha del dato: {ficha.get('fecha_dato') or 'n/d'}\nFuente: {ficha['fuente']}")


def responder_pdf(chat_id, ticker):
    from .reporte import crear_pdf
    enviar(chat_id, f"📄 Preparando el reporte de {ticker}…")
    resultado = pipeline(ticker, avisar=lambda t: None)
    ficha = resultado["entrega_1_ficha"]
    if "DEMO" in ficha["fuente"] and not config.MODO_SIMULACION:
        enviar(chat_id, f"⚠️ No pude obtener datos reales de {ticker}; no generé el PDF.")
        return None
    if config.MODO_SIMULACION:
        historial = historial_demo()
    else:
        try:
            historial = historial_yahoo(ticker)
        except Exception:                      # sin historial el PDF sale sin gráfica
            historial = []
    enviar_documento(chat_id, f"Reporte_{ticker}.pdf", crear_pdf(resultado, historial))
    return resultado


def atender(mensaje):
    """Procesa un mensaje de Telegram. Devuelve el resultado del pipeline o None."""
    chat_id = mensaje["chat"]["id"]

    if not chat_autorizado(chat_id):
        enviar(chat_id, "Este bot es privado.")
        return None

    comando, argumento = interpretar(mensaje)
    if comando == "/estado":
        enviar(chat_id, texto_estado())
        return None
    if comando not in CON_TICKER:
        enviar(chat_id, AYUDA)
        return None
    if not argumento:                          # tocó el menú sin escribir ticker
        pedir_respuesta(chat_id, PREGUNTA.format(comando))
        return None
    try:
        ticker = normalizar_ticker(argumento)
    except ValueError:
        enviar(chat_id, f"Escribe un ticker válido. Ejemplo: {comando} MSFT")
        return None

    if not apartar_uso_ia(comando):
        enviar(chat_id, f"🛑 Tope de {config.MAX_IA_POR_NOCHE} análisis con IA alcanzado. Vuelve mañana.")
        return None

    try:
        if comando == "/precio":
            responder_precio(chat_id, ticker)
            return None
        if comando == "/pdf":
            return responder_pdf(chat_id, ticker)
        resultado = pipeline(ticker, avisar=lambda t: enviar(chat_id, t))
        enviar(chat_id, resultado["entrega_3_nota"])
        return resultado
    except Exception as error:
        enviar(chat_id, f"⚠️ No pude completar {comando} ({type(error).__name__}). "
                        "Revisa llaves y saldo, o intenta en unos minutos.")
        raise

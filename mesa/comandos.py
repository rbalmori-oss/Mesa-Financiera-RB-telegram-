"""Interpreta los mensajes de Telegram (lo comparten el bot por horario, el continuo y la revisión única)."""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import config
from .agentes import agente_recolector
from .datos import ficha_yahoo, historial_yahoo, info_yahoo
from .pipeline import normalizar_ticker, pipeline
from .secciones import SECCIONES, texto_seccion
from .telegram_io import (chat_autorizado, confirmar_boton, enviar, enviar_botones, enviar_documento,
                          pedir_respuesta)

MENU = [
    ("menu", "Botones para una acción: /menu AAPL"),
    ("kpis", "KPIs principales"),
    ("fundamental", "Análisis fundamental"),
    ("tecnico", "Análisis técnico"),
    ("valuacion", "Valuación"),
    ("analiza", "Análisis completo con los 3 agentes"),
    ("pdf", "Reporte en PDF"),
    ("precio", "Cotización rápida"),
    ("estado", "Modo, fuente de datos y horario"),
]
CON_TICKER = ("/menu", *SECCIONES, "/analiza", "/precio", "/pdf")
SIN_IA = tuple(SECCIONES)
ATAJOS = {"1": "/kpis", "2": "/fundamental", "3": "/tecnico", "4": "/valuacion"}
BOTONES = [[("1️⃣ KPIs", "/kpis"), ("2️⃣ Fundamental", "/fundamental")],
           [("3️⃣ Técnico", "/tecnico"), ("4️⃣ Valuación", "/valuacion")],
           [("🧠 Completo", "/analiza"), ("📄 PDF", "/pdf")]]
PREGUNTA = "Escribe el ticker para {} (ejemplo: AAPL)"
PATRON_PREGUNTA = re.compile(r"Escribe el ticker para (/[a-z]+)\b")

AYUDA = ("🤖 Mesa Financiera · Batuta dirige: Iris (datos) → Euler (análisis) → Vera (nota)\n\n"
         "Menú de opciones (agrega el ticker):\n"
         "/menu AAPL → botones\n"
         "1️⃣ /kpis AAPL\n2️⃣ /fundamental AAPL\n3️⃣ /tecnico AAPL\n4️⃣ /valuacion AAPL\n"
         "🧠 /analiza AAPL → análisis completo\n📄 /pdf AAPL → reporte PDF\n"
         "💵 /precio AAPL → cotización rápida\n⚙️ /estado\n\n"
         "Atajo: escribe el número y el ticker, por ejemplo: 3 MSFT")


_consumo = {"dia": None, "usados": 0}


def consumo_de_hoy():
    hoy = datetime.now(ZoneInfo(config.ZONA)).date()
    if _consumo["dia"] != hoy:
        _consumo.update(dia=hoy, usados=0)
    return _consumo["usados"]


def apartar_uso_ia(comando):
    """True si se puede atender. Cuenta solo lo que gasta IA; se reinicia cada día o al reiniciar el bot."""
    gasta = (not config.MODO_SIMULACION and comando not in SIN_IA and comando != "/menu"
             and (comando != "/precio" or config.FUENTE_DATOS == "alphavantage"))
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
    if partes[0] in ATAJOS and len(partes) > 1:
        return ATAJOS[partes[0]], partes[1]
    previo = mensaje.get("reply_to_message") or {}
    pregunta = PATRON_PREGUNTA.match(previo.get("text") or "")
    if pregunta and pregunta.group(1) in CON_TICKER and (previo.get("from") or {}).get("is_bot"):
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


def mostrar_botones(chat_id, ticker):
    enviar_botones(chat_id, f"📋 Menú para {ticker}. Elige una opción:",
                   [[(etiqueta, f"{comando}:{ticker}") for etiqueta, comando in fila] for fila in BOTONES])
    enviar(chat_id, AYUDA)


def responder_seccion(chat_id, comando, ticker):
    """Vista rápida con datos de Yahoo, sin IA."""
    try:
        if config.MODO_SIMULACION:
            ficha, _ = agente_recolector(ticker)
            info, historial = {}, historial_demo()
        else:
            info = info_yahoo(ticker)
            ficha = ficha_yahoo(ticker, info)
            historial = historial_yahoo(ticker) if comando == "/tecnico" else []
    except Exception:
        enviar(chat_id, f"⚠️ No pude obtener datos de {ticker}. Revisa el ticker o intenta más tarde.")
        return
    enviar(chat_id, texto_seccion(comando, ficha, info, historial))


def ejecutar(chat_id, comando, argumento):
    """Ejecuta un comando ya autorizado. Devuelve el resultado del pipeline o None."""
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
        if comando == "/menu":
            mostrar_botones(chat_id, ticker)
        elif comando in SECCIONES:
            responder_seccion(chat_id, comando, ticker)
        elif comando == "/precio":
            responder_precio(chat_id, ticker)
        elif comando == "/pdf":
            return responder_pdf(chat_id, ticker)
        else:
            resultado = pipeline(ticker, avisar=lambda t: enviar(chat_id, t))
            enviar(chat_id, resultado["entrega_3_nota"])
            return resultado
        return None
    except Exception as error:
        enviar(chat_id, f"⚠️ No pude completar {comando} ({type(error).__name__}). "
                        "Revisa llaves y saldo, o intenta en unos minutos.")
        raise


def atender(mensaje):
    """Procesa un mensaje escrito en Telegram."""
    chat_id = mensaje["chat"]["id"]
    if not chat_autorizado(chat_id):
        enviar(chat_id, "Este bot es privado.")
        return None
    return ejecutar(chat_id, *interpretar(mensaje))


def atender_boton(pulsacion):
    """Procesa la pulsación de un botón. El dato llega de fuera: se valida igual que un mensaje."""
    chat_id = ((pulsacion.get("message") or {}).get("chat") or {}).get("id")
    try:
        confirmar_boton(pulsacion.get("id"))
    except Exception:
        pass
    if chat_id is None or not chat_autorizado(chat_id):
        return None
    comando, _, ticker = str(pulsacion.get("data") or "").partition(":")
    if comando not in {c for fila in BOTONES for _, c in fila} or not ticker:
        return None
    return ejecutar(chat_id, comando, ticker)


def atender_actualizacion(actualizacion):
    if "callback_query" in actualizacion:
        return atender_boton(actualizacion["callback_query"])
    if "message" in actualizacion:
        return atender(actualizacion["message"])
    return None

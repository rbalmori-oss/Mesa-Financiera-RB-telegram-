"""Pruebas de Yahoo Finance, menú, PDF, horario y seguridad. No usan internet ni llaves."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import requests

import bot_horario
from mesa import agentes, comandos, config, datos, telegram_io
from mesa.pipeline import pipeline
from mesa.reporte import crear_pdf


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "MODO_SIMULACION", True)
    monkeypatch.setattr(config, "CARPETA_SALIDAS", str(tmp_path))
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")


@pytest.fixture
def buzon(monkeypatch):
    enviados = []
    monkeypatch.setattr(comandos, "enviar", lambda chat, texto: enviados.append(("texto", texto)))
    monkeypatch.setattr(comandos, "pedir_respuesta", lambda chat, texto: enviados.append(("pregunta", texto)))
    monkeypatch.setattr(comandos, "enviar_documento", lambda chat, n, c: enviados.append(("doc", n, c)))
    return enviados


def msg(texto, **extra):
    return {"chat": {"id": 111}, "text": texto, **extra}


class YahooFalso:
    info = {"currentPrice": 110, "previousClose": 100, "currency": "MXN", "longName": "Prueba SA",
            "beta": float("nan"), "marketCap": 5}


def test_yahoo_calcula_en_python_y_filtra_datos_invalidos(monkeypatch):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(config, "FUENTE_DATOS", "yahoo")
    monkeypatch.setattr(datos, "_activo", lambda t: YahooFalso())
    ficha, herramientas = agentes.agente_recolector("PRUEBA.MX")
    assert (ficha["cambio_pct"], ficha["beta"], ficha["cap_mercado_usd"]) == (10.0, None, None)
    assert ficha["fuente"] == datos.FUENTE_YAHOO and herramientas == ["yfinance"]


def test_yahoo_caido_marca_demo_y_precio_no_muestra_cifras_falsas(monkeypatch, buzon):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(config, "FUENTE_DATOS", "yahoo")

    def falla(t):
        raise ConnectionError()
    monkeypatch.setattr(datos, "_activo", falla)
    comandos.atender(msg("/precio AAPL"))
    assert "No pude obtener datos" in buzon[-1][1] and "150" not in buzon[-1][1]
    assert datos.simbolo_yahoo("BRK.B") == "BRK-B" and datos.simbolo_yahoo("WALMEX.MX") == "WALMEX.MX"


def test_menu_estado_y_precio(buzon):
    for orden in ("/start", "/ayuda"):
        comandos.atender(msg(orden))
        assert all(f"/{c}" in buzon[-1][1] for c, _ in comandos.MENU)
    comandos.atender(msg("/estado"))
    assert "18:00 a 22:00" in buzon[-1][1]
    comandos.atender(msg("/precio@mi_bot aapl"))
    assert "AAPL" in buzon[-1][1] and "DEMO" in buzon[-1][1]


def test_comando_sin_ticker_pregunta_y_atiende_la_respuesta(buzon):
    comandos.atender(msg("/pdf"))
    assert buzon[-1][0] == "pregunta"
    previo = {"text": buzon[-1][1], "from": {"is_bot": True}}
    r = comandos.atender(msg("msft", reply_to_message=previo))
    assert r["ticker"] == "MSFT" and buzon[-1][1] == "Reporte_MSFT.pdf"
    assert buzon[-1][2].startswith(b"%PDF")


def test_pdf_tolera_texto_hostil_y_largo():
    r = pipeline("AAPL", avisar=lambda t: None)
    r["entrega_3_nota"] = "<b>sin cerrar & <img src='/etc/passwd'/> 🚀\n" * 60
    assert crear_pdf(r, []).startswith(b"%PDF")


def test_sin_chat_id_nadie_esta_autorizado(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "")
    assert not telegram_io.chat_autorizado(111)


def test_error_de_red_no_revela_el_token(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:SECRETO")

    def falla(url, **kw):
        raise requests.ConnectionError(f"fallo en {url}")
    monkeypatch.setattr(telegram_io.requests, "get", falla)
    with pytest.raises(requests.RequestException) as error:
        telegram_io.verificar_bot()
    assert "SECRETO" not in str(error.value) and error.value.__suppress_context__


@pytest.mark.parametrize("hora, minuto, abre", [(17, 0, False), (17, 47, True), (18, 0, True),
                                                (21, 59, True), (22, 0, False), (3, 0, False)])
def test_horario(hora, minuto, abre):
    ahora = datetime(2026, 12, 8, hora, minuto, tzinfo=ZoneInfo("America/Monterrey"))
    tramo = bot_horario.ventana(ahora)
    assert (tramo is not None) == abre
    if abre:
        assert tramo[0].hour >= 18 and tramo[1].hour == 22


def test_escucha_atiende_confirma_y_termina(monkeypatch):
    zona = ZoneInfo("America/Monterrey")
    horas = iter([datetime(2026, 12, 8, 21, 59, tzinfo=zona), datetime(2026, 12, 8, 22, 0, tzinfo=zona)])
    atendidos, confirmados = [], []
    monkeypatch.setattr(bot_horario, "obtener_mensajes",
                        lambda offset, espera: [{"update_id": 7, "message": msg("/menu")}])
    monkeypatch.setattr(bot_horario, "atender_actualizacion", atendidos.append)
    monkeypatch.setattr(bot_horario, "confirmar_leidos", confirmados.append)
    bot_horario.escuchar(datetime(2026, 12, 8, 22, 0, tzinfo=zona), lambda: next(horas))
    assert len(atendidos) == 1 and confirmados == [7]


def test_tope_de_ia_por_noche(monkeypatch, buzon):
    llamadas = []
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(config, "FUENTE_DATOS", "yahoo")
    monkeypatch.setattr(config, "MAX_IA_POR_NOCHE", 2)
    monkeypatch.setattr(comandos, "_consumo", {"dia": None, "usados": 0})
    monkeypatch.setattr(comandos, "pipeline",
                        lambda t, avisar: llamadas.append(t) or {"entrega_3_nota": "ok", "ticker": t})
    for _ in range(4):
        comandos.atender(msg("/analiza AAPL"))
    assert len(llamadas) == 2 and "Tope" in buzon[-1][1]
    assert comandos.apartar_uso_ia("/precio")                 # con Yahoo el precio no gasta IA


@pytest.fixture
def botones(monkeypatch):
    vistos = []
    monkeypatch.setattr(comandos, "enviar_botones", lambda chat, texto, filas: vistos.append((texto, filas)))
    monkeypatch.setattr(comandos, "confirmar_boton", lambda i: None)
    return vistos


def pulsar(dato, chat=111):
    return {"callback_query": {"id": "1", "data": dato, "message": {"chat": {"id": chat}}}}


def test_menu_con_ticker_muestra_seis_botones(buzon, botones):
    comandos.atender(msg("/menu aapl"))
    texto, filas = botones[-1]
    assert "Menú para AAPL" in texto and sum(len(f) for f in filas) == 6
    assert all(dato.endswith(":AAPL") and len(dato.encode()) <= 64 for f in filas for _, dato in f)
    comandos.atender(msg("/menu"))
    assert buzon[-1][0] == "pregunta"


@pytest.mark.parametrize("orden", ["/kpis msft", "/fundamental msft", "/tecnico msft", "/valuacion msft", "3 msft"])
def test_secciones_y_atajos(orden, buzon):
    comandos.atender(msg(orden))
    assert "MSFT" in buzon[-1][1] and "DEMO" in buzon[-1][1] and agentes.DESCARGO in buzon[-1][1]


def test_boton_ejecuta_y_rechaza_datos_ajenos(buzon, botones):
    comandos.atender_actualizacion(pulsar("/kpis:AAPL"))
    assert "KPIs · AAPL" in buzon[-1][1]
    antes = len(buzon)
    for mala in (pulsar("/kpis:AAPL", chat=999), pulsar("/estado:AAPL"), pulsar("basura"), pulsar("/kpis:")):
        comandos.atender_actualizacion(mala)
    assert len(buzon) == antes
    comandos.atender_actualizacion(pulsar("/kpis:A;rm"))
    assert "ticker válido" in buzon[-1][1]


def test_secciones_no_gastan_ia(monkeypatch):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(config, "MAX_IA_POR_NOCHE", 0)
    assert all(comandos.apartar_uso_ia(c) for c in ("/menu", "/kpis", "/fundamental", "/tecnico", "/valuacion"))
    assert not comandos.apartar_uso_ia("/analiza") and not comandos.apartar_uso_ia("/pdf")


def test_indicadores_tecnicos():
    from mesa.secciones import media, rsi
    assert media([1, 2, 3, 4], 2) == 3.5 and media([1], 2) is None
    assert rsi(list(range(30))) == 100.0 and rsi(list(range(30, 0, -1))) == 0.0
    assert rsi([5] * 30) == 50.0 and rsi([1, 2]) is None

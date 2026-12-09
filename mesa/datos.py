"""Datos de Yahoo Finance (librería yfinance, no oficial). Aquí no interviene la IA: Python lee y calcula.

Yahoo no publica límites de uso y su servicio es solo para uso personal; puede fallar sin aviso.
"""
import math
import re
from datetime import datetime, timezone

FUENTE_YAHOO = "Yahoo Finance (yfinance)"


def simbolo_yahoo(ticker):
    """Yahoo escribe las clases de acción con guion: BRK.B → BRK-B (los sufijos como .MX no cambian)."""
    return re.sub(r"^([A-Z]+)\.([ABC])$", r"\1-\2", ticker)


def _numero(valor, decimales=2):
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return round(numero, decimales) if math.isfinite(numero) else None


def _activo(ticker):
    import yfinance                          # se importa aquí: la simulación no la necesita
    return yfinance.Ticker(simbolo_yahoo(ticker))


def info_yahoo(ticker):
    return _activo(ticker).info or {}


def ficha_yahoo(ticker, info=None):
    """Ficha con las mismas claves que usa Euler. Lanza ValueError si Yahoo no trae precio."""
    info = info_yahoo(ticker) if info is None else info
    precio = _numero(info.get("currentPrice") or info.get("regularMarketPrice"))
    if precio is None:
        raise ValueError("Yahoo Finance no devolvió precio")
    previo = _numero(info.get("previousClose") or info.get("regularMarketPreviousClose"))
    momento = info.get("regularMarketTime")
    moneda = info.get("currency") or None
    return {
        "ticker": ticker,
        "nombre": info.get("longName") or info.get("shortName") or ticker,
        "sector": info.get("sector"),
        "moneda": moneda,
        "precio": precio,
        "cambio_pct": round((precio - previo) / previo * 100, 2) if previo else None,
        "fecha_dato": (datetime.fromtimestamp(momento, timezone.utc).date().isoformat()
                       if isinstance(momento, (int, float)) else None),
        "pe_ratio": _numero(info.get("trailingPE")),
        "beta": _numero(info.get("beta")),
        "max_52s": _numero(info.get("fiftyTwoWeekHigh")),
        "min_52s": _numero(info.get("fiftyTwoWeekLow")),
        "cap_mercado_usd": info.get("marketCap") if moneda == "USD" else None,
        "fuente": FUENTE_YAHOO,
    }


def historial_yahoo(ticker):
    """Cierres diarios del último año: lista de (fecha, precio). Vacía si no hay datos."""
    tabla = _activo(ticker).history(period="1y")
    if tabla is None or len(tabla) == 0:
        return []
    puntos = ((fecha.date(), _numero(cierre)) for fecha, cierre in tabla["Close"].items())
    return [(fecha, cierre) for fecha, cierre in puntos if cierre is not None]

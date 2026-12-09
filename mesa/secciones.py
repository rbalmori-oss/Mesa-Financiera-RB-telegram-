"""Las cuatro vistas rápidas del menú. Solo Python: no usan IA ni gastan tokens."""
from .agentes import DESCARGO, calcular_indicadores

SECCIONES = {"/kpis": "1️⃣ KPIs", "/fundamental": "2️⃣ Fundamental",
             "/tecnico": "3️⃣ Técnico", "/valuacion": "4️⃣ Valuación"}


def _n(valor, sufijo="", factor=1.0):
    if not isinstance(valor, (int, float)) or valor != valor or abs(valor) == float("inf"):
        return "n/d"
    return f"{valor * factor:,.2f}{sufijo}"


def _grande(valor):
    if not isinstance(valor, (int, float)) or valor != valor:
        return "n/d"
    for limite, letra in ((1e12, " billones"), (1e9, " mil millones"), (1e6, " millones")):
        if abs(valor) >= limite:
            return f"{valor / limite:,.2f}{letra}"
    return f"{valor:,.0f}"


def media(precios, dias):
    return sum(precios[-dias:]) / dias if len(precios) >= dias else None


def rsi(precios, dias=14):
    """RSI con el suavizado de Wilder. None si no hay datos suficientes."""
    if len(precios) <= dias:
        return None
    cambios = [b - a for a, b in zip(precios, precios[1:])]
    sube = sum(max(c, 0) for c in cambios[:dias]) / dias
    baja = sum(max(-c, 0) for c in cambios[:dias]) / dias
    for c in cambios[dias:]:
        sube = (sube * (dias - 1) + max(c, 0)) / dias
        baja = (baja * (dias - 1) + max(-c, 0)) / dias
    if baja == 0:
        return 100.0 if sube else 50.0
    return 100 - 100 / (1 + sube / baja)


def _kpis(ficha, info, _):
    ind = calcular_indicadores(ficha)
    moneda = ficha.get("moneda") or "USD"
    return [f"Precio: {_n(ficha.get('precio'))} {moneda}",
            f"Cambio del día: {_n(ind['cambio_pct'], ' %')}",
            f"Rango 52 semanas: {_n(ficha.get('min_52s'))} a {_n(ficha.get('max_52s'))}",
            f"Posición en el rango: {_n(ind['posicion_rango_52s_pct'], ' %')}",
            f"Beta: {_n(ind['beta'])} · {ind['semaforo_beta']}",
            f"Volumen: {_grande(info.get('volume') or info.get('regularMarketVolume'))}"
            f" (promedio {_grande(info.get('averageVolume'))})"]


def _fundamental(ficha, info, _):
    moneda = info.get("financialCurrency") or ficha.get("moneda") or "USD"
    return [f"Sector: {ficha.get('sector') or 'n/d'}",
            f"Ingresos (12 meses): {_grande(info.get('totalRevenue'))} {moneda}",
            f"Margen bruto: {_n(info.get('grossMargins'), ' %', 100)}",
            f"Margen operativo: {_n(info.get('operatingMargins'), ' %', 100)}",
            f"Margen neto: {_n(info.get('profitMargins'), ' %', 100)}",
            f"ROE: {_n(info.get('returnOnEquity'), ' %', 100)}",
            f"Deuda total: {_grande(info.get('totalDebt'))} {moneda}",
            f"Deuda / capital: {_n(info.get('debtToEquity'), ' veces', 0.01)}"]


def _tecnico(ficha, info, historial):
    cierres = [precio for _, precio in historial]
    if not cierres:
        return ["Sin historial de precios."]
    ultimo, valor_rsi = cierres[-1], rsi(cierres)
    lineas = [f"Último cierre: {_n(ultimo)} {ficha.get('moneda') or 'USD'}"]
    for dias in (50, 200):
        promedio = media(cierres, dias)
        posicion = "" if promedio is None else (" (precio arriba)" if ultimo > promedio else " (precio abajo o igual)")
        lineas.append(f"Media {dias} días: {_n(promedio)}{posicion}")
    zona = ("" if valor_rsi is None else " · zona alta" if valor_rsi > 70
            else " · zona baja" if valor_rsi < 30 else " · zona neutral")
    return lineas + [f"RSI 14: {_n(valor_rsi)}{zona}"]


def _valuacion(ficha, info, _):
    precio, dividendo = ficha.get("precio"), info.get("dividendRate")
    rendimiento = (dividendo / precio * 100
                   if isinstance(dividendo, (int, float)) and isinstance(precio, (int, float)) and precio else None)
    return [f"P/E: {_n(info.get('trailingPE'))}",
            f"P/E futuro (estimado): {_n(info.get('forwardPE'))}",
            f"Precio / valor en libros: {_n(info.get('priceToBook'))}",
            f"EV / EBITDA: {_n(info.get('enterpriseToEbitda'))}",
            f"Rendimiento por dividendo: {_n(rendimiento, ' %')}",
            "Compara siempre contra empresas del mismo sector."]


_VISTAS = {"/kpis": _kpis, "/fundamental": _fundamental, "/tecnico": _tecnico, "/valuacion": _valuacion}


def texto_seccion(comando, ficha, info, historial):
    return "\n".join([f"{SECCIONES[comando]} · {ficha['ticker']} · {ficha.get('nombre')}",
                      *_VISTAS[comando](ficha, info, historial),
                      f"Fuente: {ficha['fuente']}", DESCARGO])

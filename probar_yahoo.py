"""Prueba real contra Yahoo Finance (sin llaves y sin IA):  python probar_yahoo.py AAPL"""
import sys

from mesa.datos import ficha_yahoo, historial_yahoo

ticker = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
ficha = ficha_yahoo(ticker)
historial = historial_yahoo(ticker)
print({clave: ficha[clave] for clave in ("ticker", "precio", "moneda", "cambio_pct", "beta", "pe_ratio", "fecha_dato")})
print(f"Historial: {len(historial)} cierres")
from mesa.secciones import SECCIONES, texto_seccion
from mesa.datos import info_yahoo

info = info_yahoo(ticker)
for comando in SECCIONES:
    print("\n" + texto_seccion(comando, ficha, info, historial))

if len(historial) < 100:
    sys.exit("❌ Historial insuficiente")

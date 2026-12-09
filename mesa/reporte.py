"""Reporte PDF de una acción, en paleta de colores fríos. No incluye datos personales."""
import io
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .agentes import DESCARGO, FIRMA_VERA

PETROLEO = colors.HexColor("#1B4B5F")
CIAN = colors.HexColor("#4BAECE")
CIAN_OSCURO = colors.HexColor("#0E7490")
CIAN_CLARO = colors.HexColor("#9AD4E8")
PIZARRA = colors.HexColor("#475569")
GRIS = colors.HexColor("#EEF2F6")
BORDE = colors.HexColor("#D5DDE5")
TINTA = colors.HexColor("#1F2937")
MESES = "ene feb mar abr may jun jul ago sep oct nov dic".split()
ANCHO = letter[0] - 80          # márgenes de 40 pt


def _estilo(tamano=9.5, color=TINTA, negrita=False, **extra):
    return ParagraphStyle("e", fontName="Helvetica-Bold" if negrita else "Helvetica",
                          fontSize=tamano, leading=tamano * 1.35, textColor=color, **extra)


def _limpio(texto):
    """Quita emojis (Helvetica no los dibuja) y escapa el marcado: el texto viene de la IA o de Yahoo."""
    plano = str(texto).replace("→", "->").encode("cp1252", "ignore").decode("cp1252")
    return escape(plano.strip())


def _p(texto, **estilo):
    return Paragraph(_limpio(texto).replace("\n", "<br/>"), _estilo(**estilo))


def _dato(valor, sufijo=""):
    if valor is None or valor == "":
        return "n/d"
    if isinstance(valor, (int, float)):
        valor = f"{valor:,.2f}"
    return f"{valor}{sufijo}"


def _fecha(momento):
    return f"{momento.day:02d}-{MESES[momento.month - 1]}-{momento.year}"


def _tarjetas(tarjetas):
    celdas = [[_p(etiqueta.upper(), tamano=7.5, color=CIAN_OSCURO, negrita=True),
               _p(cifra, tamano=18, color=PETROLEO, negrita=True),
               _p(nota, tamano=8, color=PIZARRA)] for etiqueta, cifra, nota in tarjetas]
    fila, anchos = [], []
    for i, celda in enumerate(celdas):
        if i:
            fila.append("")
            anchos.append(10)
        fila.append(celda)
        anchos.append((ANCHO - 20) / 3)
    estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 8),
              ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]
    for col in (0, 2, 4):
        estilo += [("BACKGROUND", (col, 0), (col, 0), GRIS), ("LINEBEFORE", (col, 0), (col, 0), 3.5, CIAN)]
    return Table([fila], colWidths=anchos, style=TableStyle(estilo))


def _tabla(filas):
    datos = [[_p("Indicador", color=colors.white, negrita=True), _p("Valor", color=colors.white, negrita=True, alignment=2)]]
    datos += [[_p(nombre), _p(valor, alignment=2)] for nombre, valor in filas]
    return Table(datos, colWidths=[ANCHO * 0.55, ANCHO * 0.45], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PETROLEO),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRIS]),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, BORDE)]))


def _grafica(historial):
    dibujo = Drawing(ANCHO, 112)
    linea = LinePlot()
    linea.x, linea.y, linea.width, linea.height = 45, 25, ANCHO - 60, 80
    linea.data = [[(fecha.toordinal(), precio) for fecha, precio in historial]]
    linea.lines[0].strokeColor = CIAN
    linea.lines[0].strokeWidth = 1.6
    primero, ultimo = historial[0][0].toordinal(), historial[-1][0].toordinal()
    linea.xValueAxis.valueMin, linea.xValueAxis.valueMax = primero, ultimo
    linea.xValueAxis.valueSteps = [primero + round((ultimo - primero) * i / 4) for i in range(5)]
    linea.xValueAxis.labelTextFormat = lambda n: _fecha(datetime.fromordinal(int(n)))
    for eje in (linea.xValueAxis, linea.yValueAxis):
        eje.labels.fontSize = 7
        eje.labels.fillColor = PIZARRA
        eje.strokeColor = BORDE
    linea.yValueAxis.visibleGrid = True
    linea.yValueAxis.gridStrokeColor = BORDE
    dibujo.add(linea)
    return dibujo


def crear_pdf(resultado, historial):
    """Recibe el resultado del pipeline y los cierres del año. Devuelve los bytes del PDF."""
    analisis = resultado["entrega_2_analisis"]
    ficha, ind = analisis["ficha"], analisis["indicadores"]
    moneda = ficha.get("moneda") or "USD"
    hoy = datetime.now(timezone(timedelta(hours=-6)))
    demo = "DEMO" in ficha.get("fuente", "")
    seccion = dict(tamano=12, color=PETROLEO, negrita=True, spaceBefore=8, spaceAfter=4)

    nota = resultado["entrega_3_nota"].replace(FIRMA_VERA, "").replace(DESCARGO, "")
    historia = [
        _tarjetas([
            ("Precio", _dato(ficha.get("precio")), moneda),
            ("Cambio del día", _dato(ind.get("cambio_pct"), " %"), f"Fecha: {ficha.get('fecha_dato') or 'n/d'}"),
            ("Rango 52 semanas", _dato(ind.get("posicion_rango_52s_pct"), " %"), "0 % = mínimo · 100 % = máximo"),
        ]),
        _p("Cifras clave", **seccion),
        _tabla([
            ("Sector", _dato(ficha.get("sector"))),
            (f"Máximo 52 semanas ({moneda})", _dato(ficha.get("max_52s"))),
            (f"Mínimo 52 semanas ({moneda})", _dato(ficha.get("min_52s"))),
            ("P/E (precio / utilidad)", _dato(ind.get("pe_ratio"))),
            ("Beta", _dato(ind.get("beta"))),
            ("Semáforo de riesgo", ind.get("semaforo_beta", "n/d")),
        ]),
        _p(f"Precio de cierre, último año ({moneda})", **seccion),
        _grafica(historial) if len(historial) > 1 else _p("Sin historial disponible.", color=PIZARRA),
    ]
    filas = [[_p("INTERPRETACIÓN · NOTA DE VERA", tamano=8, color=CIAN_CLARO, negrita=True)]]
    filas += [[_p(linea, tamano=9, color=colors.white)] for linea in nota.splitlines() if linea.strip()]
    historia += [Spacer(1, 10), Table(filas, colWidths=[ANCHO], style=TableStyle([      # se parte por renglones
        ("BACKGROUND", (0, 0), (-1, -1), PETROLEO), ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("TOPPADDING", (0, 0), (-1, 0), 8),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 8)]))]
    historia += [_p("Supuestos y advertencias", **seccion)]
    historia += [_p(f"• {t}", tamano=8.5, color=PIZARRA) for t in (
        "Los cálculos los hace Python; la IA solo interpreta.",
        "Los umbrales del semáforo de beta son didácticos, no normativos.",
        "El P/E depende del sector. Los datos pueden tener retraso o errores de la fuente.",
        DESCARGO)]

    def marco(lienzo, doc):
        ancho, alto = letter
        lienzo.setFillColor(PETROLEO)
        lienzo.rect(0, alto - 78, ancho, 78, stroke=0, fill=1)
        lienzo.setFillColor(CIAN)
        lienzo.rect(0, alto - 82, ancho, 4, stroke=0, fill=1)
        lienzo.setFillColor(colors.white)
        lienzo.setFont("Helvetica-Bold", 22)
        lienzo.drawString(40, alto - 40, f"Reporte de {resultado['ticker']}")
        lienzo.setFont("Helvetica", 10.5)
        lienzo.setFillColor(CIAN_CLARO)
        empresa = str(ficha.get("nombre", "")).encode("cp1252", "ignore").decode("cp1252")[:80]
        lienzo.drawString(40, alto - 58, empresa)
        if demo:
            lienzo.setFont("Helvetica-Bold", 10.5)
            lienzo.drawRightString(ancho - 40, alto - 40, "DATOS DEMO, NO SON REALES")
        lienzo.setStrokeColor(BORDE)
        lienzo.line(40, 36, ancho - 40, 36)
        lienzo.setFillColor(PIZARRA)
        lienzo.setFont("Helvetica", 7.5)
        fuente = str(ficha.get("fuente", "n/d")).encode("cp1252", "ignore").decode("cp1252")[:90]
        lienzo.drawString(40, 25, f"Fuente (consultada {_fecha(hoy)}): {fuente}")
        lienzo.drawRightString(ancho - 40, 25, f"Página {doc.page}")

    salida = io.BytesIO()
    SimpleDocTemplate(salida, pagesize=letter, leftMargin=40, rightMargin=40, topMargin=98,
                      bottomMargin=48, title=f"Reporte de {resultado['ticker']}",
                      author="Mesa Financiera").build(historia, onFirstPage=marco, onLaterPages=marco)
    return salida.getvalue()

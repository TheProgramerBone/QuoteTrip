# -*- coding: utf-8 -*-
"""Catálogo controlado de tipos de sección y sus funciones de render.

Cada función recibe un `RenderContext` (datos ya resueltos de la opción
actual + estilos) y la `SeccionConfig` de la plantilla (para leer
`config.opciones`, la configuración específica del tipo — p.ej.
`{"layout": "table"}` para "servicios") y devuelve una lista de Flowables
de ReportLab Platypus.

Estas funciones asumen que la plantilla ya pasó por
`quotetrip.pdf.models.validar_plantilla()` — no vuelven a comprobar que las
secciones bloqueadas (`SECCIONES_BLOQUEADAS`) sigan visibles, eso es
responsabilidad exclusiva de la validación, no del render."""

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Flowable, KeepTogether, Paragraph, Spacer, Table, TableStyle

from ...calculos import formato_moneda
from ...config import NOTA_Y_LEGAL
from ..images import _imagen_flowable, preparar_imagen
from .fonts import nombre_fuente
from .styles import construir_tabla_servicios_style

_DIAS_ES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_ROJO_NOTA = "#FF0000"


def _ciudad_corta(ciudad):
    """Primera línea del campo "ciudad" de la cuenta, sin país ("Floridablanca –
    Colombia" -> "Floridablanca"): ese campo a veces trae el bloque completo
    del pie, y aquí solo se quiere el nombre de la ciudad para la fecha."""
    primera = (ciudad or "").strip().split("\n")[0]
    for sep in (" – ", " - ", ","):
        primera = primera.split(sep)[0]
    return primera.strip()


def _render_fecha(ctx, cfg):
    texto = ctx.glob["fecha_cotiz_txt"]
    if (cfg.opciones or {}).get("con_ciudad"):
        ciudad = _ciudad_corta(ctx.glob.get("ciudad"))
        if ciudad:
            texto = f"{ciudad}, {texto}"
    return [Paragraph(escape(texto), ctx.estilos["fecha"])]


def _render_titulo(ctx, cfg):
    return [Paragraph("<u>COTIZACIÓN</u>", ctx.estilos["titulo"])]


def _render_etiqueta_opcion(ctx, cfg):
    flowables = []
    if ctx.varias:
        etiqueta = ctx.op.get("nombre") or f"Opción {ctx.indice + 1}"
        if ctx.op.get("hotel"):
            etiqueta += f" — {ctx.op['hotel']}"
        flowables.append(Paragraph(etiqueta, ctx.estilos["etiqueta_opcion"]))
    # Espaciado fijo tras el bloque de título/etiqueta, haya una opción o
    # varias — igual que el motor legado (`Spacer` incondicional).
    flowables.append(Spacer(1, 0.35 * cm))
    return flowables


def _render_pasajeros(ctx, cfg):
    return [Paragraph(ctx.op["pasajeros_txt"], ctx.estilos["pasajeros"])]


def _render_hotel_fechas(ctx, cfg):
    op = ctx.op
    if (cfg.opciones or {}).get("formato") == "ficha":
        return _render_hotel_ficha(ctx)
    detallado = (cfg.opciones or {}).get("foto_lateral", False)

    # Sin el formato detallado (todos los presets salvo Clásica): mismo
    # comportamiento de siempre, heredado tal cual del motor legado.
    if not detallado:
        partes = []
        if op.get("hotel"):
            partes.append(op["hotel"])
        if op.get("ida") and op.get("regreso"):
            partes.append(
                f"{op['ida'].strftime('%d/%m/%Y')} al {op['regreso'].strftime('%d/%m/%Y')}"
            )
        if op.get("dias"):
            partes.append(f"{op['dias']} Días / {op['noches']} Noches")
        flowables = []
        if partes:
            flowables.append(Paragraph("  ·  ".join(partes), ctx.estilos["hotel_fechas"]))
        if op.get("hotel_direccion"):
            flowables.append(
                Paragraph(f"Dirección: {op['hotel_direccion']}", ctx.estilos["pasajeros"])
            )
        flowables.append(Spacer(1, 0.2 * cm))
        return flowables

    # Formato detallado (sin uso en los presets actuales, se conserva para
    # plantillas personalizadas guardadas con `foto_lateral`): línea por línea
    # (referencias/*.pdf, sin contar "PDF ACTUAL.pdf") — nombre del hotel y
    # acomodación en negrita y color secundario, el resto en el tono de
    # texto normal, todo alineado a la izquierda. La sección "pasajeros" va
    # oculta en Clásica (`clasica.json`) porque su texto se fusiona aquí en
    # la misma línea que la cantidad de habitaciones, como en el original
    # ("1 habitación, 1 adulto, 1 menor") — se lee `op["pasajeros_txt"]`
    # directamente en vez de depender de que esa sección se haya renderizado
    # (ambas secciones leen el mismo `ctx.op`, no hay acoplamiento real).
    estilo_texto = ctx.estilos["hotel_fechas"].clone("qt_hf_texto", alignment=TA_LEFT)
    estilo_destacado = estilo_texto.clone(
        "qt_hf_destacado",
        textColor=colors.HexColor(ctx.color_secundario),
        fontName=nombre_fuente(ctx.fuente_id, "bold"),
    )

    columna_texto = []
    if op.get("hotel"):
        columna_texto.append(Paragraph(op["hotel"], estilo_destacado))
    if op.get("hotel_direccion"):
        columna_texto.append(Paragraph(f"Dirección: {op['hotel_direccion']}", estilo_texto))
    if op.get("adultos") is not None:
        # Frase reconstruida a mano (no `op["pasajeros_txt"]`, que trae el
        # prefijo "Pasajeros: " y el conteo total "· N pasajeros" pensados
        # para la sección "pasajeros" independiente, no para fusionarse en
        # esta línea) — misma redacción que el diseño original: "N
        # adulto(s), M menor(es)" o "..., sin menores" si no hay menores.
        adultos, menores = op["adultos"], op.get("menores", 0)
        detalle = [f"{adultos} adulto" + ("s" if adultos != 1 else "")]
        detalle.append(
            f"{menores} menor" + ("es" if menores != 1 else "") if menores else "sin menores"
        )
        habitaciones = op.get("hotel_habitaciones") or 1
        sufijo = "habitación" if habitaciones == 1 else "habitaciones"
        columna_texto.append(
            Paragraph(f"{habitaciones} {sufijo}, {', '.join(detalle)}", estilo_texto)
        )
    if op.get("ida") and op.get("regreso"):
        rango = f"{op['ida'].strftime('%d/%m/%Y')} al {op['regreso'].strftime('%d/%m/%Y')}"
        if op.get("dias"):
            rango += f" · {op['dias']} Días"
        columna_texto.append(Paragraph(rango, estilo_texto))
    if op.get("noches") is not None:
        columna_texto.append(Paragraph(f"Noches: {op['noches']}", estilo_texto))
    if op.get("hotel_acomodacion"):
        columna_texto.append(Paragraph(op["hotel_acomodacion"], estilo_destacado))

    img_hotel_bytes = op.get("img_hotel_bytes")
    if not img_hotel_bytes:
        return columna_texto + [Spacer(1, 0.2 * cm)]

    # Con foto: la foto del hotel va a la derecha, como en el original.
    ruta_hotel = preparar_imagen(img_hotel_bytes, ctx.tmpdir)
    ancho_col_texto = ctx.ancho_util * 0.58
    ancho_col_img = ctx.ancho_util * 0.38
    columna_img = [_imagen_flowable(ruta_hotel, ancho_col_img, alto_max=7 * cm)]

    tabla = Table([[columna_texto, columna_img]], colWidths=[ancho_col_texto, ancho_col_img])
    tabla.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 0.4 * cm),
                ("LEFTPADDING", (1, 0), (1, 0), 0),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [tabla, Spacer(1, 0.2 * cm)]


def _render_hotel_ficha(ctx):
    """Bloque de hotel tipo "ficha" (modelo de Word 2026 de la agencia):
    nombre del hotel grande en color secundario y debajo una tabla de dos
    columnas etiqueta/valor — Entrada/Salida con el día de la semana,
    Habitaciones (cantidad + acomodación), Régimen resaltado, Nº de noches y
    total de pasajeros — con la foto del hotel a la derecha."""
    op = ctx.op
    base = ctx.estilos["hotel_fechas"].clone(
        "qt_ficha", alignment=TA_LEFT, textColor=colors.black
    )
    negrita = nombre_fuente(ctx.fuente_id, "bold")
    destacado = base.clone(
        "qt_ficha_dest", textColor=colors.HexColor(ctx.color_secundario), fontName=negrita
    )
    estilo_nombre = destacado.clone(
        "qt_ficha_nombre",
        fontSize=base.fontSize + 3,
        leading=(base.fontSize + 3) * 1.25,
        spaceAfter=4,
    )

    columna = []
    if op.get("hotel"):
        columna.append(Paragraph(escape(op["hotel"]), estilo_nombre))
    if op.get("hotel_direccion"):
        columna.append(Paragraph(f"Dirección: {escape(op['hotel_direccion'])}", base))

    filas = []  # (etiqueta, valor, resaltada)

    def _fecha(d):
        return f"{d.strftime('%d/%m/%Y')} {_DIAS_ES[d.weekday()]}"

    if op.get("ida"):
        filas.append(("Entrada", _fecha(op["ida"]), False))
    if op.get("regreso"):
        filas.append(("Salida", _fecha(op["regreso"]), False))
    if op.get("hotel"):
        habitaciones = op.get("hotel_habitaciones") or 1
        acomodacion = (op.get("hotel_acomodacion") or "").strip()
        sufijo = "Habitación" if habitaciones == 1 else "Habitaciones"
        filas.append(
            ("Habitaciones", f"{habitaciones} {acomodacion or sufijo}".strip(), False)
        )
    if op.get("hotel_regimen"):
        filas.append(("Régimen", op["hotel_regimen"], True))
    if op.get("noches") is not None:
        filas.append(("Nº de Noches", str(op["noches"]), False))
    if op.get("personas") is not None:
        total = str(op["personas"])
        menores = op.get("menores", 0)
        if menores:
            adultos = op.get("adultos", 0)
            total += (
                f" ({adultos} adulto{'s' if adultos != 1 else ''}, "
                f"{menores} menor{'es' if menores != 1 else ''})"
            )
        infantes = op.get("infantes") or 0
        if infantes:
            total += f" + {infantes} infante" + ("s" if infantes != 1 else "")
        filas.append(("Total de pasajeros", total, False))

    if filas:
        datos = [
            [
                Paragraph(escape(et), destacado if res else base),
                Paragraph(escape(val), destacado if res else base),
            ]
            for et, val, res in filas
        ]
        tabla_datos = Table(datos, colWidths=[2.6 * cm, None], hAlign="LEFT")
        tabla_datos.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ]
            )
        )
        columna.append(Spacer(1, 2))
        columna.append(tabla_datos)

    img_hotel_bytes = op.get("img_hotel_bytes")
    if not img_hotel_bytes:
        return columna + [Spacer(1, 0.3 * cm)]

    ruta_hotel = preparar_imagen(img_hotel_bytes, ctx.tmpdir)
    # El frame de ReportLab tiene 6 pt de padding a cada lado: con el ancho
    # útil completo la tabla se desborda y queda 6 pt a la izquierda del
    # resto de párrafos (fecha, nota, firma). Se descuenta para alinearlos.
    ancho = ctx.ancho_util - 12
    ancho_col_texto = ancho * 0.55
    ancho_col_img = ancho * 0.45
    columna_img = [_imagen_flowable(ruta_hotel, ancho_col_img, alto_max=5.5 * cm)]
    tabla = Table([[columna, columna_img]], colWidths=[ancho_col_texto, ancho_col_img])
    tabla.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 0.3 * cm),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [tabla, Spacer(1, 0.3 * cm)]


def _render_precios(ctx, cfg):
    op = ctx.op
    moneda = ctx.glob.get("moneda_salida", "COP")
    opciones = cfg.opciones or {}
    flowables = []
    # Clásica: toda la línea del precio en color secundario y solo el valor
    # subrayado ("VALOR TOTAL X PASAJERO: <u>$4.650.000</u>"), como el .doc.
    estilo_precio = ctx.estilos["precios"]
    if opciones.get("color") == "secundario":
        estilo_precio = estilo_precio.clone(
            "qt_precios_sec", textColor=colors.HexColor(ctx.color_secundario)
        )

    def _valor(v):
        txt = formato_moneda(v, moneda)
        return f"<u>{txt}</u>" if opciones.get("subrayar_valor") else txt

    tarifa_dif = op.get("tarifa_menor_dif") and op.get("menores", 0) > 0
    if tarifa_dif:
        flowables.append(
            Paragraph(
                f"Valor por pasajero adulto: {_valor(op['valor_pasajero'])}",
                estilo_precio,
            )
        )
        flowables.append(
            Paragraph(
                f"Valor por pasajero menor (12 años o menos): "
                f"{formato_moneda(op['valor_pasajero_menor'], moneda)}",
                # Reutiliza el estilo "pasajeros" (gris, centrado, pequeño):
                # visualmente idéntico al `est_sub` que usaba el motor
                # legado para esta misma línea.
                ctx.estilos["pasajeros"],
            )
        )
    else:
        flowables.append(
            Paragraph(
                f"VALOR TOTAL X PASAJERO: {_valor(op['valor_pasajero'])}",
                estilo_precio,
            )
        )
    infantes = op.get("infantes") or 0
    if op["personas"] > 1 or infantes:
        etiqueta = f"{op['personas']} PASAJERO" + ("S" if op["personas"] != 1 else "")
        if infantes:
            etiqueta += f" + {infantes} INFANTE" + ("S" if infantes != 1 else "")
        flowables.append(
            Paragraph(
                f"VALOR TOTAL {etiqueta}: "
                f"{formato_moneda(op['total_grupo'], moneda)}",
                ctx.estilos["precios_grupo"],
            )
        )
    return flowables


def _render_servicios(ctx, cfg):
    op = ctx.op
    moneda = ctx.glob.get("moneda_salida", "COP")
    layout = (cfg.opciones or {}).get("layout", "text")
    servicios = op.get("servicios")
    if layout == "table" and servicios:
        filas = [["Servicio", "Valor"]]
        for s in servicios:
            monto_total = s.get("monto", 0) + s.get("comision", 0)
            desc = s.get("desc") or s.get("etiqueta") or ""
            filas.append([desc, formato_moneda(monto_total, moneda)])
        tabla = Table(filas, colWidths=[ctx.ancho_util * 0.72, ctx.ancho_util * 0.28])
        tabla.setStyle(construir_tabla_servicios_style(ctx.color_primario))
        return [tabla, Spacer(1, 10)]
    # Modo texto (por defecto), o degradación elegante si se pidió "table"
    # pero no hay lista `servicios` cruda disponible (cotizaciones/
    # plantillas de antes de que ese campo existiera) — nunca rompe el PDF
    # por faltar ese dato, solo se pierde la tabla.
    texto = op.get("incluye", "Incluye: —")
    # `calculos.py` siempre antepone "Incluye: " (ver `incluye = "Incluye: "
    # + ...`) — se resalta esa etiqueta en negrita/subrayado y el resto en
    # el color secundario, fiel al diseño original (referencias/*.pdf).
    prefijo = "Incluye: "
    if texto.startswith(prefijo):
        resto = escape(texto[len(prefijo) :])
        if (cfg.opciones or {}).get("etiqueta_en_color"):
            texto = (
                f'<font color="{ctx.color_secundario}"><u><b>Incluye:</b></u> {resto}</font>'
            )
        else:
            texto = f'<u><b>Incluye:</b></u> <font color="{ctx.color_secundario}">{resto}</font>'
    return [Paragraph(texto, ctx.estilos["servicios"])]


def _render_nota_legal(ctx, cfg):
    texto = NOTA_Y_LEGAL
    if (cfg.opciones or {}).get("etiqueta_roja"):
        texto = texto.replace(
            "<b>Nota:</b>", f'<font color="{_ROJO_NOTA}"><b>Nota:</b></font>', 1
        )
    return [Paragraph(texto, ctx.estilos["nota_legal"])]


class _FirmaFlotante(Flowable):
    """Ocupa en el flujo solo `alto_hueco` (el espacio entre "Cordialmente,"
    y el nombre), pero dibuja la imagen de la firma más alta, centrada en
    ese hueco y desbordando hacia arriba y abajo sobre el texto — como la
    firma manuscrita del modelo de Word. La imagen ya viene con fondo
    transparente (`guardar_firma_cuenta`), así que no tapa el texto."""

    def __init__(self, ruta, alto_hueco, alto_img, ancho_max):
        super().__init__()
        self.ruta = ruta
        self.alto_hueco = alto_hueco
        iw, ih = ImageReader(ruta).getSize()
        ratio = iw / ih if ih else 1
        self.alto_img = min(alto_img, ancho_max / ratio)
        self.ancho_img = self.alto_img * ratio

    def wrap(self, aw, ah):
        return aw, self.alto_hueco

    def draw(self):
        y = (self.alto_hueco - self.alto_img) / 2.0
        self.canv.drawImage(
            self.ruta, 0, y, width=self.ancho_img, height=self.alto_img, mask="auto"
        )


def _render_firma(ctx, cfg):
    glob = ctx.glob
    estilo = ctx.estilos["firma"]
    estilo_bold = estilo.clone("qt_firma_bold", fontName=nombre_fuente(ctx.fuente_id, "bold"))
    opciones = cfg.opciones or {}

    def _hueco_firma(alto):
        ruta_firma = glob.get("firma_img_path")
        if ruta_firma and Path(ruta_firma).exists():
            try:
                return _FirmaFlotante(ruta_firma, alto, 3.0 * cm, 6.5 * cm)
            except Exception:
                pass  # imagen corrupta: se deja el hueco en blanco
        return Spacer(1, alto)

    if opciones.get("negrita"):
        # Clásica (modelo 2026): saludo, nombre y cargo en negrita, nombre
        # en mayúsculas, todo en un bloque compacto que no se parte de página.
        nombre = (glob.get("firma_nombre") or "").upper()
        separador = _hueco_firma(1.1 * cm)
        return [
            KeepTogether(
                [
                    Spacer(1, 0.3 * cm),
                    Paragraph("Cordialmente,", estilo_bold),
                    separador,
                    Paragraph(escape(nombre), estilo_bold),
                    Paragraph(escape(glob.get("firma_cargo") or ""), estilo_bold),
                ]
            )
        ]
    return [
        Spacer(1, 0.4 * cm),
        Paragraph("Cordialmente,", estilo),
        _hueco_firma(1.0 * cm),
        Paragraph(glob.get("firma_nombre") or "", estilo_bold),
        Paragraph(glob.get("firma_cargo") or "", estilo),
    ]


def _render_anexos(ctx, cfg):
    op = ctx.op
    opciones = cfg.opciones or {}
    incluir_foto_hotel = opciones.get("incluir_foto_hotel", True)
    # Clásica reubica esta sección justo debajo del bloque de hotel (antes
    # de precios/servicios/nota/firma, como en el original) y ahí no hay
    # encabezado "Anexos"/"Itinerario de vuelos" — es la tabla de vuelos
    # sola, sin rótulo. Otros presets (donde esta sección sigue al final,
    # como "anexo" de verdad) conservan el título por defecto.
    mostrar_titulo = opciones.get("mostrar_titulo", True)
    alto_max_cm = opciones.get("alto_max_imagen_cm")
    # Ancho máximo de cada captura de vuelos, en % del ancho útil (centrada).
    # Clásica usa ~60% como el .doc; por defecto, ancho completo.
    ancho_img = ctx.ancho_util * min(max(opciones.get("ancho_imagen_pct", 100), 20), 100) / 100
    alto_max = alto_max_cm * cm if alto_max_cm else 19 * cm

    rutas_vuelos = [preparar_imagen(b, ctx.tmpdir) for b in op.get("imgs_vuelos_bytes", [])]
    ruta_hotel = (
        preparar_imagen(op["img_hotel_bytes"], ctx.tmpdir)
        if incluir_foto_hotel and op.get("img_hotel_bytes")
        else None
    )
    if not rutas_vuelos and not ruta_hotel:
        return []

    if mostrar_titulo:
        flowables = [Spacer(1, 0.4 * cm), Paragraph("Anexos", ctx.estilos["anexos"])]
    else:
        flowables = [Spacer(1, 0.2 * cm)]
    if rutas_vuelos:
        if mostrar_titulo:
            titulo = "Itinerario de vuelos" if len(rutas_vuelos) == 1 else "Itinerarios de vuelos"
            flowables.append(Paragraph(titulo, ctx.estilos["anexos_caption"]))
        for ruta in rutas_vuelos:
            flowables.append(_imagen_flowable(ruta, ancho_img, alto_max=alto_max))
            flowables.append(Spacer(1, 0.3 * cm))
    if ruta_hotel:
        if mostrar_titulo:
            flowables.append(Paragraph("Hotel", ctx.estilos["anexos_caption"]))
        flowables.append(_imagen_flowable(ruta_hotel, ctx.ancho_util, alto_max=alto_max))
    return flowables


SECTION_RENDERERS = {
    "fecha": _render_fecha,
    "titulo": _render_titulo,
    "etiqueta_opcion": _render_etiqueta_opcion,
    "pasajeros": _render_pasajeros,
    "hotel_fechas": _render_hotel_fechas,
    "precios": _render_precios,
    "servicios": _render_servicios,
    "nota_legal": _render_nota_legal,
    "firma": _render_firma,
    "anexos": _render_anexos,
}

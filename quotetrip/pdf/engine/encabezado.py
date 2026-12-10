# -*- coding: utf-8 -*-
"""Construye el dibujante de encabezado y pie de página (el "membrete" que
ReportLab repite en cada página vía `onFirstPage`/`onLaterPages`),
parametrizado por `EncabezadoConfig`/`PieConfig` de la plantilla en vez de
estar hardcodeado como en el motor legado (`quotetrip/pdf/legacy.py`)."""

import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader

# clave en `EncabezadoConfig.lineas_derecha` -> (clave en `glob`, es la línea
# principal/en negrita). Solo "razon_social" es principal — coincide con el
# motor legado, donde razón social siempre iba en negrita y NIT/RNT en gris.
_CAMPOS_ENCABEZADO = {
    "razon_social": ("razon_social", True),
    "nit": ("nit", False),
    "rnt": ("rnt", False),
}
# Etiqueta a anteponer al valor de las líneas no principales — un NIT/RNT
# sin etiquetar es ambiguo en cualquier plantilla, así que esto aplica
# siempre, no solo en "Clásica".
_ETIQUETAS_ENCABEZADO = {"nit": "NIT", "rnt": "RNT"}
_CAMPOS_PIE = {"ciudad": "ciudad", "telefonos": "telefonos", "contacto": "contacto"}
# Estilo "membrete" (modelo de Word de la agencia): gris #767171 en negrita
# para todo el bloque de cuenta y el pie; "RNT Nº 123" en vez de "RNT: 123".
_GRIS_MEMBRETE = colors.HexColor("#767171")
_AZUL_ENLACE = colors.HexColor("#0563C1")
_ETIQUETAS_MEMBRETE = {"nit": "NIT", "rnt": "RNT Nº"}
# Primer correo o web de una línea del pie (se pinta en azul subrayado).
_RE_ENLACE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?:https?://|www\.)[^\s]+", re.I)


def _dibujar_ondas(canvas, ancho, alto, color):
    """Ondas decorativas del modelo de Word: una banda curva que nace fina
    arriba a la izquierda y se ensancha hacia la esquina superior derecha
    (por debajo del bloque de razón social/NIT/RNT), y otra en el pie que
    nace gruesa abajo a la izquierda y se afina hacia la derecha. Medidas
    tomadas del render del .doc (carta, 612x792 pt) y escaladas al ancho
    real de la página."""
    canvas.saveState()
    canvas.setFillColor(color)
    canvas.setStrokeColor(color)
    w = ancho
    # Superior: borde de arriba pegado al margen hasta ~44% del ancho y
    # luego baja casi recto hasta 85 pt en el borde derecho; borde de abajo
    # de 6 pt (izquierda) a 86 pt (derecha) — una media luna que se afina
    # hacia la derecha, por debajo del bloque de razón social/NIT/RNT.
    p = canvas.beginPath()
    p.moveTo(0, alto)
    p.lineTo(0.44 * w, alto)
    p.curveTo(0.62 * w, alto - 27, 0.82 * w, alto - 56, w, alto - 85)
    p.lineTo(w, alto - 87)
    p.curveTo(0.7 * w, alto - 52, 0.3 * w, alto - 18, 0, alto - 6)
    p.close()
    canvas.drawPath(p, fill=1, stroke=0)
    # Inferior: nace fina a 56-59 pt en el borde izquierdo, el borde de
    # abajo toca el pie de página a mitad de ancho y el de arriba baja
    # hasta 10 pt en el borde derecho.
    p = canvas.beginPath()
    p.moveTo(0, 59)
    p.curveTo(0.3 * w, 37, 0.6 * w, 14, w, 10)
    p.lineTo(w, 0)
    p.lineTo(0.5 * w, 0)
    p.curveTo(0.35 * w, 12, 0.12 * w, 40, 0, 56)
    p.close()
    canvas.drawPath(p, fill=1, stroke=0)
    canvas.restoreState()


def _linea_pie_membrete(canvas, x_centro, y, linea, fuente, tamano):
    """Línea del pie centrada en gris negrita; si contiene un correo o una
    web, ese tramo va en azul subrayado (como los hipervínculos del .doc)."""
    m = _RE_ENLACE.search(linea)
    tramos = (
        [(linea[: m.start()], False), (m.group(0), True), (linea[m.end() :], False)]
        if m
        else [(linea, False)]
    )
    total = sum(canvas.stringWidth(txt, fuente, tamano) for txt, _ in tramos)
    x = x_centro - total / 2.0
    for txt, es_enlace in tramos:
        if not txt:
            continue
        ancho_txt = canvas.stringWidth(txt, fuente, tamano)
        canvas.setFillColor(_AZUL_ENLACE if es_enlace else _GRIS_MEMBRETE)
        canvas.drawString(x, y, txt)
        if es_enlace:
            canvas.setStrokeColor(_AZUL_ENLACE)
            canvas.setLineWidth(0.6)
            canvas.line(x, y - 1.2, x + ancho_txt, y - 1.2)
        x += ancho_txt


def construir_encabezado_pie(glob: dict, template):
    """Devuelve la función `dibujar(canvas, doc)` que ReportLab invoca en
    cada página (`SimpleDocTemplate.build(..., onFirstPage=dibujar,
    onLaterPages=dibujar)`)."""
    tema = template.tema
    encabezado = template.encabezado
    pie = template.pie
    c_prim = colors.HexColor(tema.color_primario or glob["color_primario"])
    c_sec = colors.HexColor(tema.color_secundario or glob["color_secundario"])
    logo_path = glob.get("logo_path")

    membrete = encabezado.estilo == "membrete"
    pie_membrete = pie.estilo == "membrete"

    def dibujar(canvas, doc):
        ancho, alto = doc.pagesize
        canvas.saveState()
        if membrete:
            _dibujar_ondas(canvas, ancho, alto, c_prim)

        # ---- Logo ----
        if encabezado.mostrar_logo and logo_path and Path(logo_path).exists():
            try:
                ir = ImageReader(str(logo_path))
                iw, ih = ir.getSize()
                logo_h = encabezado.logo_alto_cm * cm
                logo_w = logo_h * (iw / ih) if ih else 0
                if encabezado.logo_posicion == "derecha":
                    x = ancho - doc.rightMargin - logo_w
                elif encabezado.logo_posicion == "centro":
                    x = (ancho - logo_w) / 2.0
                else:
                    x = doc.leftMargin
                canvas.drawImage(
                    ir,
                    x,
                    (alto - 0.4 * cm - logo_h) if membrete else (alto - 2.35 * cm),
                    width=logo_w,
                    height=logo_h,
                    mask="auto",
                    preserveAspectRatio=True,
                )
            except Exception:
                pass

        # ---- Datos de la cuenta (bloque alineado a la derecha) ----
        # Membrete: posiciones medidas sobre el .doc convertido a PDF (primera
        # línea a ~26 pt del borde, interlineado 11.5 pt, borde derecho a
        # 18 pt de la hoja — el cuadro de texto del .doc sobresale del margen).
        top_y = alto - (26 if membrete else 1.35 * cm)
        paso_lineas = 11.5 if membrete else 0.42 * cm
        x_derecha = ancho - (18 if membrete else doc.rightMargin)
        linea_actual = 0
        for clave in encabezado.lineas_derecha:
            info = _CAMPOS_ENCABEZADO.get(clave)
            if not info:
                continue
            campo, es_principal = info
            valor = glob.get(campo)
            if not valor:
                continue
            etiqueta = (_ETIQUETAS_MEMBRETE if membrete else _ETIQUETAS_ENCABEZADO).get(clave)
            # Algunas cuentas ya escriben la etiqueta como parte del propio
            # dato (ej. "NIT 900.123.456-7", como sugiere el placeholder de
            # `auth.py`); otras guardan solo el número pelado. Evita
            # duplicarla ("NIT: NIT 900...") cuando ya está presente.
            if etiqueta and not valor.strip().upper().startswith(etiqueta.split()[0].upper()):
                texto = f"{etiqueta} {valor}" if membrete else f"{etiqueta}: {valor}"
            else:
                texto = valor
            if membrete:
                canvas.setFillColor(_GRIS_MEMBRETE)
                canvas.setFont("Helvetica-Bold", 7.5)
            elif es_principal:
                color_principal = c_prim if encabezado.color_razon_social == "primario" else c_sec
                canvas.setFillColor(color_principal)
                canvas.setFont("Helvetica-Bold", 10)
            else:
                canvas.setFillColor(colors.HexColor("#333333"))
                canvas.setFont("Helvetica", 9)
            canvas.drawRightString(x_derecha, top_y - linea_actual * paso_lineas, texto)
            linea_actual += 1

        if encabezado.mostrar_linea_separadora and not membrete:
            canvas.setStrokeColor(c_prim)
            canvas.setLineWidth(1.0)
            canvas.line(doc.leftMargin, alto - 2.75 * cm, ancho - doc.rightMargin, alto - 2.75 * cm)

        # ---- Pie: línea separadora + datos de contacto centrados ----
        if pie.mostrar_linea_separadora and not pie_membrete:
            canvas.setStrokeColor(c_prim)
            canvas.setLineWidth(1.0)
            canvas.line(doc.leftMargin, 2.45 * cm, ancho - doc.rightMargin, 2.45 * cm)
        canvas.setFillColor(colors.HexColor("#444444"))
        canvas.setFont("Helvetica", 8.5)
        cy = 2.05 * cm
        # Cada campo puede traer varias líneas reales (\n) — p.ej. una
        # cuenta que quiera mostrar dos oficinas o el bloque completo de
        # contacto del diseño original, no solo un dato por campo.
        lineas_pie = []
        for c in pie.lineas:
            valor = glob.get(_CAMPOS_PIE.get(c))
            if not valor:
                continue
            lineas_pie.extend(sub.strip() for sub in valor.split("\n") if sub.strip())
        paso = (
            min(0.38 * cm, 1.2 * cm / max(1, len(lineas_pie) - 1))
            if len(lineas_pie) > 4
            else 0.38 * cm
        )
        if pie_membrete:
            # Bloque de pie anclado sobre la onda inferior, en gris negrita
            # 9 pt como en el .doc — crece hacia arriba si hay más líneas.
            paso = 0.37 * cm
            cy = 0.95 * cm - 5 + (len(lineas_pie) - 1) * paso
            canvas.setFont("Helvetica-Bold", 9)
            for i, linea in enumerate(lineas_pie):
                _linea_pie_membrete(canvas, ancho / 2.0, cy - i * paso, linea, "Helvetica-Bold", 9)
        else:
            for i, linea in enumerate(lineas_pie):
                canvas.drawCentredString(ancho / 2.0, cy - i * paso, linea)

        canvas.restoreState()

    return dibujar

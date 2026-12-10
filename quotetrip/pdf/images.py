# -*- coding: utf-8 -*-
"""Utilidades de imagen (Streamlit UploadedFile -> archivo compatible con
ReportLab): normalización a PNG RGB, archivos temporales y el logo fijo de
la cuenta. Movido tal cual desde el antiguo `quotetrip/pdf.py` (Fase 0 del
sistema de plantillas) — sin cambios de comportamiento."""

import io
import os
import tempfile
from pathlib import Path

from PIL import Image
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image as RLImage


def _a_png_rgb(raw_bytes: bytes) -> Image.Image:
    """Convierte bytes de imagen a un Image PIL en RGB con fondo blanco
    (si tenía transparencia)."""
    img = Image.open(io.BytesIO(raw_bytes))
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fondo = Image.new("RGBA", img.size, (255, 255, 255, 255))
        fondo.paste(img, (0, 0), img)
        return fondo.convert("RGB")
    return img.convert("RGB")


def preparar_imagen(raw_bytes: bytes, carpeta_tmp: str) -> str:
    """Guarda la imagen como PNG RGB en un archivo temporal y devuelve la ruta."""
    fd, ruta = tempfile.mkstemp(suffix=".png", dir=carpeta_tmp)
    os.close(fd)
    _a_png_rgb(raw_bytes).save(ruta, format="PNG")
    return ruta


def guardar_firma_cuenta(raw_bytes: bytes, destino: Path) -> str:
    """Guarda la firma escaneada como PNG con fondo transparente: los
    píxeles casi blancos (fondo del papel/escáner) pasan a transparentes,
    para poder superponerla al texto de la firma sin taparlo, como en el
    modelo de Word."""
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
    fondo = Image.new("RGBA", img.size, (255, 255, 255, 255))
    fondo.alpha_composite(img)
    datos = [
        (r, g, b, 0) if min(r, g, b) > 225 else (r, g, b, 255)
        for r, g, b, _ in fondo.getdata()
    ]
    fondo.putdata(datos)
    bbox = fondo.getbbox()
    if bbox:
        fondo = fondo.crop(bbox)
    destino.parent.mkdir(parents=True, exist_ok=True)
    fondo.save(destino, format="PNG")
    return str(destino)


def guardar_logo_cuenta(raw_bytes: bytes, destino: Path) -> str:
    """Guarda el logo de una cuenta en una ruta fija (se sobreescribe si ya
    existía). A diferencia de `preparar_imagen`, no es temporal. Conserva la
    transparencia (PNG RGBA): antes se aplanaba a RGB con fondo blanco y el
    logo salía con un recuadro blanco sobre las ondas del membrete."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(io.BytesIO(raw_bytes))
    tiene_alfa = img.mode in ("RGBA", "LA") or (
        img.mode == "P" and "transparency" in img.info
    )
    (img.convert("RGBA") if tiene_alfa else img.convert("RGB")).save(destino, format="PNG")
    return str(destino)


def _imagen_flowable(ruta: str, ancho_max: float, alto_max: float = 19 * cm) -> RLImage:
    """Imagen ReportLab escalada proporcionalmente al ancho útil."""
    iw, ih = ImageReader(ruta).getSize()
    ratio = iw / ih if ih else 1
    ancho, alto = ancho_max, ancho_max / ratio
    if alto > alto_max:
        alto, ancho = alto_max, alto_max * ratio
    return RLImage(ruta, width=ancho, height=alto)

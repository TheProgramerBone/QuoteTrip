# -*- coding: utf-8 -*-
"""Infantes (suman al total y se reparten entre los que pagan) y la TRM
automática (vigente hoy, sin reintentar en cada clic si no hay internet)."""

import io

from pypdf import PdfReader

from quotetrip.calculos import calcular_opcion, texto_pasajeros
from quotetrip.pdf.engine.renderer import renderizar_plantilla
from quotetrip.pdf.presets import obtener_preset

_SERV = [{"desc": "Vuelos", "monto": 1_000_000, "comision": 100_000, "base": "persona"}]


def test_infante_suma_al_total_y_se_reparte_entre_los_que_pagan():
    sin = calcular_opcion(2, 0, False, 0, _SERV)
    con = calcular_opcion(2, 0, False, 0, _SERV, infantes=1, valor_infante=300_000)
    assert con["personas"] == 2
    assert con["total_grupo"] == sin["total_grupo"] + 300_000
    assert con["valor_pasajero"] * con["personas"] == con["total_grupo"]
    assert con["comision_total"] == sin["comision_total"]  # el infante es costo puro


def test_infante_en_cero_no_cambia_nada():
    assert calcular_opcion(2, 1, False, 0, _SERV, infantes=1, valor_infante=0)[
        "total_grupo"
    ] == calcular_opcion(2, 1, False, 0, _SERV)["total_grupo"]


def test_texto_pasajeros_lista_infantes_sin_contarlos():
    assert texto_pasajeros(2, 0, 1) == "Pasajeros: 2 adultos + 1 infante  ·  2 pasajeros"


def test_pdf_muestra_infantes(glob_de_prueba, opcion_de_prueba):
    op = opcion_de_prueba(adultos=2)
    op["infantes"] = 1
    lector = PdfReader(
        io.BytesIO(renderizar_plantilla(obtener_preset("clasica"), glob_de_prueba, [op]))
    )
    texto = " ".join(p.extract_text() for p in lector.pages)
    assert "2 PASAJEROS + 1 INFANTE" in texto
    assert "+ 1 infante" in texto


def test_trm_sin_internet_no_reintenta_en_cada_llamada(tmp_path, monkeypatch):
    import quotetrip.trm as trm

    monkeypatch.setattr(trm, "TRM_CACHE_PATH", tmp_path / "trm.json")
    monkeypatch.setattr(trm, "_ultimo_fallo", 0.0)
    llamadas = []

    def falla(*a, **k):
        llamadas.append(1)
        raise OSError("sin red")

    monkeypatch.setattr(trm.urllib.request, "urlopen", falla)
    assert trm.obtener_trm() is None
    assert trm.obtener_trm() is None
    assert len(llamadas) == 1  # el segundo intento espera el backoff
    trm.obtener_trm(forzar=True)  # el botón sí reintenta siempre
    assert len(llamadas) == 2


def test_redondeo_total_cuadra_con_valor_por_pasajero(monkeypatch):
    """Regresión 1.7.0: 3.325.000 -> 3.330.000 por pasajero, pero el total
    6.650.000 se redondeaba aparte y quedaba igual (no 6.660.000)."""
    import quotetrip.cotizacion_ui as ui

    monkeypatch.setattr(
        ui.st, "session_state", {"redondear": True, "modo_redondeo_valor": "arriba_10k"}
    )
    calc = calcular_opcion(2, 0, False, 0, _SERV, infantes=1, valor_infante=4_450_000)
    r = ui._redondear_calc(calc, "COP")
    assert r["valor_pasajero"] == 3_330_000
    assert r["total_grupo"] == r["valor_pasajero"] * 2


def test_logo_png_conserva_transparencia(tmp_path):
    from PIL import Image

    from quotetrip.pdf import guardar_logo_cuenta

    buf = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(buf, "PNG")
    ruta = guardar_logo_cuenta(buf.getvalue(), tmp_path / "logo.png")
    img = Image.open(ruta)
    assert img.mode == "RGBA" and img.getpixel((0, 0))[3] == 0

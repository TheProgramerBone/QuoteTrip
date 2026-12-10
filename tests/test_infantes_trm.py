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


def test_cargar_cotizacion_sin_compartir_restaura_vuelos_por_opcion(monkeypatch):
    """Regresión: con "compartir vuelos y traslados" desactivado, al cargar
    del historial los vuelos/traslados de cada opción quedaban desmarcados
    y sin precio (solo se restauraban hotel/seguro/otros)."""
    import json

    import quotetrip.cotizacion_ui as ui

    estado = {"opciones": [{"id": 1}], "next_opt_id": 2}
    monkeypatch.setattr(ui.st, "session_state", estado)
    datos = {
        "cliente": "X",
        "fecha_cotiz": "2026-12-10",
        "compartir": False,
        "servicios_compartidos": [],
        "opciones": [
            {
                "nombre": "Opción 1",
                "adultos": 2,
                "servicios": [
                    {"clave": "vuelos", "desc": "Vuelos", "monto": 1_710_200, "base": "persona"},
                    {"clave": "traslados", "desc": "Traslados", "monto": 139_000, "base": "total"},
                ],
            }
        ],
    }
    ui.cargar_cotizacion_en_formulario(json.dumps(datos))
    oid = estado["opciones"][0]["id"]
    assert estado[f"chk_vuelos_{oid}"] is True
    assert estado[f"cost_vuelos_{oid}"] == 1_710_200
    assert estado[f"cost_traslados_{oid}"] == 139_000


def test_editor_conserva_diseno_de_clasica(monkeypatch):
    """Regresión: guardar una copia de Clásica desde el editor perdía el
    estilo membrete, la ficha del hotel, tamaños por sección, etc."""
    import quotetrip.plantillas_ui as pui

    monkeypatch.setattr(pui.st, "session_state", {})
    clasica = obtener_preset("clasica")
    pui._seed_editor_state("x", clasica)
    d = pui._construir_definicion_desde_widgets("x", "clasica")
    assert d.encabezado.estilo == "membrete" and d.pie.estilo == "membrete"
    assert d.encabezado.color_razon_social == "primario"
    secc = {s.tipo: s for s in d.secciones}
    assert secc["hotel_fechas"].opciones.get("formato") == "ficha"
    assert secc["titulo"].estilo.tamano_pt == 14
    assert secc["nota_legal"].opciones.get("etiqueta_roja") is True


def test_alternar_compartir_conserva_vuelos(monkeypatch):
    import quotetrip.cotizacion_ui as ui

    estado = {
        "opciones": [{"id": 1}, {"id": 2}],
        "compartir": False,  # ya desmarcada por el usuario
        "chk_vuelos_shared": True,
        "cost_vuelos_shared": 900_000,
        "mon_vuelos_shared": "USD",
    }
    monkeypatch.setattr(ui.st, "session_state", estado)
    ui.sincronizar_compartir()
    assert estado["chk_vuelos_1"] and estado["chk_vuelos_2"]
    assert estado["cost_vuelos_2"] == 900_000 and estado["mon_vuelos_1"] == "USD"
    # y de vuelta: de la primera opción a compartido
    estado.update(compartir=True, cost_vuelos_1=500_000)
    del estado["cost_vuelos_shared"]
    ui.sincronizar_compartir()
    assert estado["cost_vuelos_shared"] == 500_000


def test_recargar_valor_menor_en_usd_no_multiplica_por_trm(monkeypatch):
    import json

    import quotetrip.cotizacion_ui as ui

    estado = {"opciones": [{"id": 1}], "next_opt_id": 2, "moneda_entrada": "USD"}
    monkeypatch.setattr(ui.st, "session_state", estado)
    op = {
        "nombre": "O",
        "adultos": 1,
        "menores": 1,
        "infantes": 1,
        "tarifa_menor_dif": True,
        "valor_menor": 697_274,
        "valor_infante": 348_637,
        "valor_menor_original": 200,
        "valor_infante_original": 100,
        "moneda_entrada": "USD",
        "servicios": [],
    }
    datos = {"cliente": "X", "compartir": False, "servicios_compartidos": [], "opciones": [op]}
    ui.cargar_cotizacion_en_formulario(json.dumps(datos))
    oid = estado["opciones"][0]["id"]
    assert estado[f"vm_{oid}"] == 200 and estado[f"vi_{oid}"] == 100
    assert estado["moneda_entrada"] == "USD"

# -*- coding: utf-8 -*-
"""Pestaña "Plantillas": biblioteca de plantillas preestablecidas y
personalizadas (crear, duplicar, editar, renombrar, eliminar, marcar como
predeterminada) y el editor visual con vista previa en vivo.

Sigue los mismos patrones de UI que el resto de QuoteTrip: listas tipo
`st.expander`/columnas con botones de acción (`render_tab_historial` en
`cotizacion_ui.py`), mutación de `session_state` solo vía `on_click=`
cuando el widget afectado ya se renderizó antes en el mismo paso de
script, y confirmación en dos pasos para acciones destructivas
(`confirmar_borrado` en `cotizacion_ui.py`)."""

import base64
import copy
import dataclasses
import uuid

import streamlit as st

from .db import (
    actualizar_cuenta,
    actualizar_plantilla,
    borrar_plantilla,
    crear_plantilla,
    obtener_plantilla,
    obtener_plantillas,
)
from .pdf.models import (
    AJUSTES_IMAGEN,
    ALINEACIONES,
    APLICAR_EN_CATALOGO,
    CAMPOS_DINAMICOS,
    ELEMENTO_TAMANO_MAX_CM,
    ELEMENTO_TAMANO_MIN_CM,
    FORMAS_CATALOGO,
    FUENTE_POR_DEFECTO,
    FUENTES_CATALOGO,
    LAYOUTS_SERVICIOS,
    LOGO_ALTO_MAX_CM,
    LOGO_ALTO_MIN_CM,
    MARGEN_MAX_CM,
    MARGEN_MIN_CM,
    ORIENTACIONES,
    POSICIONES_LOGO,
    ROTACION_MAX_GRADOS,
    ROTACION_MIN_GRADOS,
    SECCIONES_BLOQUEADAS,
    TAMANO_FUENTE_MAX_PT,
    TAMANO_FUENTE_MIN_PT,
    TAMANOS_PAGINA,
    TIPOS_ELEMENTO,
    ElementoLibre,
    EncabezadoConfig,
    EstiloSeccion,
    PaginaConfig,
    PieConfig,
    SeccionConfig,
    TemaConfig,
    TemplateDefinition,
    etiqueta_campo,
    validar_plantilla,
)
from .pdf.presets import PRESET_POR_DEFECTO, listar_presets, obtener_preset
from .pdf.preview import renderizar_previsualizacion

ETIQUETAS_SECCION = {
    "fecha": "Fecha",
    "titulo": "Título",
    "etiqueta_opcion": "Nombre de la opción",
    "pasajeros": "Pasajeros",
    "hotel_fechas": "Hotel y fechas",
    "precios": "Precios",
    "servicios": "Servicios incluidos",
    "nota_legal": "Nota legal",
    "firma": "Firma",
    "anexos": "Anexos (vuelos/hotel)",
}

_ETIQUETAS_ALINEACION = {"izquierda": "Izquierda", "centro": "Centro", "derecha": "Derecha"}
_ETIQUETAS_POSICION_LOGO = {"izquierda": "Izquierda", "centro": "Centro", "derecha": "Derecha"}
_ETIQUETAS_ORIENTACION = {"vertical": "Vertical", "horizontal": "Horizontal"}
_ETIQUETAS_LAYOUT_SERVICIOS = {"text": "Como texto", "table": "Como tabla"}
_ETIQUETAS_TIPO_ELEMENTO = {"texto": "📝 Texto", "imagen": "🖼️ Imagen", "forma": "⬛ Forma"}
_ETIQUETAS_FORMA = {
    "rectangulo": "Rectángulo",
    "rectangulo_redondeado": "Rectángulo redondeado",
    "elipse": "Elipse / círculo",
    "linea": "Línea",
}
_ETIQUETAS_AJUSTE_IMAGEN = {
    "contain": "Ajustar sin recortar",
    "cover": "Rellenar la caja (recorta)",
    "stretch": "Estirar (puede deformar)",
}
_ETIQUETAS_APLICAR_EN = {
    "todas": "Todas las páginas",
    "primera": "Solo la primera página (portada)",
    "siguientes": "Todas menos la primera",
}

# Campos de la cuenta que afectan a la vista previa — se usan como parte de
# la clave de caché (ver `_preview_cacheada`).
_CAMPOS_CUENTA_PREVIEW = (
    "razon_social",
    "nit",
    "rnt",
    "ciudad",
    "telefonos",
    "contacto",
    "logo_path",
    "color_primario",
    "color_secundario",
    "firma_nombre",
    "firma_cargo",
)


# ----------------------------------------------------------------------
# Entrada
# ----------------------------------------------------------------------
def esta_editando_plantilla() -> bool:
    """`True` mientras el editor de plantillas está abierto — `app.py` lo
    usa para decidir si mostrar el editor a pantalla completa (sin la
    barra de pestañas) en vez de las pestañas normales."""
    return bool(st.session_state.get("plantillas_editando_id"))


def render_tab_plantillas(cuenta: dict):
    """Pestaña "Plantillas": solo la biblioteca. El editor (cuando
    `esta_editando_plantilla()` es `True`) lo renderiza `app.py` a pantalla
    completa vía `render_editor_plantilla`, no aquí — así al editar no
    convive con Cotización/Historial/Ayuda detrás de una barra de
    pestañas, se siente como abrir una pantalla propia."""
    st.markdown("## 🎨 Plantillas")
    if st.session_state.pop("plantillas_guardado_ok", False):
        st.success("Plantilla guardada.")
    _render_biblioteca(cuenta)


def render_editor_plantilla(cuenta: dict):
    """Punto de entrada público del editor a pantalla completa (ver
    `esta_editando_plantilla`)."""
    _render_editor(cuenta)


# ----------------------------------------------------------------------
# Vista previa (cacheada)
# ----------------------------------------------------------------------
_ZOOM_DPI_BASE = 110  # el mismo default histórico de renderizar_previsualizacion()


@st.cache_data(show_spinner=False, ttl=300)
def _preview_desde_json(definicion_json: str, cuenta_valores: tuple, dpi: int) -> bytes:
    definicion = TemplateDefinition.from_json(definicion_json)
    cuenta = dict(zip(_CAMPOS_CUENTA_PREVIEW, cuenta_valores))
    return renderizar_previsualizacion(definicion, cuenta, dpi=dpi)


def _preview_cacheada(definicion: TemplateDefinition, cuenta: dict, zoom_pct: int = 100) -> bytes:
    """`zoom_pct`: re-renderiza a más/menos DPI (no solo escala el PNG ya
    rasterizado) para que la vista previa siga nítida al acercar el zoom
    del editor — que es independiente del zoom/tamaño de ventana del
    sistema operativo, ver punto 34 del plan."""
    cuenta_valores = tuple((cuenta or {}).get(c) for c in _CAMPOS_CUENTA_PREVIEW)
    dpi = max(40, round(_ZOOM_DPI_BASE * zoom_pct / 100))
    return _preview_desde_json(definicion.to_json(), cuenta_valores, dpi)


# ----------------------------------------------------------------------
# Biblioteca
# ----------------------------------------------------------------------
def _render_biblioteca(cuenta: dict):
    predeterminada_id = cuenta.get("plantilla_predeterminada_id") or PRESET_POR_DEFECTO

    st.caption(
        "Elige el diseño de tus cotizaciones en PDF. Usa una plantilla "
        "preestablecida tal cual, o duplícala para crear la tuya propia y "
        "personalizarla — colores, tipografía, logo, orden de secciones."
    )

    st.markdown("### Preestablecidas")
    for preset in listar_presets():
        _fila_plantilla(
            preset,
            es_preset=True,
            es_predeterminada=(preset.id == predeterminada_id),
            cuenta=cuenta,
        )

    st.markdown("### Mis plantillas")
    filas_custom = obtener_plantillas()
    if not filas_custom:
        st.info(
            "Todavía no tienes plantillas propias. Duplica una preestablecida "
            "para empezar a personalizarla."
        )
    for fila in filas_custom:
        definicion = TemplateDefinition.from_json(fila["definicion_json"])
        _fila_plantilla(
            definicion,
            es_preset=False,
            es_predeterminada=(fila["id"] == predeterminada_id),
            cuenta=cuenta,
        )

    st.divider()
    st.markdown("### + Crear plantilla")
    opciones_base = {p.id: p.nombre for p in listar_presets()}
    st.selectbox(
        "Empezar a partir de",
        options=list(opciones_base.keys()),
        format_func=lambda k: opciones_base[k],
        key="nueva_plantilla_base",
    )
    st.button("Crear plantilla", on_click=_crear_desde_preset)


def _fila_plantilla(
    definicion: TemplateDefinition, es_preset: bool, es_predeterminada: bool, cuenta: dict
):
    with st.container(border=True):
        col_preview, col_info, col_acciones = st.columns([1, 2, 2])
        with col_preview:
            try:
                st.image(_preview_cacheada(definicion, cuenta), use_container_width=True)
            except Exception:
                st.caption("Vista previa no disponible")
        with col_info:
            estrella = "★ " if es_predeterminada else ""
            st.markdown(f"**{estrella}{definicion.nombre}**")
            st.caption("Preestablecida" if es_preset else "Personalizada")
        with col_acciones:
            if es_predeterminada:
                st.success("Predeterminada", icon="⭐")
            else:
                st.button(
                    "Usar como predeterminada",
                    key=f"pred_{definicion.id}",
                    on_click=_marcar_predeterminada,
                    args=(definicion.id,),
                    use_container_width=True,
                )
            st.button(
                "Duplicar",
                key=f"dup_{definicion.id}",
                on_click=_duplicar_plantilla,
                args=(definicion,),
                use_container_width=True,
            )
            if not es_preset:
                st.button(
                    "Editar",
                    key=f"edit_{definicion.id}",
                    on_click=_abrir_editor,
                    args=(definicion.id, False),
                    use_container_width=True,
                )
                _boton_eliminar(definicion)


def _boton_eliminar(definicion: TemplateDefinition):
    flag = f"confirmar_borrado_plantilla_{definicion.id}"
    if not st.session_state.get(flag):
        st.button(
            "Eliminar",
            key=f"del_{definicion.id}",
            on_click=_set_flag,
            args=(flag, True),
            use_container_width=True,
        )
        return
    st.warning(f"¿Eliminar «{definicion.nombre}»? No se puede deshacer.")
    c1, c2 = st.columns(2)
    with c1:
        st.button(
            "Sí, eliminar",
            key=f"delok_{definicion.id}",
            type="primary",
            on_click=_eliminar_plantilla,
            args=(definicion.id, flag),
            use_container_width=True,
        )
    with c2:
        st.button(
            "Cancelar",
            key=f"delcancel_{definicion.id}",
            on_click=_set_flag,
            args=(flag, False),
            use_container_width=True,
        )


# ----------------------------------------------------------------------
# Callbacks de la biblioteca (siempre `on_click=`, nunca dentro de un
# `if st.button(...):` — ver nota de módulo).
# ----------------------------------------------------------------------
def _set_flag(clave: str, valor: bool):
    st.session_state[clave] = valor


def _marcar_predeterminada(id_: str):
    actualizar_cuenta({"plantilla_predeterminada_id": id_})


def _duplicar_plantilla(definicion: TemplateDefinition):
    copia = definicion.clonar(f"Copia de {definicion.nombre}")
    crear_plantilla(copia.id, copia.nombre, copia.base_id, copia.to_json())
    _abrir_editor(copia.id, False)


def _crear_desde_preset():
    id_preset = st.session_state.get("nueva_plantilla_base") or PRESET_POR_DEFECTO
    _duplicar_plantilla(obtener_preset(id_preset))


def _eliminar_plantilla(id_: str, flag: str):
    borrar_plantilla(id_)
    st.session_state[flag] = False


def _abrir_editor(id_: str, es_preset: bool):
    definicion = (
        obtener_preset(id_)
        if es_preset
        else TemplateDefinition.from_json(obtener_plantilla(id_)["definicion_json"])
    )
    _seed_editor_state(id_, definicion)


def _cerrar_editor():
    st.session_state["plantillas_editando_id"] = None


def _guardar_plantilla(id_: str, base_id: str | None):
    definicion = _construir_definicion_desde_widgets(id_, base_id)
    validar_plantilla(definicion)
    actualizar_plantilla(id_, nombre=definicion.nombre, definicion_json=definicion.to_json())
    st.session_state["plantillas_editando_id"] = None
    st.session_state["plantillas_guardado_ok"] = True


# ----------------------------------------------------------------------
# Deshacer/rehacer (Fase 5 del plan "editor visual")
# ----------------------------------------------------------------------
# Cubre las mutaciones ESTRUCTURALES del editor (mover/reordenar secciones
# o capas, añadir/eliminar/duplicar/agrupar/alinear/mover elementos) —
# deliberadamente NO cada tecla escrita en un campo de texto o cada click
# de un color picker: Streamlit no tiene un punto de enganche único donde
# interceptar esas ediciones sueltas sin envolver cada widget, y la
# mayoría de editores tipo Canva tampoco deshacen letra por letra. Un
# snapshot completo (JSON pequeño: una plantilla, no un documento grande)
# es más simple y suficientemente barato que un patch por campo — "elige
# la solución sencilla" del plan de fases.
_UNDO_MAX_HISTORIAL = 30


def _snapshot_estado(id_: str) -> str:
    """El JSON que guarda/restaura el historial. `base_id=None` a
    propósito: el historial no lo necesita (solo `_guardar_plantilla` lo
    usa al construir la definición final)."""
    return _construir_definicion_desde_widgets(id_, None).to_json()


def _push_undo(id_: str):
    """Llamar ANTES de aplicar una mutación estructural: guarda el estado
    previo en la pila de deshacer y vacía la de rehacer (una acción nueva
    invalida cualquier "adelante" que hubiera)."""
    p = f"pe_{id_}_"
    pila = st.session_state.setdefault(p + "undo", [])
    pila.append(_snapshot_estado(id_))
    if len(pila) > _UNDO_MAX_HISTORIAL:
        del pila[0]
    st.session_state[p + "redo"] = []


def _deshacer(id_: str):
    p = f"pe_{id_}_"
    pila = st.session_state.get(p + "undo", [])
    if not pila:
        return
    anterior = pila.pop()
    redo = st.session_state.setdefault(p + "redo", [])
    redo.append(_snapshot_estado(id_))
    _seed_editor_state(id_, TemplateDefinition.from_json(anterior), reset_historial=False)


def _rehacer(id_: str):
    p = f"pe_{id_}_"
    redo = st.session_state.get(p + "redo", [])
    if not redo:
        return
    siguiente = redo.pop()
    pila = st.session_state.setdefault(p + "undo", [])
    pila.append(_snapshot_estado(id_))
    _seed_editor_state(id_, TemplateDefinition.from_json(siguiente), reset_historial=False)


def _mover_seccion(id_: str, tipo: str, direccion: int):
    clave = f"pe_{id_}_orden"
    orden = st.session_state.get(clave, [])
    i = orden.index(tipo)
    j = i + direccion
    if 0 <= j < len(orden):
        _push_undo(id_)
        orden[i], orden[j] = orden[j], orden[i]
    st.session_state[clave] = orden


def _mover_capa(id_: str, elemento_id: str, direccion: str):
    """Reordena `elementos_orden`, que es a la vez el orden del panel
    "Capas" Y el orden de dibujo (`z_index` se deriva de la posición, ver
    `_elementos_desde_widgets`): índice 0 = más atrás, último índice = más
    adelante (se dibuja al final, encima de los demás).

    `direccion`: "frente" (al final de la lista), "fondo" (al principio),
    "subir"/"bajar" (un nivel — intercambia con el vecino, hacia adelante/
    atrás respectivamente)."""
    clave = f"pe_{id_}_elementos_orden"
    orden = st.session_state.get(clave, [])
    if elemento_id not in orden:
        return
    i = orden.index(elemento_id)
    if direccion == "frente" and i != len(orden) - 1:
        _push_undo(id_)
        orden.pop(i)
        orden.append(elemento_id)
    elif direccion == "fondo" and i != 0:
        _push_undo(id_)
        orden.pop(i)
        orden.insert(0, elemento_id)
    elif direccion == "subir" and i < len(orden) - 1:
        _push_undo(id_)
        orden[i + 1], orden[i] = orden[i], orden[i + 1]
    elif direccion == "bajar" and i > 0:
        _push_undo(id_)
        orden[i - 1], orden[i] = orden[i], orden[i - 1]
    st.session_state[clave] = orden


# ----------------------------------------------------------------------
# Selección + alinear/distribuir (Fase 3 del plan "editor visual")
# ----------------------------------------------------------------------
def _elementos_seleccionados(id_: str) -> list[str]:
    """Ids marcados con el checkbox "Sel" del panel Capas, en el mismo
    orden que `elementos_orden` — excluye siempre los bloqueados, aunque
    su clave "sel" quedara marcada (p.ej. si se bloqueó el elemento
    después de seleccionarlo): `_render_panel_capas` ya evita marcar uno
    bloqueado desde la UI, pero esta función no confía solo en eso."""
    p = f"pe_{id_}_"
    ss = st.session_state
    return [
        eid
        for eid in ss.get(p + "elementos_orden", [])
        if ss.get(p + f"el_{eid}_sel") and not ss.get(p + f"el_{eid}_bloqueado")
    ]


def _bbox(rects) -> tuple[float, float, float, float]:
    """`rects`: iterable de (x, y, ancho, alto). Devuelve el rectángulo
    envolvente (min_x, min_y, max_derecha, max_abajo) de todos ellos."""
    rects = list(rects)
    min_x = min(r[0] for r in rects)
    min_y = min(r[1] for r in rects)
    max_derecha = max(r[0] + r[2] for r in rects)
    max_abajo = max(r[1] + r[3] for r in rects)
    return min_x, min_y, max_derecha, max_abajo


def _posiciones_alineadas(rects: dict, modo: str) -> dict:
    """`rects`: {id: (x, y, ancho, alto)}. Devuelve {id: (eje, valor)} — el
    eje que `modo` no toca ("x" o "y") ni aparece en el resultado, el
    llamador solo actualiza el que corresponde. Alinea respecto al
    rectángulo envolvente de la selección (no respecto a la página), igual
    que la mayoría de editores de diseño al alinear varios objetos entre
    sí."""
    min_x, min_y, max_derecha, max_abajo = _bbox(rects.values())
    centro_x = (min_x + max_derecha) / 2
    centro_y = (min_y + max_abajo) / 2
    salida = {}
    for eid, (x, y, ancho, alto) in rects.items():
        if modo == "izquierda":
            salida[eid] = ("x", min_x)
        elif modo == "derecha":
            salida[eid] = ("x", max_derecha - ancho)
        elif modo == "centro_h":
            salida[eid] = ("x", centro_x - ancho / 2)
        elif modo == "arriba":
            salida[eid] = ("y", min_y)
        elif modo == "abajo":
            salida[eid] = ("y", max_abajo - alto)
        elif modo == "centro_v":
            salida[eid] = ("y", centro_y - alto / 2)
    return salida


def _posiciones_distribuidas(items: list, eje: str) -> dict:
    """`items`: lista de (id, posición, tamaño) en el eje `eje` ("x" o "y").
    Reparte huecos iguales entre los bordes más externos, manteniendo fijos
    el primero y el último (mismo criterio que "Distribuir" en Canva/
    Figma) — requiere al menos 3 elementos, si no hay huecos que igualar."""
    if len(items) < 3:
        return {}
    ordenados = sorted(items, key=lambda t: t[1])
    inicio = ordenados[0][1]
    fin = ordenados[-1][1] + ordenados[-1][2]
    suma_tamanos = sum(t[2] for t in ordenados)
    hueco = (fin - inicio - suma_tamanos) / (len(ordenados) - 1)
    salida = {}
    cursor = inicio
    for eid, _, tamano in ordenados:
        salida[eid] = cursor
        cursor += tamano + hueco
    return salida


def _clamp_posicion(valor: float) -> float:
    return round(min(max(valor, 0.0), 60.0), 2)


def _rect_widgets(id_: str, eid: str) -> tuple[float, float, float, float]:
    ep = f"pe_{id_}_el_{eid}_"
    ss = st.session_state
    return (
        ss.get(ep + "x", 1.0),
        ss.get(ep + "y", 1.0),
        ss.get(ep + "ancho", 5.0),
        ss.get(ep + "alto", 2.0),
    )


def _alinear(id_: str, modo: str):
    seleccion = _elementos_seleccionados(id_)
    if len(seleccion) < 2:
        return
    _push_undo(id_)
    rects = {eid: _rect_widgets(id_, eid) for eid in seleccion}
    ss = st.session_state
    for eid, (eje, valor) in _posiciones_alineadas(rects, modo).items():
        ss[f"pe_{id_}_el_{eid}_{eje}"] = _clamp_posicion(valor)


def _distribuir(id_: str, eje: str):
    seleccion = _elementos_seleccionados(id_)
    if len(seleccion) < 3:
        return
    _push_undo(id_)
    indice_tamano = 2 if eje == "x" else 3
    indice_pos = 0 if eje == "x" else 1
    items = [
        (eid, _rect_widgets(id_, eid)[indice_pos], _rect_widgets(id_, eid)[indice_tamano])
        for eid in seleccion
    ]
    ss = st.session_state
    for eid, valor in _posiciones_distribuidas(items, eje).items():
        ss[f"pe_{id_}_el_{eid}_{eje}"] = _clamp_posicion(valor)


def _render_barra_alinear(id_: str):
    n = len(_elementos_seleccionados(id_))
    if n < 2:
        st.caption(
            "Marca 2 o más elementos (checkbox «Sel» de cada capa) para "
            "alinearlos entre sí, o 3+ para distribuirlos."
        )
        return
    st.caption(f"{n} elementos seleccionados")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    botones_align = (
        (c1, "⬅ Izquierda", "izquierda"),
        (c2, "↔ Centro", "centro_h"),
        (c3, "➡ Derecha", "derecha"),
        (c4, "⬆ Arriba", "arriba"),
        (c5, "↕ Medio", "centro_v"),
        (c6, "⬇ Abajo", "abajo"),
    )
    for columna, etiqueta, modo in botones_align:
        with columna:
            st.button(
                etiqueta,
                key=f"pe_{id_}_alinear_{modo}",
                use_container_width=True,
                on_click=_alinear,
                args=(id_, modo),
            )
    if n >= 3:
        d1, d2 = st.columns(2)
        with d1:
            st.button(
                "▭ Distribuir horizontalmente",
                key=f"pe_{id_}_distribuir_x",
                use_container_width=True,
                on_click=_distribuir,
                args=(id_, "x"),
            )
        with d2:
            st.button(
                "▯ Distribuir verticalmente",
                key=f"pe_{id_}_distribuir_y",
                use_container_width=True,
                on_click=_distribuir,
                args=(id_, "y"),
            )


# ----------------------------------------------------------------------
# Grupos + duplicar/mover selección (Fase 4 del plan "editor visual")
# ----------------------------------------------------------------------
def _grupo_comun(id_: str, seleccion: list[str]) -> str | None:
    """Si `seleccion` (no vacía) comparte un mismo grupo (no `None`), lo
    devuelve; si está vacía, tiene grupos distintos, o ninguno tiene
    grupo, devuelve `None`."""
    if not seleccion:
        return None
    ss = st.session_state
    grupos = {ss.get(f"pe_{id_}_el_{eid}_grupo") for eid in seleccion}
    if len(grupos) == 1:
        (unico,) = grupos
        return unico
    return None


def _agrupar(id_: str):
    seleccion = _elementos_seleccionados(id_)
    if len(seleccion) < 2:
        return
    _push_undo(id_)
    nuevo_grupo = uuid.uuid4().hex
    for eid in seleccion:
        st.session_state[f"pe_{id_}_el_{eid}_grupo"] = nuevo_grupo


def _desagrupar(id_: str):
    seleccion = _elementos_seleccionados(id_)
    if not seleccion:
        return
    _push_undo(id_)
    for eid in seleccion:
        st.session_state[f"pe_{id_}_el_{eid}_grupo"] = None


def _duplicar_seleccionados(id_: str):
    """Duplica todos los elementos marcados con "Sel". Si comparten un
    mismo grupo, el duplicado queda agrupado entre sí bajo un grupo nuevo
    (no mezclado con el original); si no tienen grupo, quedan sueltos."""
    seleccion = _elementos_seleccionados(id_)
    if not seleccion:
        return
    _push_undo(id_)
    grupo_origen = _grupo_comun(id_, seleccion)
    nuevo_grupo = uuid.uuid4().hex if grupo_origen else None
    for eid in seleccion:
        _duplicar_elemento(id_, eid, nuevo_grupo_id=nuevo_grupo)


def _mover_seleccion(id_: str, dx: float, dy: float):
    """Desplaza todos los elementos seleccionados el mismo delta — el
    sustituto de "arrastrar un grupo" sin canvas de arrastre: mueve varios
    elementos (agrupados o no) como si fueran una unidad, sin tener que
    editar cada x/y por separado."""
    seleccion = _elementos_seleccionados(id_)
    if (not dx and not dy) or not seleccion:
        return
    _push_undo(id_)
    ss = st.session_state
    for eid in seleccion:
        ep = f"pe_{id_}_el_{eid}_"
        ss[ep + "x"] = _clamp_posicion(ss.get(ep + "x", 1.0) + dx)
        ss[ep + "y"] = _clamp_posicion(ss.get(ep + "y", 1.0) + dy)


def _render_barra_grupo(id_: str):
    seleccion = _elementos_seleccionados(id_)
    grupo_actual = _grupo_comun(id_, seleccion)
    p = f"pe_{id_}_"

    c1, c2, c3 = st.columns(3)
    with c1:
        st.button(
            "🗂️ Agrupar seleccionados",
            key=p + "agrupar",
            disabled=len(seleccion) < 2,
            help="Marca 2 o más elementos (checkbox «Sel») para agruparlos.",
            use_container_width=True,
            on_click=_agrupar,
            args=(id_,),
        )
    with c2:
        st.button(
            "✂️ Desagrupar",
            key=p + "desagrupar",
            disabled=not grupo_actual,
            help="Marca los elementos de un mismo grupo para separarlos.",
            use_container_width=True,
            on_click=_desagrupar,
            args=(id_,),
        )
    with c3:
        st.button(
            "⧉ Duplicar selección",
            key=p + "dup_seleccion",
            disabled=not seleccion,
            use_container_width=True,
            on_click=_duplicar_seleccionados,
            args=(id_,),
        )

    if seleccion:
        st.session_state.setdefault(p + "mover_dx", 0.0)
        st.session_state.setdefault(p + "mover_dy", 0.0)
        st.caption("Mover la selección completa (cm) — sustituto de arrastrarla con el mouse:")
        m1, m2, m3 = st.columns([1, 1, 2])
        with m1:
            st.number_input("Δx", -60.0, 60.0, key=p + "mover_dx", step=0.1)
        with m2:
            st.number_input("Δy", -60.0, 60.0, key=p + "mover_dy", step=0.1)
        with m3:
            st.button(
                "➤ Aplicar desplazamiento",
                key=p + "mover_aplicar",
                use_container_width=True,
                on_click=_mover_seleccion,
                args=(
                    id_,
                    st.session_state.get(p + "mover_dx", 0.0),
                    st.session_state.get(p + "mover_dy", 0.0),
                ),
            )


# ----------------------------------------------------------------------
# Editor
# ----------------------------------------------------------------------
def _seed_editor_state(id_: str, definicion: TemplateDefinition, *, reset_historial: bool = True):
    """Precarga en `session_state` un valor por cada widget del editor,
    ANTES de que esos widgets se rendericen (esta función solo se llama
    desde `on_click=`) — mutar las claves de widgets ya renderizados en el
    mismo paso de script lanzaría `StreamlitAPIException`.

    `reset_historial`: `True` (el default, al ABRIR el editor por primera
    vez desde la biblioteca) vacía las pilas de deshacer/rehacer — un
    historial de una sesión de edición anterior no debe reaparecer.
    `_deshacer`/`_rehacer` pasan `False`: ellos mismos gestionan esas
    pilas, y esta función solo debe repoblar los widgets, no borrarlas."""
    st.session_state["plantillas_editando_id"] = id_
    p = f"pe_{id_}_"
    if reset_historial:
        st.session_state[p + "undo"] = []
        st.session_state[p + "redo"] = []
    # Definición completa tal como se abrió: el editor no tiene controles
    # para todo (estilo "membrete", color de la razón social, tamaños por
    # sección, opciones como la ficha del hotel o la fecha con ciudad...) y
    # `_construir_definicion_desde_widgets` lo conserva desde aquí en vez
    # de perderlo al guardar (una copia de Clásica salía con otro diseño).
    st.session_state[p + "def_base"] = definicion.to_json()
    st.session_state[p + "nombre"] = definicion.nombre
    st.session_state[p + "cp_heredar"] = definicion.tema.color_primario is None
    st.session_state[p + "cp"] = definicion.tema.color_primario or "#2563EB"
    st.session_state[p + "cs_heredar"] = definicion.tema.color_secundario is None
    st.session_state[p + "cs"] = definicion.tema.color_secundario or "#1E3A8A"
    st.session_state[p + "fuente"] = definicion.tema.fuente_id
    st.session_state[p + "tam_base"] = float(definicion.tema.tamano_base_pt)
    st.session_state[p + "alin_titulos"] = definicion.tema.alineacion_titulos
    st.session_state[p + "pag_tam"] = definicion.pagina.tamano
    st.session_state[p + "pag_orient"] = definicion.pagina.orientacion
    st.session_state[p + "mS"] = float(definicion.pagina.margen_sup_cm)
    st.session_state[p + "mI"] = float(definicion.pagina.margen_inf_cm)
    st.session_state[p + "mIz"] = float(definicion.pagina.margen_izq_cm)
    st.session_state[p + "mD"] = float(definicion.pagina.margen_der_cm)
    st.session_state[p + "logo_mostrar"] = definicion.encabezado.mostrar_logo
    st.session_state[p + "logo_alto"] = float(definicion.encabezado.logo_alto_cm)
    st.session_state[p + "logo_pos"] = definicion.encabezado.logo_posicion
    st.session_state[p + "enc_linea"] = definicion.encabezado.mostrar_linea_separadora
    st.session_state[p + "pie_linea"] = definicion.pie.mostrar_linea_separadora
    st.session_state[p + "orden"] = [s.tipo for s in definicion.secciones]
    for s in definicion.secciones:
        st.session_state[p + f"vis_{s.tipo}"] = s.visible
    layout_servicios = next(
        (s.opciones.get("layout", "text") for s in definicion.secciones if s.tipo == "servicios"),
        "text",
    )
    st.session_state[p + "serv_layout"] = layout_servicios

    # El panel "Capas" usa el propio orden de la lista como orden de dibujo
    # (índice 0 = más atrás, último = más adelante) — al abrir el editor la
    # sembramos ordenada por el `z_index` ya guardado, para que el panel
    # refleje el apilado real de la plantilla tal como está hoy.
    elementos_por_capa = sorted(definicion.elementos, key=lambda e: e.z_index)
    st.session_state[p + "elementos_orden"] = [e.id for e in elementos_por_capa]
    for e in definicion.elementos:
        _seed_elemento(p, e.id, e.tipo, e)
    # Elemento mostrado en el panel "Propiedades" — el último (más
    # adelante) al abrir, o ninguno si la plantilla no tiene elementos.
    st.session_state[p + "elemento_activo"] = (
        elementos_por_capa[-1].id if elementos_por_capa else None
    )


def _seed_elemento(p: str, elemento_id: str, tipo: str, e: ElementoLibre | None = None):
    """Precarga las claves de un elemento libre (nuevo si `e` es `None`,
    o desde una `ElementoLibre` existente al abrir el editor)."""
    ep = p + f"el_{elemento_id}_"
    op = (e.opciones if e else None) or {}
    st.session_state[ep + "tipo"] = tipo
    st.session_state[ep + "x"] = float(e.x_cm) if e else 2.0
    st.session_state[ep + "y"] = float(e.y_cm) if e else 2.0
    st.session_state[ep + "ancho"] = float(e.ancho_cm) if e else 5.0
    st.session_state[ep + "alto"] = float(e.alto_cm) if e else 2.0
    st.session_state[ep + "rot"] = float(e.rotacion_grados) if e else 0.0
    st.session_state[ep + "vis"] = bool(e.visible) if e else True
    st.session_state[ep + "bloqueado"] = bool(e.bloqueado) if e else False
    # "sel" (marcado para alinear/distribuir) es puramente del editor — nunca
    # se guarda en el modelo, siempre arranca sin marcar al (re)abrir.
    st.session_state[ep + "sel"] = False
    st.session_state[ep + "grupo"] = e.grupo_id if e else None
    st.session_state[ep + "aplicar_en"] = e.aplicar_en if e else "todas"
    st.session_state[ep + "opacidad"] = float(e.opacidad) if e else 1.0
    if tipo == "texto":
        st.session_state[ep + "texto"] = op.get("texto", "Texto")
        st.session_state[ep + "binding"] = op.get("binding")
        st.session_state[ep + "modo_contenido"] = "dinamico" if op.get("binding") else "libre"
        st.session_state[ep + "fuente"] = op.get("fuente_id", FUENTE_POR_DEFECTO)
        st.session_state[ep + "tam"] = float(op.get("tamano_pt", 10.5))
        st.session_state[ep + "peso"] = op.get("peso", "normal")
        st.session_state[ep + "color"] = op.get("color") or "#000000"
        st.session_state[ep + "alin"] = op.get("alineacion", "izquierda")
        st.session_state[ep + "interlineado"] = float(op.get("interlineado", 1.15))
    elif tipo == "forma":
        st.session_state[ep + "forma"] = op.get("forma", "rectangulo")
        st.session_state[ep + "rel_on"] = op.get("color_relleno") is not None
        st.session_state[ep + "rel"] = op.get("color_relleno") or "#2563EB"
        st.session_state[ep + "bor_on"] = op.get("color_borde") is not None
        st.session_state[ep + "bor"] = op.get("color_borde") or "#1E3A8A"
        st.session_state[ep + "grosor"] = float(op.get("grosor_borde_pt", 1.0))
        st.session_state[ep + "radio"] = float(op.get("radio_cm", 0.3))
    elif tipo == "imagen":
        st.session_state[ep + "imagen_b64"] = op.get("imagen_b64")
        st.session_state[ep + "ajuste"] = op.get("ajuste", "contain")


def _agregar_elemento(id_: str, tipo: str):
    _push_undo(id_)
    p = f"pe_{id_}_"
    nuevo_id = uuid.uuid4().hex
    orden = st.session_state.get(p + "elementos_orden", [])
    orden.append(nuevo_id)
    st.session_state[p + "elementos_orden"] = orden
    _seed_elemento(p, nuevo_id, tipo)
    # Salta directo a editarlo en el panel "Propiedades" — igual que
    # insertar una forma nueva en Canva la deja seleccionada al momento.
    st.session_state[p + "elemento_activo"] = nuevo_id


def _eliminar_elemento(id_: str, elemento_id: str):
    _push_undo(id_)
    p = f"pe_{id_}_"
    orden = st.session_state.get(p + "elementos_orden", [])
    if elemento_id in orden:
        orden.remove(elemento_id)
    st.session_state[p + "elementos_orden"] = orden
    ep = p + f"el_{elemento_id}_"
    for clave in [k for k in st.session_state if k.startswith(ep)]:
        del st.session_state[clave]


def _construir_definicion_desde_widgets(id_: str, base_id: str | None) -> TemplateDefinition:
    """Lee los valores actuales de los widgets del editor (ya en
    `session_state` por su propio `key=`) y arma una `TemplateDefinition`
    — usada tanto para la vista previa en vivo (en cada rerun) como al
    guardar."""
    p = f"pe_{id_}_"
    ss = st.session_state
    base = (
        TemplateDefinition.from_json(ss[p + "def_base"]) if ss.get(p + "def_base") else None
    )
    base_secciones = {s.tipo: s for s in base.secciones} if base else {}
    orden = ss.get(p + "orden", [])
    secciones = []
    for tipo in orden:
        previa = base_secciones.get(tipo)
        opciones = dict(previa.opciones) if previa else {}
        if tipo == "servicios":
            opciones["layout"] = ss.get(p + "serv_layout", "text")
        secciones.append(
            SeccionConfig(
                tipo=tipo,
                visible=bool(ss.get(p + f"vis_{tipo}", True)),
                estilo=copy.deepcopy(previa.estilo) if previa else EstiloSeccion(),
                opciones=opciones,
            )
        )
    enc_base = base.encabezado if base else EncabezadoConfig()
    pie_base = base.pie if base else PieConfig()
    return TemplateDefinition(
        id=id_,
        nombre=(ss.get(p + "nombre") or "Sin nombre").strip() or "Sin nombre",
        tipo="custom",
        base_id=base_id,
        pagina=PaginaConfig(
            tamano=ss.get(p + "pag_tam", "A4"),
            orientacion=ss.get(p + "pag_orient", "vertical"),
            margen_sup_cm=ss.get(p + "mS", 3.1),
            margen_inf_cm=ss.get(p + "mI", 2.9),
            margen_izq_cm=ss.get(p + "mIz", 2.2),
            margen_der_cm=ss.get(p + "mD", 2.2),
        ),
        tema=TemaConfig(
            color_primario=None if ss.get(p + "cp_heredar", True) else ss.get(p + "cp"),
            color_secundario=None if ss.get(p + "cs_heredar", True) else ss.get(p + "cs"),
            fuente_id=ss.get(p + "fuente", "helvetica"),
            tamano_base_pt=ss.get(p + "tam_base", 10.5),
            peso_titulos="bold",
            alineacion_titulos=ss.get(p + "alin_titulos", "centro"),
        ),
        encabezado=EncabezadoConfig(
            mostrar_logo=ss.get(p + "logo_mostrar", True),
            logo_alto_cm=ss.get(p + "logo_alto", 2.0),
            logo_posicion=ss.get(p + "logo_pos", "izquierda"),
            mostrar_linea_separadora=ss.get(p + "enc_linea", True),
            lineas_derecha=list(enc_base.lineas_derecha),
            color_razon_social=enc_base.color_razon_social,
            estilo=enc_base.estilo,
        ),
        pie=PieConfig(
            lineas=list(pie_base.lineas),
            mostrar_linea_separadora=ss.get(p + "pie_linea", True),
            estilo=pie_base.estilo,
        ),
        secciones=secciones,
        elementos=_elementos_desde_widgets(p),
    )


def _elemento_desde_widgets(p: str, eid: str) -> ElementoLibre | None:
    """Extrae el `ElementoLibre` de un elemento concreto desde sus claves
    de `session_state` (`None` si ya no existe — se eliminó en este mismo
    paso de edición). Comparte esta lógica `_elementos_desde_widgets`
    (construir la lista completa para guardar/previsualizar) y
    `_duplicar_elemento` (clonar uno solo): un elemento suelto y uno
    duplicado se leen exactamente igual. `z_index` sale en 0 — quien
    arma la lista completa lo recalcula según la posición en
    `elementos_orden` (ver esa función); a un duplicado no le hace falta,
    `_duplicar_elemento` solo usa la posición/estilo, no ese campo."""
    ss = st.session_state
    ep = p + f"el_{eid}_"
    if ep + "tipo" not in ss:
        return None
    tipo = ss.get(ep + "tipo", "texto")
    if tipo == "texto":
        # binding y texto libre son mutuamente excluyentes: solo se guarda
        # el binding cuando el modo activo es "dinámico" (ver el
        # selectbox "Contenido" en _render_elemento) — así un texto que
        # antes tuvo un dato dinámico pero se pasó a "libre" no arrastra
        # un binding fantasma.
        opciones = {
            "texto": ss.get(ep + "texto", ""),
            "binding": ss.get(ep + "binding")
            if ss.get(ep + "modo_contenido") == "dinamico"
            else None,
            "fuente_id": ss.get(ep + "fuente", FUENTE_POR_DEFECTO),
            "tamano_pt": ss.get(ep + "tam", 10.5),
            "peso": ss.get(ep + "peso", "normal"),
            "color": ss.get(ep + "color") or "#000000",
            "alineacion": ss.get(ep + "alin", "izquierda"),
            "interlineado": ss.get(ep + "interlineado", 1.15),
        }
    elif tipo == "forma":
        opciones = {
            "forma": ss.get(ep + "forma", "rectangulo"),
            "color_relleno": ss.get(ep + "rel") if ss.get(ep + "rel_on") else None,
            "color_borde": ss.get(ep + "bor") if ss.get(ep + "bor_on") else None,
            "grosor_borde_pt": ss.get(ep + "grosor", 1.0),
            "radio_cm": ss.get(ep + "radio", 0.3),
        }
    else:  # "imagen"
        opciones = {
            "imagen_b64": ss.get(ep + "imagen_b64"),
            "ajuste": ss.get(ep + "ajuste", "contain"),
        }
    return ElementoLibre(
        id=eid,
        tipo=tipo,
        x_cm=ss.get(ep + "x", 1.0),
        y_cm=ss.get(ep + "y", 1.0),
        ancho_cm=ss.get(ep + "ancho", 5.0),
        alto_cm=ss.get(ep + "alto", 2.0),
        rotacion_grados=ss.get(ep + "rot", 0.0),
        z_index=0,
        visible=bool(ss.get(ep + "vis", True)),
        bloqueado=bool(ss.get(ep + "bloqueado", False)),
        opacidad=ss.get(ep + "opacidad", 1.0),
        grupo_id=ss.get(ep + "grupo"),
        aplicar_en=ss.get(ep + "aplicar_en", "todas"),
        opciones=opciones,
    )


def _elementos_desde_widgets(p: str) -> list[ElementoLibre]:
    ss = st.session_state
    elementos = []
    for i, eid in enumerate(ss.get(p + "elementos_orden", [])):
        el = _elemento_desde_widgets(p, eid)
        if el is None:
            continue  # se eliminó en este mismo paso de edición
        # z_index ya no es un campo que el usuario edite a mano: es la
        # posición del elemento en `elementos_orden`, que el panel
        # "Capas" reordena (0 = más atrás, ver _mover_capa).
        el.z_index = i
        elementos.append(el)
    return elementos


def _duplicar_elemento(id_: str, eid: str, *, nuevo_grupo_id=Ellipsis) -> str:
    """Duplica el elemento `eid` (nuevo id, mismo contenido/posición/
    estilo) insertándolo al frente del panel de capas (mismo criterio que
    un elemento recién añadido). Devuelve el id del duplicado, o "" si
    `eid` ya no existe.

    `nuevo_grupo_id`: por defecto (`Ellipsis`, no confundir con `None`)
    conserva el grupo del original tal cual; pasar `None` explícito deja
    el duplicado suelto; pasar un id concreto se lo asigna — lo usa
    `_duplicar_seleccionados` para que la copia de un grupo completo
    quede agrupada entre sí, no mezclada con el original."""
    p = f"pe_{id_}_"
    original = _elemento_desde_widgets(p, eid)
    if original is None:
        return ""
    nuevo_id = uuid.uuid4().hex
    grupo = original.grupo_id if nuevo_grupo_id is Ellipsis else nuevo_grupo_id
    duplicado = dataclasses.replace(original, id=nuevo_id, grupo_id=grupo)
    orden = st.session_state.get(p + "elementos_orden", [])
    orden.append(nuevo_id)
    st.session_state[p + "elementos_orden"] = orden
    _seed_elemento(p, nuevo_id, duplicado.tipo, duplicado)
    st.session_state[p + "elemento_activo"] = nuevo_id
    return nuevo_id


def _duplicar_elemento_simple(id_: str, eid: str):
    """Callback del botón "Duplicar" de un elemento suelto en su
    formulario de detalle — conserva su grupo tal cual si lo tenía."""
    _push_undo(id_)
    _duplicar_elemento(id_, eid)


def _etiqueta_capa(ep: str, tipo: str) -> str:
    """Descripción corta de un elemento para el panel "Capas" — el icono
    de su tipo más un fragmento de su contenido, para poder distinguir
    varios elementos del mismo tipo sin abrir cada uno."""
    ss = st.session_state
    icono = _ETIQUETAS_TIPO_ELEMENTO.get(tipo, tipo)
    if tipo == "texto":
        if ss.get(ep + "modo_contenido") == "dinamico" and ss.get(ep + "binding"):
            detalle = f"🔗 {{{{{etiqueta_campo(ss[ep + 'binding'])}}}}}"
        else:
            texto = (ss.get(ep + "texto") or "").strip().replace("\n", " ")
            detalle = (
                f"«{texto[:28]}…»" if len(texto) > 28 else (f"«{texto}»" if texto else "(vacío)")
            )
    elif tipo == "imagen":
        detalle = "con imagen" if ss.get(ep + "imagen_b64") else "sin imagen todavía"
    else:  # "forma"
        forma = ss.get(ep + "forma", "rectangulo")
        detalle = _ETIQUETAS_FORMA.get(forma, forma)
    grupo = ss.get(ep + "grupo")
    prefijo = f"🗂️{grupo[:4]} · " if grupo else ""
    aplicar_en = ss.get(ep + "aplicar_en", "todas")
    sufijo = {"primera": " · ①", "siguientes": " · ②+"}.get(aplicar_en, "")
    return f"{prefijo}{icono} — {detalle}{sufijo}"


def _render_panel_capas(id_: str):
    """Panel de gestión de capas: una fila por elemento libre, con la
    de más adelante (se dibuja encima) arriba del todo — al revés de
    `elementos_orden` (que guarda 0 = más atrás, ver `_mover_capa`).
    Visibilidad y bloqueo se controlan aquí; posición/tamaño/estilo se
    editan en "Elementos libres" más abajo. El checkbox "Sel" marca el
    elemento para las acciones de alinear/distribuir de
    `_render_barra_alinear`, justo debajo — un bloqueado no se puede
    marcar (protegido de moverse)."""
    p = f"pe_{id_}_"
    orden = st.session_state.get(p + "elementos_orden", [])
    if not orden:
        st.caption("Todavía no hay elementos libres — añade uno en «Elementos libres», abajo.")
        return

    total = len(orden)
    for pos in range(total):
        i = total - 1 - pos  # índice real en `orden`; pos=0 es la capa más adelante
        eid = orden[i]
        ep = p + f"el_{eid}_"
        if ep + "tipo" not in st.session_state:
            continue
        tipo = st.session_state.get(ep + "tipo", "texto")
        bloqueado = st.session_state.get(ep + "bloqueado", False)
        if bloqueado:
            st.session_state[ep + "sel"] = False
        c_sel, c_nombre, c_vis, c_lock, c_frente, c_sube, c_baja, c_fondo = st.columns(
            [1, 4, 1, 1, 1, 1, 1, 1]
        )
        with c_sel:
            st.checkbox(
                "Sel",
                key=ep + "sel",
                disabled=bloqueado,
                help="Marcar para alinear/distribuir",
                label_visibility="collapsed",
            )
        with c_nombre:
            st.caption(_etiqueta_capa(ep, tipo))
        with c_vis:
            st.checkbox("👁", key=ep + "vis", help="Visible")
        with c_lock:
            st.checkbox(
                "🔒",
                key=ep + "bloqueado",
                help="Bloquear (protege de mover/redimensionar/eliminar)",
            )
        with c_frente:
            st.button(
                "⤒",
                key=p + f"capa_frente_{eid}",
                disabled=(i == total - 1),
                help="Traer al frente",
                use_container_width=True,
                on_click=_mover_capa,
                args=(id_, eid, "frente"),
            )
        with c_sube:
            st.button(
                "▲",
                key=p + f"capa_sube_{eid}",
                disabled=(i == total - 1),
                help="Subir un nivel",
                use_container_width=True,
                on_click=_mover_capa,
                args=(id_, eid, "subir"),
            )
        with c_baja:
            st.button(
                "▼",
                key=p + f"capa_baja_{eid}",
                disabled=(i == 0),
                help="Bajar un nivel",
                use_container_width=True,
                on_click=_mover_capa,
                args=(id_, eid, "bajar"),
            )
        with c_fondo:
            st.button(
                "⤓",
                key=p + f"capa_fondo_{eid}",
                disabled=(i == 0),
                help="Enviar al fondo",
                use_container_width=True,
                on_click=_mover_capa,
                args=(id_, eid, "fondo"),
            )


def _render_elemento(id_: str, eid: str, indice: int):
    p = f"pe_{id_}_"
    ep = p + f"el_{eid}_"
    tipo = st.session_state.get(ep + "tipo", "texto")
    etiqueta = _ETIQUETAS_TIPO_ELEMENTO.get(tipo, tipo)
    bloqueado = st.session_state.get(ep + "bloqueado", False)
    with st.container(border=True):
        st.markdown(f"**{etiqueta} #{indice + 1}**")
        if bloqueado:
            st.caption(
                "🔒 Bloqueado — posición y tamaño protegidos. Desbloquéalo en "
                "el panel **Capas** para moverlo, redimensionarlo o eliminarlo."
            )

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.number_input(
                "X (cm, desde la izquierda)",
                0.0,
                60.0,
                key=ep + "x",
                step=0.1,
                disabled=bloqueado,
            )
        with c2:
            st.number_input(
                "Y (cm, desde arriba)",
                0.0,
                60.0,
                key=ep + "y",
                step=0.1,
                disabled=bloqueado,
            )
        with c3:
            st.number_input(
                "Ancho (cm)",
                ELEMENTO_TAMANO_MIN_CM,
                ELEMENTO_TAMANO_MAX_CM,
                key=ep + "ancho",
                step=0.1,
                disabled=bloqueado,
            )
        with c4:
            st.number_input(
                "Alto (cm)",
                ELEMENTO_TAMANO_MIN_CM,
                ELEMENTO_TAMANO_MAX_CM,
                key=ep + "alto",
                step=0.1,
                disabled=bloqueado,
            )

        c5, c6 = st.columns(2)
        with c5:
            st.number_input(
                "Rotación (°)",
                ROTACION_MIN_GRADOS,
                ROTACION_MAX_GRADOS,
                key=ep + "rot",
                step=1.0,
                disabled=bloqueado,
            )
        with c6:
            st.slider("Opacidad", 0.0, 1.0, key=ep + "opacidad", step=0.05)

        st.selectbox(
            "Aplicar en",
            options=list(APLICAR_EN_CATALOGO),
            format_func=lambda a: _ETIQUETAS_APLICAR_EN.get(a, a),
            key=ep + "aplicar_en",
            help="Útil para una foto de portada grande, o una marca de agua "
            "que solo debe verse a partir de la segunda página.",
        )

        if tipo == "texto":
            st.selectbox(
                "Contenido",
                options=["libre", "dinamico"],
                format_func=lambda m: "Texto libre" if m == "libre" else "Dato de la cotización",
                key=ep + "modo_contenido",
                help="Un dato de la cotización se actualiza solo en cada nueva "
                "cotización — nunca hay que editar la plantilla para cambiarlo.",
            )
            if st.session_state[ep + "modo_contenido"] == "dinamico":
                if not st.session_state.get(ep + "binding"):
                    st.session_state[ep + "binding"] = next(iter(CAMPOS_DINAMICOS))
                st.selectbox(
                    "Dato a insertar",
                    options=list(CAMPOS_DINAMICOS.keys()),
                    format_func=etiqueta_campo,
                    key=ep + "binding",
                )
                st.caption(
                    "La vista previa de la derecha ya muestra el dato real de "
                    "una cotización de ejemplo."
                )
            else:
                st.text_area("Texto", key=ep + "texto", height=80)
            t1, t2, t3 = st.columns(3)
            with t1:
                st.selectbox(
                    "Fuente",
                    options=list(FUENTES_CATALOGO.keys()),
                    format_func=lambda k: FUENTES_CATALOGO[k]["etiqueta"],
                    key=ep + "fuente",
                )
                st.selectbox(
                    "Peso",
                    options=["normal", "bold"],
                    format_func=lambda w: "Negrita" if w == "bold" else "Normal",
                    key=ep + "peso",
                )
            with t2:
                st.number_input("Tamaño (pt)", 6.0, 72.0, key=ep + "tam", step=0.5)
                st.number_input("Interlineado", 0.8, 3.0, key=ep + "interlineado", step=0.05)
            with t3:
                st.color_picker("Color", key=ep + "color")
                st.selectbox(
                    "Alineación",
                    options=list(ALINEACIONES),
                    format_func=lambda a: _ETIQUETAS_ALINEACION.get(a, a),
                    key=ep + "alin",
                )
        elif tipo == "forma":
            st.selectbox(
                "Forma",
                options=list(FORMAS_CATALOGO),
                format_func=lambda f: _ETIQUETAS_FORMA.get(f, f),
                key=ep + "forma",
            )
            f1, f2, f3 = st.columns(3)
            with f1:
                st.checkbox("Con relleno", key=ep + "rel_on")
                if st.session_state[ep + "rel_on"]:
                    st.color_picker("Color de relleno", key=ep + "rel")
            with f2:
                st.checkbox("Con borde", key=ep + "bor_on")
                if st.session_state[ep + "bor_on"]:
                    st.color_picker("Color de borde", key=ep + "bor")
                    st.number_input(
                        "Grosor del borde (pt)", 0.25, 10.0, key=ep + "grosor", step=0.25
                    )
            with f3:
                if st.session_state.get(ep + "forma") == "rectangulo_redondeado":
                    st.number_input("Radio de esquina (cm)", 0.0, 5.0, key=ep + "radio", step=0.1)
        else:  # "imagen"
            archivo = st.file_uploader("Imagen", type=["png", "jpg", "jpeg"], key=ep + "upload")
            if archivo is not None:
                st.session_state[ep + "imagen_b64"] = base64.b64encode(archivo.read()).decode(
                    "ascii"
                )
            if st.session_state.get(ep + "imagen_b64"):
                st.image(
                    base64.b64decode(st.session_state[ep + "imagen_b64"]),
                    caption="Imagen actual",
                    width=150,
                )
            else:
                st.caption("Sin imagen todavía — no se dibujará hasta que subas una.")
            st.selectbox(
                "Ajuste dentro de la caja",
                options=list(AJUSTES_IMAGEN),
                format_func=lambda a: _ETIQUETAS_AJUSTE_IMAGEN.get(a, a),
                key=ep + "ajuste",
            )

        c_dup, c_del = st.columns(2)
        with c_dup:
            st.button(
                "⧉ Duplicar",
                key=p + f"dup_el_{eid}",
                use_container_width=True,
                on_click=_duplicar_elemento_simple,
                args=(id_, eid),
            )
        with c_del:
            st.button(
                "🗑️ Eliminar elemento",
                key=p + f"del_el_{eid}",
                disabled=bloqueado,
                help="Desbloquéalo en el panel «Capas» para poder eliminarlo."
                if bloqueado
                else None,
                use_container_width=True,
                on_click=_eliminar_elemento,
                args=(id_, eid),
            )


def _render_barra_herramientas(id_: str, base_id: str | None):
    """Fila superior del editor — Canva-style: volver, título editable
    en línea, deshacer/rehacer y guardar, todo siempre a la vista (nada
    de esto vivía antes en un lugar fijo)."""
    p = f"pe_{id_}_"
    c_volver, c_nombre, c_deshacer, c_rehacer, c_guardar = st.columns([1.1, 3, 0.7, 0.7, 1.1])
    with c_volver:
        st.button("← Volver", key=p + "volver", use_container_width=True, on_click=_cerrar_editor)
    with c_nombre:
        st.text_input(
            "Nombre de la plantilla",
            key=p + "nombre",
            label_visibility="collapsed",
            placeholder="Nombre de la plantilla",
        )
    with c_deshacer:
        st.button(
            "↶",
            key=p + "deshacer",
            help="Deshacer",
            disabled=not st.session_state.get(p + "undo"),
            use_container_width=True,
            on_click=_deshacer,
            args=(id_,),
        )
    with c_rehacer:
        st.button(
            "↷",
            key=p + "rehacer",
            help="Rehacer",
            disabled=not st.session_state.get(p + "redo"),
            use_container_width=True,
            on_click=_rehacer,
            args=(id_,),
        )
    with c_guardar:
        st.button(
            "💾 Guardar",
            key=p + "guardar",
            type="primary",
            use_container_width=True,
            on_click=_guardar_plantilla,
            args=(id_, base_id),
        )


def _render_panel_diseno(id_: str):
    """Pestaña "Diseño": tema, página, encabezado/pie y estructura de
    secciones — antes eran 4 expanders sueltos en la columna izquierda,
    ahora conviven en su propia pestaña del panel de herramientas."""
    p = f"pe_{id_}_"
    with st.expander("Tema", expanded=True):
        c1, c2 = st.columns(2)
        with c1:
            st.checkbox("Usar el color primario de la cuenta", key=p + "cp_heredar")
            if not st.session_state[p + "cp_heredar"]:
                st.color_picker("Color primario", key=p + "cp")
        with c2:
            st.checkbox("Usar el color secundario de la cuenta", key=p + "cs_heredar")
            if not st.session_state[p + "cs_heredar"]:
                st.color_picker("Color secundario", key=p + "cs")
        st.selectbox(
            "Tipografía",
            options=list(FUENTES_CATALOGO.keys()),
            format_func=lambda k: FUENTES_CATALOGO[k]["etiqueta"],
            key=p + "fuente",
        )
        st.slider(
            "Tamaño de letra base (pt)",
            TAMANO_FUENTE_MIN_PT,
            TAMANO_FUENTE_MAX_PT,
            key=p + "tam_base",
            step=0.5,
        )
        st.selectbox(
            "Alineación de títulos",
            options=list(ALINEACIONES),
            format_func=lambda a: _ETIQUETAS_ALINEACION.get(a, a),
            key=p + "alin_titulos",
        )

    with st.expander("Página"):
        c1, c2 = st.columns(2)
        with c1:
            st.selectbox("Tamaño", options=list(TAMANOS_PAGINA), key=p + "pag_tam")
        with c2:
            st.selectbox(
                "Orientación",
                options=list(ORIENTACIONES),
                format_func=lambda o: _ETIQUETAS_ORIENTACION.get(o, o),
                key=p + "pag_orient",
            )
        c3, c4 = st.columns(2)
        with c3:
            st.number_input(
                "Margen superior (cm)", MARGEN_MIN_CM, MARGEN_MAX_CM, key=p + "mS", step=0.1
            )
            st.number_input(
                "Margen izquierdo (cm)", MARGEN_MIN_CM, MARGEN_MAX_CM, key=p + "mIz", step=0.1
            )
        with c4:
            st.number_input(
                "Margen inferior (cm)", MARGEN_MIN_CM, MARGEN_MAX_CM, key=p + "mI", step=0.1
            )
            st.number_input(
                "Margen derecho (cm)", MARGEN_MIN_CM, MARGEN_MAX_CM, key=p + "mD", step=0.1
            )

    with st.expander("Encabezado y pie"):
        st.checkbox("Mostrar logo", key=p + "logo_mostrar")
        if st.session_state[p + "logo_mostrar"]:
            st.slider(
                "Tamaño del logo (cm)",
                LOGO_ALTO_MIN_CM,
                LOGO_ALTO_MAX_CM,
                key=p + "logo_alto",
                step=0.1,
            )
            st.selectbox(
                "Posición del logo",
                options=list(POSICIONES_LOGO),
                format_func=lambda pos: _ETIQUETAS_POSICION_LOGO.get(pos, pos),
                key=p + "logo_pos",
            )
        st.checkbox("Línea separadora bajo el encabezado", key=p + "enc_linea")
        st.checkbox("Línea separadora sobre el pie de página", key=p + "pie_linea")

    with st.expander("Estructura (orden y secciones)", expanded=True):
        st.caption(
            "Activa o desactiva secciones y cambia su orden con las flechas. "
            "Las marcadas como obligatorias no se pueden ocultar."
        )
        orden = st.session_state[p + "orden"]
        for i, tipo in enumerate(orden):
            bloqueada = tipo in SECCIONES_BLOQUEADAS
            c_check, c_up, c_down = st.columns([5, 1, 1])
            with c_check:
                if bloqueada:
                    st.checkbox(
                        f"{ETIQUETAS_SECCION.get(tipo, tipo)} (obligatoria)",
                        value=True,
                        disabled=True,
                        key=p + f"vis_disp_{tipo}",
                    )
                    st.session_state[p + f"vis_{tipo}"] = True
                else:
                    st.checkbox(ETIQUETAS_SECCION.get(tipo, tipo), key=p + f"vis_{tipo}")
            with c_up:
                st.button(
                    "▲",
                    key=p + f"up_{tipo}",
                    disabled=(i == 0),
                    on_click=_mover_seccion,
                    args=(id_, tipo, -1),
                    use_container_width=True,
                )
            with c_down:
                st.button(
                    "▼",
                    key=p + f"down_{tipo}",
                    disabled=(i == len(orden) - 1),
                    on_click=_mover_seccion,
                    args=(id_, tipo, 1),
                    use_container_width=True,
                )
            if tipo == "servicios":
                st.selectbox(
                    "Cómo mostrar los servicios incluidos",
                    options=list(LAYOUTS_SERVICIOS),
                    format_func=lambda layout: _ETIQUETAS_LAYOUT_SERVICIOS.get(layout, layout),
                    key=p + "serv_layout",
                )


def _render_panel_capas_tab(id_: str):
    """Pestaña "Capas": el panel de capas + alinear/distribuir + grupo,
    tal cual (Fases 1-3), solo reubicados fuera del expander que tenían
    antes — el contenido y la lógica no cambian."""
    st.caption(
        "Orden de apilado de los elementos libres (arriba = más adelante). "
        "Muestra/oculta, bloquea, reordena, y marca varios (checkbox "
        "«Sel») para alinearlos, agruparlos o moverlos juntos."
    )
    _render_panel_capas(id_)
    st.divider()
    _render_barra_alinear(id_)
    st.divider()
    _render_barra_grupo(id_)


def _render_panel_insertar(id_: str):
    """Pestaña "Insertar": botones directos por tipo, en vez del
    selector + botón "Añadir" de antes — un click, como la galería de
    elementos de Canva (punto 50 del plan)."""
    st.caption(
        "Añade un elemento libre en cualquier posición de la página — "
        "queda siempre detrás del contenido de la cotización, para "
        "fondos, marcas de agua o decoración, no para taparla."
    )
    for tipo in TIPOS_ELEMENTO:
        st.button(
            _ETIQUETAS_TIPO_ELEMENTO.get(tipo, tipo),
            key=f"pe_{id_}_insertar_{tipo}",
            use_container_width=True,
            on_click=_agregar_elemento,
            args=(id_, tipo),
        )


def _render_panel_preview(id_: str, base_id: str | None, cuenta: dict):
    """Panel central: la vista previa, ahora la pieza dominante de la
    pantalla (antes era una imagen pequeña junto a un formulario largo).
    El zoom re-renderiza a más/menos DPI, no solo escala el PNG — sigue
    nítido al acercar (ver `_preview_cacheada`)."""
    p = f"pe_{id_}_"
    st.session_state.setdefault(p + "zoom", 100)
    c_zoom, _c_resto = st.columns([1, 3])
    with c_zoom:
        st.selectbox(
            "Zoom",
            options=[50, 75, 100, 125, 150, 200],
            format_func=lambda z: f"Zoom {z}%",
            key=p + "zoom",
            label_visibility="collapsed",
        )
    definicion_actual = _construir_definicion_desde_widgets(id_, base_id)
    avisos = validar_plantilla(definicion_actual)
    for aviso in avisos:
        st.warning(aviso)
    try:
        st.image(
            _preview_cacheada(definicion_actual, cuenta, st.session_state[p + "zoom"]),
            use_container_width=True,
        )
    except Exception as e:
        st.error(f"No se pudo generar la vista previa: {e}")


def _render_panel_propiedades(id_: str):
    """Panel derecho: propiedades de UN elemento a la vez (el "activo"),
    en vez del listado completo de todos los elementos apilados uno tras
    otro que había antes en "Elementos libres" — se elige con un
    selectbox, y saltar aquí al añadir/duplicar uno (ver
    `_agregar_elemento`/`_duplicar_elemento`) es lo que lo hace sentir
    "seleccionado" como en Canva."""
    p = f"pe_{id_}_"
    st.markdown("#### Propiedades")
    orden = st.session_state.get(p + "elementos_orden", [])
    if not orden:
        st.caption(
            "Todavía no hay elementos libres — añade uno desde la pestaña "
            "«Insertar», a la izquierda."
        )
        return

    activo = st.session_state.get(p + "elemento_activo")
    if activo not in orden:
        activo = orden[-1]
        st.session_state[p + "elemento_activo"] = activo

    opciones = list(reversed(orden))  # más adelante primero, igual que en Capas
    # Etiquetas precalculadas en un dict plano — nunca un `format_func` que
    # lea `st.session_state` en vivo dentro del propio lambda: Streamlit (y
    # su arnés de tests, AppTest) puede volver a invocar `format_func` fuera
    # del script en ejecución al reconciliar el estado de los widgets, donde
    # `st.session_state` ya no es la sesión real — un lambda que dependa de
    # ella ahí produce una etiqueta distinta a la que se mostró al
    # renderizar y revienta con "value is not in options".
    etiquetas = {
        eid: _etiqueta_capa(p + f"el_{eid}_", st.session_state.get(p + f"el_{eid}_tipo", "texto"))
        for eid in opciones
    }
    st.selectbox(
        "Elemento",
        options=opciones,
        format_func=lambda eid: etiquetas.get(eid, eid),
        key=p + "elemento_activo",
    )
    eid_activo = st.session_state[p + "elemento_activo"]
    _render_elemento(id_, eid_activo, orden.index(eid_activo))


def _render_editor(cuenta: dict):
    id_ = st.session_state["plantillas_editando_id"]
    fila = obtener_plantilla(id_)
    if not fila:
        st.markdown("## ✏️ Editor de plantilla")
        st.warning("Esta plantilla ya no existe (puede que se haya eliminado en otra pestaña).")
        st.button("← Volver a Plantillas", on_click=_cerrar_editor)
        return
    base_id = fila["base_id"]

    _render_barra_herramientas(id_, base_id)

    col_izq, col_centro, col_der = st.columns([2, 5, 3])

    with col_izq:
        tab_diseno, tab_capas, tab_insertar = st.tabs(["🎨 Diseño", "🗂️ Capas", "➕ Insertar"])
        with tab_diseno:
            _render_panel_diseno(id_)
        with tab_capas:
            _render_panel_capas_tab(id_)
        with tab_insertar:
            _render_panel_insertar(id_)

    with col_centro:
        _render_panel_preview(id_, base_id, cuenta)

    with col_der:
        _render_panel_propiedades(id_)

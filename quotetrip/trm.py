# -*- coding: utf-8 -*-
"""TRM (Tasa Representativa del Mercado, COP por USD) para la conversión de
moneda de las cotizaciones. Se consulta el dataset oficial de la
Superfinanciera publicado en datos.gov.co (Socrata, id `32sa-8pi3`) y se
guarda en caché local (un archivo JSON en la carpeta de datos) para no
depender de internet en cada apertura de la app — igual de tolerante a
fallos que `config.buscar_actualizacion`: nunca lanza excepción."""

import json
import time
import urllib.request
from datetime import date

from .config import DATA_DIR, logger

TRM_CACHE_PATH = DATA_DIR / "trm_cache.json"
# La Superfinanciera publica por la tarde la TRM del día SIGUIENTE, así
# que "la última fila" puede ser la de mañana: se pide la vigente hoy (la
# más reciente con `vigenciadesde <= hoy`; los fines de semana/festivos una
# misma fila cubre varios días).
TRM_URL = (
    "https://www.datos.gov.co/resource/32sa-8pi3.json"
    "?$select=valor,vigenciadesde"
    "&$where=vigenciadesde%20%3C=%20%27{hoy}T00:00:00%27"
    "&$order=vigenciadesde%20DESC&$limit=1"
)


# Tras un fallo de red no se reintenta en cada rerun de Streamlit (cada clic
# esperaría el timeout): como mucho cada `_REINTENTO_SEG`. Al volver el
# internet, la TRM del día entra sola en el siguiente reintento.
_REINTENTO_SEG = 300
_ultimo_fallo = 0.0


def _leer_cache() -> dict | None:
    try:
        return json.loads(TRM_CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def _guardar_cache(valor: float, fecha: str, consultado: str) -> None:
    try:
        TRM_CACHE_PATH.write_text(
            json.dumps({"valor": valor, "fecha": fecha, "consultado": consultado}),
            encoding="utf-8",
        )
    except Exception:
        pass


def obtener_trm(forzar: bool = False, timeout: int = 6) -> dict | None:
    """Devuelve {"valor": float, "fecha": "YYYY-MM-DD", "de_cache": bool} o
    `None` si nunca se ha podido obtener (ni por API ni por caché) — en ese
    caso la UI debe pedir la TRM manualmente. `valor` son los COP que vale
    1 USD.

    Sin `forzar`, si la caché ya se consultó HOY no vuelve a llamar a la API
    (la TRM solo cambia una vez al día). Se compara con la fecha de
    consulta, no con la de vigencia: un sábado la TRM vigente es la del
    viernes/sábado y antes se volvía a pedir en cada apertura."""
    cache = _leer_cache()
    hoy = date.today().isoformat()
    if not forzar and cache and cache.get("consultado") == hoy:
        return {"valor": cache["valor"], "fecha": cache["fecha"], "de_cache": True}
    global _ultimo_fallo
    if not forzar and time.monotonic() - _ultimo_fallo < _REINTENTO_SEG:
        if cache:
            return {"valor": cache["valor"], "fecha": cache["fecha"], "de_cache": True}
        return None

    try:
        with urllib.request.urlopen(TRM_URL.format(hoy=hoy), timeout=timeout) as r:
            datos = json.loads(r.read().decode("utf-8"))
        if datos:
            valor = float(datos[0]["valor"])
            fecha = str(datos[0].get("vigenciadesde") or hoy)[:10]
            _guardar_cache(valor, fecha, hoy)
            return {"valor": valor, "fecha": fecha, "de_cache": False}
    except Exception as e:
        _ultimo_fallo = time.monotonic()
        logger.info("No se pudo obtener la TRM: %s", e)

    if cache:
        return {"valor": cache["valor"], "fecha": cache["fecha"], "de_cache": True}
    return None

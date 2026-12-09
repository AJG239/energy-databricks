import time
from datetime import UTC, datetime
from pathlib import Path

import requests

from energy_databricks.ingestion.config import WIDGETS
from energy_databricks.ingestion.landing import guardar_en_landing
from energy_databricks.ingestion.ree_client import pedir_widget, trocear_rango


def ingestar(nombre: str, inicio: datetime, fin: datetime, base: Path, momento: datetime | None = None) -> list[Path]:
    """
    Descarga un widget de REE por tramos y guarda cada tramo en landing.

    Args:
        nombre: clave del widget en WIDGETS (p. ej. "demanda").
        inicio: primer instante a descargar (hora local, sin zona).
        fin: último instante a descargar.
        base: carpeta raíz de landing.
        momento: instante de la ingesta; por defecto, ahora en UTC.

    Returns:
        Rutas de los ficheros guardados.

    Raises:
        ValueError: si el widget no existe.
        RuntimeError: si falló algún tramo (los demás se guardan igualmente).
    """

    if nombre not in WIDGETS:
        raise ValueError(f"Widget '{nombre}' no existe. Opciones: {list(WIDGETS)}")

    if momento is None:
        momento = datetime.now(UTC)

    cfg = WIDGETS[nombre]

    tramos = trocear_rango(inicio, fin, cfg["max_dias"])

    rutas, fallidos = [], []

    for ini, fi in tramos:
        try:
            datos = pedir_widget(cfg, ini, fi)

            ruta = guardar_en_landing(datos, base, nombre, ini, fi, momento)
            rutas.append(ruta)

            time.sleep(1)
        except requests.RequestException as e:
            fallidos.append((ini, fi, str(e)))
            continue

    if fallidos:
        raise RuntimeError(f"{len(fallidos)} tramos fallidos {fallidos}")

    return rutas

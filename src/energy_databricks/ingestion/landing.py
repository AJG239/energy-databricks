import json
from datetime import datetime
from pathlib import Path


def guardar_en_landing(
    datos: dict, base: Path, nombre: str, inicio: datetime, fin: datetime, momento: datetime
) -> Path:
    """
    Guarda una respuesta de la API, sin modificar, como JSON en landing.

    Ruta: `base/fuente=ree/widget={nombre}/ingesta={AAAA-MM-DD}/{nombre}_{inicio}_{fin}_T{HHMMSS}.json`.
    Nunca sobrescribe un fichero (landing inmutable, ver ADR 0002).

    Args:
        datos: JSON de REE tal cual.
        base: carpeta raíz de landing.
        nombre: nombre del widget.
        inicio: primer instante del tramo descargado.
        fin: último instante del tramo descargado.
        momento: instante de la ingesta; da la carpeta y la hora del nombre del fichero.

    Returns:
        Ruta del fichero creado.

    Raises:
        FileExistsError: si ya existe un fichero con ese nombre.
    """

    carpeta = base / "fuente=ree" / f"widget={nombre}" / f"ingesta={momento:%Y-%m-%d}"
    nombre_fichero = f"{nombre}_{inicio:%Y-%m-%d}_{fin:%Y-%m-%d}_T{momento:%H%M%S}.json"

    ruta = carpeta / nombre_fichero
    carpeta.mkdir(parents=True, exist_ok=True)

    with open(ruta, "x", encoding="utf-8") as f:
        f.write(json.dumps(datos, ensure_ascii=False))

    return ruta

import json
from datetime import datetime
from pathlib import Path


def guardar_en_landing(
    datos: dict, base: Path, nombre: str, inicio: datetime, fin: datetime, momento: datetime
) -> Path:
    """
    Guarda los ficheros en formato json en la ruta de carpetas que se le adjunta. Esta la utiliza como base y posteriormente
    genera la estructura correspondiente con respecto al widget y a la ingesta
    """

    carpeta = base / "fuente=ree" / f"widget={nombre}" / f"ingesta={momento:%Y-%m-%d}"
    nombre_fichero = f"{nombre}_{inicio:%Y-%m-%d}_{fin:%Y-%m-%d}_T{momento:%H%M%S}.json"

    ruta = carpeta / nombre_fichero
    carpeta.mkdir(parents=True, exist_ok=True)

    with open(ruta, "x", encoding="utf-8") as f:
        f.write(json.dumps(datos, ensure_ascii=False))

    return ruta

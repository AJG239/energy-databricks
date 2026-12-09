import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path

from energy_databricks.ingestion.ingestar import ingestar

DIAS_VENTANA = 7


def calcular_rango(inicio: str, fin: str, hoy: datetime) -> tuple[datetime, datetime]:
    """
    Calcula el rango de días a descargar a partir de los argumentos del job.

    Sin `fin`, se usa ayer. Sin `inicio`, los `DIAS_VENTANA` días que acaban en `fin`
    (así la ejecución diaria recoge las revisiones recientes de REE).

    Args:
        inicio: fecha inicial `AAAA-MM-DD`, o cadena vacía.
        fin: fecha final `AAAA-MM-DD`, o cadena vacía.
        hoy: fecha y hora actuales (se pasa como argumento para poder probarlo).

    Returns:
        Tupla (inicio a las 00:00, fin a las 23:59), sin zona horaria.

    Raises:
        ValueError: si una fecha no tiene el formato `AAAA-MM-DD`.
    """
    if fin:
        fin_dt = datetime.strptime(fin, "%Y-%m-%d")
    else:
        fin_dt = hoy.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None) - timedelta(days=1)

    if inicio:
        inicio_dt = datetime.strptime(inicio, "%Y-%m-%d")
    else:
        inicio_dt = fin_dt - timedelta(days=DIAS_VENTANA - 1)

    return inicio_dt, fin_dt + timedelta(hours=23, minutes=59)


def main():
    """
    Entry point `ingesta`: descarga los widgets pedidos y los guarda en landing.

    Si un widget falla, sigue con los demás y avisa al final.

    Raises:
        RuntimeError: si algún widget no se descargó completo.
    """
    parser = argparse.ArgumentParser(description="Ingesta de REE a landing")

    parser.add_argument("--widgets", default="precios,demanda,generacion")
    parser.add_argument("--inicio", default="")
    parser.add_argument("--fin", default="")
    parser.add_argument("--base", required=True)

    args = parser.parse_args()

    inicio, fin = calcular_rango(args.inicio, args.fin, datetime.now(UTC))
    print(f"Ingest de {args.widgets} del {inicio:%Y-%m-%d} al {fin:%Y-%m-%d}")

    errores = []

    for wid in args.widgets.split(","):
        try:
            ruta = ingestar(wid, inicio, fin, Path(args.base))
            print(f"{wid}: {len(ruta)} ficheros guardados")
        except RuntimeError as e:
            errores.append(f"{wid}: {e}")

    if errores:
        raise RuntimeError(f"Ingesta incompleta: {errores}")


if __name__ == "__main__":
    main()

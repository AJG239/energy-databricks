from datetime import datetime, timedelta

import requests
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from energy_databricks.ingestion.config import BASE_URL, FORMATO_FECHA


def trocear_rango(inicio: datetime, fin: datetime, max_dias: int) -> list[tuple[datetime, datetime]]:
    """
    Divide un rango de fechas en tramos consecutivos de como mucho `max_dias` días.

    Cada tramo acaba un minuto antes de que empiece el siguiente, así ningún instante cae en dos tramos ni queda fuera.

    Args:
        inicio: primer instante del rango.
        fin: último instante del rango (incluido).
        max_dias: duración máxima de cada tramo, en días.

    Returns:
        Lista de tuplas (inicio_tramo, fin_tramo) en orden.

    Raises:
        ValueError: si `max_dias` no es positivo o `inicio` es posterior a `fin`.
    """

    if max_dias <= 0:
        raise ValueError("los días deben ser mayores que 0")

    if inicio > fin:
        raise ValueError("inicio posterior a fin")

    tramos = []
    actual = inicio

    while actual <= fin:
        fin_tramo = min(
            actual + timedelta(days=max_dias) - timedelta(minutes=1), fin
        )  # (actual + tam - 1) permite que un valor no salga en dos tramos distintos
        # tramos.append((actual.strftime('%Y-%m-%dT%H:%M'), fin_tramo.strftime('%Y-%m-%dT%H:%M'))) En caso de que se quieran devolver como texto
        tramos.append((actual, fin_tramo))
        actual = fin_tramo + timedelta(minutes=1)

    return tramos


def construir_params(cfg: dict, inicio: datetime, fin: datetime) -> dict:
    """
    Construye los parámetros de la petición a la API de REE.

    No modifica `cfg`.

    Args:
        cfg: configuración del widget (ver `WIDGETS` en config.py).
        inicio: primer instante a pedir.
        fin: último instante a pedir.

    Returns:
        Diccionario con `start_date`, `end_date` (formato `FORMATO_FECHA`),
        `time_trunc` y, si el widget tiene `geo`, sus parámetros geográficos.
    """

    params = {
        "start_date": inicio.strftime(FORMATO_FECHA),
        "end_date": fin.strftime(FORMATO_FECHA),
        "time_trunc": cfg["time_trunc"],
    }

    if cfg["geo"] is not None:
        params.update(cfg["geo"])  # Se incluyen los valores de 'geo' en caso de que existan

    return params


def es_transitorio(exc: Exception) -> bool:
    """
    Indica si un error merece reintento: red, 429 o 5xx sí; el resto no.
    """

    if isinstance(exc, (requests.Timeout, requests.ConnectionError)):
        return True

    if isinstance(exc, requests.HTTPError):
        if exc.response is None:
            return False

        cod = exc.response.status_code
        return cod == 429 or (500 <= cod <= 599)

    return False


@retry(
    retry=retry_if_exception(
        es_transitorio
    ),  # en caso de que se devuelva un error la función es_transitorio decide si se repite o no
    stop=stop_after_attempt(4),  # se realiza un máximo de 4 intentos
    wait=wait_exponential(multiplier=1, min=1, max=30),  # espera desde 1 segundo hasta 30 como máximo
    reraise=True,  # si se agotan los intentos, lanza el error original
)
def pedir_widget(cfg: dict, inicio: datetime, fin: datetime) -> dict:
    """
    Pide un widget a la API de REE y devuelve el JSON de la respuesta.

    Vuelve ha intentar solo los errores transitorios (ver `es_transitorio`): hasta 4 intentos con esperas de 1, 2 y 4 segundos.

    Args:
        cfg: configuración del widget (ver `WIDGETS` en config.py).
        inicio: primer instante a pedir.
        fin: último instante a pedir; el rango debe caber en un tramo (`max_dias`).

    Returns:
        El JSON de REE como diccionario.

    Raises:
        requests.HTTPError: si REE responde con error (4xx al momento, 5xx tras los reintentos).
        requests.RequestException: si falla la red tras los reintentos.
    """

    url = f"{BASE_URL}{cfg['category']}/{cfg['widget']}"
    params = construir_params(cfg, inicio, fin)

    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()

    return resp.json()

# uv run pytest tests/unit/test_silver.py -v
from datetime import date, datetime

import pytest
from pyspark.sql import functions as F

from energy_databricks.transformations.silver import aplanar, deduplicar, separar_invalida

# Proviene del DESCRIBE que se le realiza al esquema, se hace así para que los tests no dependan de lo que infiera Auto Loader
ESQUEMA_BRONZE = (
    "widget string, "
    "included array<struct<id: string, attributes: struct<"
    "title: string, type: string, `last-update`: string, "
    "values: array<struct<datetime: string, value:double>>>>>,"
    "_source_file string, _ingested_at timestamp"
)


# Todos los test pueden utilizar la función y todo se verá en horario UTC. (fixture es un decorador)
@pytest.fixture(autouse=True)
def zona_utc(spark):
    spark.conf.set("spark.sql.session.timeZone", "UTC")


def fila_bronze(widget, indicadores, fichero="f1.json"):
    # fila de bronze -> id, titulo, tipo, last_update, [(datetime, valor)], ...
    included = [(i, (t, tipo, lu, value)) for i, t, tipo, lu, value in indicadores]

    return (widget, included, fichero, datetime(2026, 11, 30))


def test_aplanar_de_una_fila_por_indicador_e_instancia(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "precios",
                [
                    (
                        "1001",
                        "PVPC",
                        None,
                        "2025-01-28T10:00:00.000+01:00",
                        [("2025-01-01T00:00:00.000+01:00", 100.0), ("2025-01-01T01:00:00.000+01:00", 110.0)],
                    ),
                    (
                        "600",
                        "Precio mercado spot",
                        None,
                        "2025-01-28T10:00:00.000+01:00",
                        [("2025-01-01T00:00:00.000+01:00", 90.0), ("2025-01-01T01:00:00.000+01:00", 95.0)],
                    ),
                ],
            ),
            fila_bronze(
                "demanda",
                [
                    (
                        "10297",
                        "demanda",
                        None,
                        "2025-11-01T10:00:00.000+01:00",
                        [("2025-10-26T02:00:00.000+02:00", -19000.0), ("2025-10-26T02:00:00.000+01:00", 18900.0)],
                    ),
                ],
            ),
        ],
        ESQUEMA_BRONZE,
    )

    resultado = aplanar(bronze)

    assert resultado.count() == 6


def test_aplanar_cambio_de_hora_de_dos_instancias_distintas(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "precios",
                [
                    (
                        "10297",
                        "demanda",
                        None,
                        "2025-11-01T10:00:00.000+01:00",
                        [("2025-10-26T02:00:00.000+02:00", 19000.0), ("2025-10-26T02:00:00.000+01:00", 18900.0)],
                    ),
                ],
            )
        ],
        ESQUEMA_BRONZE,
    )

    resultado = aplanar(bronze)
    horas = sorted(r[0] for r in resultado.select(F.date_format("ts_utc", "yyyy-MM-dd HH:mm")).collect())

    assert horas == ["2025-10-26 00:00", "2025-10-26 01:00"]


def test_comprobar_fecha_local_de_un_dato_diario(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "generacion",
                [
                    (
                        "10288",
                        "Hidráulica",
                        "Renovable",
                        "2026-05-11T21:41:12.000+02:00",
                        [("2025-01-01T00:00:00.000+01:00", 58253.569)],
                    ),
                ],
            )
        ],
        ESQUEMA_BRONZE,
    )

    resultado = aplanar(bronze)
    fecha_actual = resultado.select("fecha_local").first()[0]

    assert fecha_actual == date(2025, 1, 1)


def test_deduplicar_se_queda_con_la_version_mas_nueva(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "precios",
                [
                    ("1001", "PVPC", None, "2025-03-14T10:00:00.000+01:00", [("2025-01-01T00:00:00.000+01:00", 130.0)]),
                ],
                fichero="f1.json",
            ),
            fila_bronze(
                "precios",
                [
                    ("1001", "PVPC", None, "2025-01-28T10:00:00.000+01:00", [("2025-01-01T00:00:00.000+01:00", 100.0)]),
                ],
                fichero="f2.json",
            ),
        ],
        ESQUEMA_BRONZE,
    )

    resultado = deduplicar(aplanar(bronze))

    assert resultado.count() == 1
    assert resultado.first()["valor"] == 130.0


def test_deduplicar_desempata_entre_dos_ficheros_con_mismo_last_update(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "precios",
                [
                    ("1001", "PVPC", None, "2025-03-14T10:00:00.000+01:00", [("2025-01-01T00:00:00.000+01:00", 130.0)]),
                ],
                fichero="f1.json",
            ),
            fila_bronze(
                "precios",
                [
                    ("1001", "PVPC", None, "2025-03-14T10:00:00.000+01:00", [("2025-01-01T00:00:00.000+01:00", 130.0)]),
                ],
                fichero="f2.json",
            ),
        ],
        ESQUEMA_BRONZE,
    )

    resultado = deduplicar(aplanar(bronze))

    assert resultado.count() == 1
    assert resultado.first()["_source_file"] == "f2.json"


def test_separar_manda_a_comprobacion_las_filas_invalidas(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "demanda",
                [
                    (
                        "10297",
                        "Demanda",
                        None,
                        "2025-11-01T10:00:00.000+01:00",
                        [
                            ("2025-01-01T00:00:00.000+01:00", 21000.0),
                            ("2025-01-01T01:00:00.000+01:00", -5.0),
                            ("2025-01-01T02:00:00.000+01:00", None),
                        ],
                    ),
                ],
            )
        ],
        ESQUEMA_BRONZE,
    )

    validas, invalidas = separar_invalida(aplanar(bronze))

    assert validas.count() == 1
    assert sorted(r["comprobar"] for r in invalidas.collect()) == ["demanda no positiva", "valor nulo"]


def test_precios_negativo_es_valido(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "precios",
                [
                    (
                        "1001",
                        "PVPC",
                        None,
                        "2025-11-01T10:00:00.000+01:00",
                        [
                            ("2025-01-01T01:00:00.000+01:00", -5.0),
                        ],
                    ),
                ],
            ),
        ],
        ESQUEMA_BRONZE,
    )

    validas, invalidas = separar_invalida(aplanar(bronze))

    assert invalidas.count() == 0
    assert validas.first()["valor"] == -5.0


def test_separar_ts_utc_y_version_nulas(spark):
    bronze = spark.createDataFrame(
        [
            fila_bronze(
                "precios",
                [
                    ("1001", "PVPC", None, None, [("2025-01-01T00:00:00.000+01:00", 130.0)]),
                ],
                fichero="f1.json",
            ),
            fila_bronze(
                "precios",
                [
                    ("1001", "PVPC", None, "2025-03-14T10:00:00.000+01:00", [(None, 130.0)]),
                ],
                fichero="f2.json",
            ),
        ],
        ESQUEMA_BRONZE,
    )

    validas, invalidas = separar_invalida(aplanar(bronze))

    assert validas.count() == 0
    assert invalidas.count() == 2
    assert sorted(r["comprobar"] for r in invalidas.collect()) == ["ts_utc nulo", "version nula"]

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

CLAVE = ["widget", "indicador_id", "ts_utc"]


def aplanar(bronze: DataFrame) -> DataFrame:
    df_1 = bronze.select("widget", F.explode("included").alias("ind"), "_source_file", "_ingested_at")

    df_2 = df_1.select(
        "widget",
        F.col("ind.id").alias("indicador_id"),
        F.col("ind.attributes.title").alias("indicador"),
        F.col("ind.attributes.type").alias("tipo"),
        F.to_timestamp("ind.attributes.`last-update`").alias("version"),
        F.explode("ind.attributes.values").alias("v"),
        "_source_file",
        "_ingested_at",
    )

    df_3 = df_2.select(
        "widget",
        "indicador_id",
        "indicador",
        "tipo",
        F.to_timestamp("v.datetime").alias("ts_utc"),
        F.to_date(F.from_utc_timestamp(F.col("v.datetime"), "Europe/Madrid")).alias("fecha_local"),
        F.col("v.value").alias("valor"),
        "version",
        "_source_file",
        "_ingested_at",
    )

    return df_3


def deduplicar(df: DataFrame) -> DataFrame:
    window = Window.partitionBy(CLAVE).orderBy(F.col("version").desc(), F.col("_source_file").desc())

    sin_duplicados = df.withColumn("rn", F.row_number().over(window)).filter("rn = 1").drop("rn")

    return sin_duplicados

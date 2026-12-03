from pyspark.sql import DataFrame, SparkSession, Window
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


def merge_silver(df: DataFrame, tabla: str) -> None:
    spark = df.sparkSession

    if not spark.catalog.tableExists(tabla):
        df.write.saveAsTable(tabla)
        return

    df.createOrReplaceTempView("cambios")
    condicion = " AND ".join(f"t.{c} = s.{c}" for c in CLAVE)

    spark.sql(f"""
        MERGE INTO {tabla} as t
        USING cambios AS s
        ON {condicion}
        WHEN MATCHED AND s.version > t.version THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """)


def cargar_silver(spark: SparkSession, tabla_bronze: str, ruta_checkpoint: str, tabla_silver: str) -> None:

    def procesar_por_lote(lote: DataFrame, id_lote: int) -> None:
        valido, invalido = separar_invalida(aplanar(lote))
        merge_silver(deduplicar(valido), tabla_silver)
        invalido.write.mode("append").saveAsTable(tabla_silver + "_datos_no_validos")

    (
        spark.readStream.table(tabla_bronze)
        .writeStream.foreachBatch(procesar_por_lote)
        .option("checkpointLocation", ruta_checkpoint)
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )


def separar_invalida(df: DataFrame) -> tuple[DataFrame, DataFrame]:
    comprobar = (
        F.when(F.col("valor").isNull(), "valor nulo")
        .when(F.col("ts_utc").isNull(), "ts_utc nulo")
        .when(F.col("version").isNull(), "version nula")
        .when((F.col("widget") == "demanda") & (F.col("valor") <= 0), "demanda < 0")
    )

    df_comprobar = df.withColumn("comprobar", comprobar)

    valido = df_comprobar.filter(F.col("comprobar").isNull()).drop("comprobar")
    invalido = df_comprobar.filter(F.col("comprobar").isNotNull())

    return valido, invalido

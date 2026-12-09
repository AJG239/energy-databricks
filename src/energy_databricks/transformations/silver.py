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

    crear_tabla_silver(spark, tabla)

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
        .when((F.col("widget") == "demanda") & (F.col("valor") <= 0), "demanda no positiva")
    )

    df_comprobar = df.withColumn("comprobar", comprobar)

    valido = df_comprobar.filter(F.col("comprobar").isNull()).drop("comprobar")
    invalido = df_comprobar.filter(F.col("comprobar").isNotNull())

    return valido, invalido


def crear_tabla_silver(spark: SparkSession, tabla: str) -> None:
    spark.sql(f"""
        CREATE TABLE IF NOT EXISTS {tabla} (
            widget        STRING    COMMENT 'Widget de REE: precios, demanda o generacion',
            indicador_id  STRING    COMMENT 'Id del indicador en REE (p. ej. 1001 = PVPC)',
            indicador     STRING    COMMENT 'Nombre del indicador',
            tipo          STRING    COMMENT 'Renovable / No-Renovable / total (solo generación)',
            ts_utc        TIMESTAMP COMMENT 'Instante del dato en UTC',
            fecha_local   DATE      COMMENT 'Día en hora de Madrid (agrupar por días)',
            valor         DOUBLE    COMMENT 'Valor: €/MWh (precios), MW (demanda), MWh/día (generación)',
            version       TIMESTAMP COMMENT 'last-update de REE: fecha de la revisión del dato',
            _source_file  STRING    COMMENT 'Fichero de landing de origen',
            _ingested_at  TIMESTAMP COMMENT 'Momento de carga en bronze'
        )
        COMMENT 'REE en formato largo: una fila por widget, indicador e instante. Clave: widget + indicador_id + ts_utc. Se queda la revisión más reciente de REE.'
    """)

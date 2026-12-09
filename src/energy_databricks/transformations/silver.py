from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

CLAVE = ["widget", "indicador_id", "ts_utc"]


def aplanar(bronze: DataFrame) -> DataFrame:
    """
    Pasa el JSON de bronze a formato largo: una fila por widget, indicador e instante.

    `ts_utc` se obtiene del desfase que trae REE y `fecha_local` es el día en Madrid
    (ver ADR 0004). `version` es el `last-update` del indicador.

    Args:
        bronze: filas de bronze (una por fichero de landing).

    Returns:
        DataFrame con las columnas de silver, todavía sin deduplicar ni validar.
    """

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
    """
    Deja una sola fila por clave (`CLAVE`), la de la revisión más reciente de REE.

    Si dos filas tienen la misma `version`, gana la de `_source_file` mayor, que es la
    de la ingesta más reciente porque la ruta empieza por `ingesta=AAAA-MM-DD`.

    Args:
        df: filas aplanadas.

    Returns:
        DataFrame sin claves repetidas.
    """

    window = Window.partitionBy(CLAVE).orderBy(F.col("version").desc(), F.col("_source_file").desc())

    sin_duplicados = df.withColumn("rn", F.row_number().over(window)).filter("rn = 1").drop("rn")

    return sin_duplicados


def merge_silver(df: DataFrame, tabla: str) -> None:
    """
    Inserta o actualiza las filas en la tabla silver con un MERGE.

    Crea la tabla si no existe. Una clave nueva se inserta; una existente solo se
    actualiza si llega una `version` más nueva, así repetir un lote no cambia nada.

    Args:
        df: filas válidas y sin duplicados.
        tabla: nombre completo de la tabla silver.
    """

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
    """
    Procesa de forma incremental lo nuevo de bronze y lo lleva a silver.

    Lee bronze como stream (`availableNow`) y, por cada lote: aplana, separa las filas
    no válidas, deduplica y hace el MERGE. Las no válidas se añaden a `{tabla_silver}_datos_no_validos`.

    Args:
        spark: sesión de Spark.
        tabla_bronze: nombre completo de la tabla bronze.
        ruta_checkpoint: carpeta del checkpoint de este stream.
        tabla_silver: nombre completo de la tabla silver.
    """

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
    """
    Separa las filas válidas de las que no pasan las reglas de calidad.

    Reglas, en este orden: valor nulo, `ts_utc` nulo, `version` nula y demanda no positiva. Los precios pueden ser 0 o negativos.

    Args:
        df: filas aplanadas.

    Returns:
        Tupla (validas, invalidas). `invalidas` lleva la columna `comprobar` con la primera regla que incumple.
    """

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
    """
    Crea la tabla silver con su esquema y comentarios si todavía no existe.

    Args:
        spark: sesión de Spark.
        tabla: nombre completo de la tabla silver.
    """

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

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, current_timestamp


def cargar_bronze(spark: SparkSession, ruta_landing: str, ruta_checkpoint: str, tabla: str) -> None:
    """
    Carga en bronze los JSON nuevos de landing con Auto Loader.

    Procesa solo los ficheros que no estén en el checkpoint (`availableNow`) y espera
    a que termine. Añade `_source_file` e `_ingested_at` y el comentario de la tabla.

    Args:
        spark: sesión de Spark.
        ruta_landing: carpeta de landing a leer (p. ej. `.../landing/fuente=ree`).
        ruta_checkpoint: carpeta del checkpoint; el esquema inferido se guarda en `/schema`.
        tabla: nombre completo de la tabla bronze (`catalogo.schema.tabla`).
    """

    (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("cloudFiles.schemaLocation", ruta_checkpoint + "/schema")
        .option("cloudFiles.inferColumnTypes", "true")
        .load(ruta_landing)
        .select("*", col("_metadata.file_path").alias("_source_file"), current_timestamp().alias("_ingested_at"))
        .writeStream.option("checkpointLocation", ruta_checkpoint)
        .trigger(availableNow=True)
        .toTable(tabla)
        .awaitTermination()
    )

    spark.sql(
        f"COMMENT ON TABLE {tabla} IS 'JSON de la API de REE tal cual llegan a landing, uno por fila, con widget, ingesta, _source_file e _ingested_at.'"
    )

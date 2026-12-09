import argparse

from pyspark.sql import SparkSession

from energy_databricks.transformations.silver import cargar_silver


def main():
    """
    Entry point `silver`: lee los argumentos del job y llama a `cargar_silver`.
    """

    parser = argparse.ArgumentParser(description="De bronze a silver")

    parser.add_argument("--bronze", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--silver", required=True)

    args = parser.parse_args()

    spark = SparkSession.builder.getOrCreate()
    cargar_silver(spark, args.bronze, args.checkpoint, args.silver)


if __name__ == "__main__":
    main()

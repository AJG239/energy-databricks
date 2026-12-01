import argparse

from pyspark.sql import SparkSession

from energy_databricks.transformations.silver import cargar_silver


def main():
    parser = argparse.ArgumentParser(description="De bronze a silver con AutoLoader")

    parser.add_argument("--bronze", default=True)
    parser.add_argument("--checkpoint", default=True)
    parser.add_argument("--silver", default=True)

    args = parser.parse_args()

    spark = SparkSession.builder.getOrCreate()
    cargar_silver(spark, args.bronze, args.checkpoint, args.silver)


if __name__ == "__main__":
    main()

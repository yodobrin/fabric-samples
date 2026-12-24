# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # NB_Gold_Publish
# Builds the monthly recall aggregate from Silver, lands it in a staging table, and then
# writes the small synthetic summary to the Warehouse. Use the same JDBC connection as
# bootstrap because the Spark Warehouse connector requires an interactive user.


# PARAMETERS CELL ********************

# Overridden by the orchestrator's base parameters. Defaults keep a standalone
# run reproducible.
as_of_date = "2024-12-31"
run_mode = "full"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Shared environment binding

# CELL ********************

%run NB_Common

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from pyspark.sql import functions as F

SILVER_LAKEHOUSE = "Caldova_Silver"
STAGING_TABLE = "monthly_recall_summary_staging"
GOLD_WAREHOUSE = "Caldova_Gold"
GOLD_TABLE = "monthly_recall_summary"

recalls_path = table_path(SILVER_LAKEHOUSE, "drug_recalls")
staging_path = table_path(SILVER_LAKEHOUSE, STAGING_TABLE)

recalls_df = spark.read.format("delta").load(recalls_path)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## The monthly aggregate
# One row per month, classification, and reason category. `countDistinct` on recall number
# rather than a plain count, because a single recall can appear more than once upstream and the
# headline figure the audience reads must be recalls, not rows.

# CELL ********************

summary_df = (
    recalls_df.withColumn("month_start", F.trunc("report_date", "month"))
    .groupBy("month_start", "classification", "reason_category")
    .agg(
        F.countDistinct("recall_number").alias("recall_count"),
        F.countDistinct("recalling_firm").alias("affected_firm_count"),
        F.sum(F.col("is_ongoing").cast("long")).alias("ongoing_recall_count"),
        F.max("report_date").alias("latest_report_date"),
        # Tutorial: Ongoing 90+ Days. Uncomment the calculation below.
        # F.sum(
        #     F.when(
        #         F.col("is_ongoing")
        #         & (F.datediff(F.to_date(F.lit(as_of_date)), "recall_initiation_date") >= 90),
        #         1,
        #     ).otherwise(0)
        # ).alias("aged_recall_count"),
    )
    .orderBy("month_start", "classification", "reason_category")
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Publish Gold
# Two writes, and they are not redundant.
# The staging table is the Lakehouse copy of the aggregate and supports validation and Spark
# consumers. Writing the same DataFrame directly to the Warehouse avoids waiting for the
# Lakehouse SQL analytics endpoint to refresh. This is not a bulk loading pattern.


# CELL ********************

def publish_summary(frame):
    rows = frame.take(4)
    if len(rows) not in (2, 3):
        raise ValueError("Expected two or three synthetic summary rows.")
    columns = ["month_start", "classification", "reason_category", "recall_count",
               "affected_firm_count", "ongoing_recall_count", "latest_report_date"]
    if frame.columns == columns + ["aged_recall_count"]:
        columns.append("aged_recall_count")
    elif frame.columns != columns:
        raise ValueError(f"Unexpected Gold columns: {frame.columns}")
    connection = warehouse_connection()
    try:
        connection.setAutoCommit(False)
        connection.createStatement().executeUpdate("DELETE FROM dbo.monthly_recall_summary")
        insert = connection.prepareStatement(
            f"INSERT INTO dbo.monthly_recall_summary ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' for _ in columns)})"
        )
        for row in rows:
            for index, value in enumerate(row, 1):
                if isinstance(value, int):
                    insert.setLong(index, value)
                else:
                    insert.setString(index, str(value))
            insert.executeUpdate()
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

(
    summary_df.write.format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .save(staging_path)
)

publish_summary(summary_df)

run_summary(
    as_of_date,
    run_mode,
    staging_table=f"{SILVER_LAKEHOUSE}.dbo.{STAGING_TABLE}",
    rows_staged=summary_df.count(),
    source_table=f"{SILVER_LAKEHOUSE}.dbo.drug_recalls",
    warehouse_table=f"{GOLD_WAREHOUSE}.dbo.{GOLD_TABLE}",
    warehouse_load="Transactional JDBC replacement of the synthetic summary",
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

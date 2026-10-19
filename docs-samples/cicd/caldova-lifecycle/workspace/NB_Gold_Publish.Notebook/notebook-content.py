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
# **writes it to the Gold Warehouse from this notebook**, using the Spark connector for
# Fabric Data Warehouse (`synapsesql`).
# The connector resolves the Warehouse endpoint itself from the Spark session, so no
# hostname, no item GUID, and no Variable Library entry are needed, and it stages the data
# and ingests it with `COPY INTO` rather than row-by-row over JDBC.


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
# Lakehouse SQL analytics endpoint to refresh. The connector resolves `Caldova_Gold` by name,
# discovers the endpoint, stages the data, and ingests it with `COPY INTO`.


# CELL ********************

import com.microsoft.spark.fabric
from com.microsoft.spark.fabric.Constants import Constants

(
    summary_df.write.format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .save(staging_path)
)

summary_df.write.mode("overwrite").synapsesql(
    f"{GOLD_WAREHOUSE}.dbo.{GOLD_TABLE}"
)

run_summary(
    as_of_date,
    run_mode,
    staging_table=f"{SILVER_LAKEHOUSE}.dbo.{STAGING_TABLE}",
    rows_staged=summary_df.count(),
    source_table=f"{SILVER_LAKEHOUSE}.dbo.drug_recalls",
    warehouse_table=f"{GOLD_WAREHOUSE}.dbo.{GOLD_TABLE}",
    warehouse_load="Spark connector for Fabric Data Warehouse, written from this DataFrame",
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

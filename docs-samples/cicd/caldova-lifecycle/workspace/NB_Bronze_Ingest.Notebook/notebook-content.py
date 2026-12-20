# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # NB_Bronze_Ingest
# Load a fixed set of fictional recall reports into Bronze. The source travels with the
# notebook. No external data service or preloaded Lakehouse file is required.

# PARAMETERS CELL ********************

# Standalone runs, including Deployment Plan post-actions, use these defaults.
# The orchestration pipeline passes the active VL_Caldova reporting window and cap.
as_of_date = "2024-12-31"
run_mode = "full"
window_start = "2024-10-01"
window_end = "2025-01-01"
max_records = 1000
seed_reject = True

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

%run NB_Common

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Select synthetic reports
# Use the report date, not the initiation date, to select records. Both reports for C
# are in the November window. Silver must keep the December update. D appears only
# in the wider window. A and B share a firm and a Gold group.

# CELL ********************

import json
from datetime import date, datetime, timezone

from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

start = date.fromisoformat(window_start)
end = date.fromisoformat(window_end)
if not start <= date.fromisoformat(as_of_date) < end:
    raise ValueError(f"as_of_date {as_of_date} is outside [{window_start}, {window_end}).")
if int(max_records) < 1:
    raise ValueError("max_records must be positive.")


def report(number, status, reported, initiated, classification, firm, reason):
    return {
        "event_id": f"CALDOVA-{number}-{reported}",
        "recall_number": number,
        "status": status,
        "report_date": reported,
        "recall_initiation_date": initiated,
        "center_classification_date": reported,
        "classification": classification,
        "recalling_firm": firm,
        "product_description": f"Sample product {number}",
        "reason_for_recall": reason,
    }


reports = [
    report("A", "Ongoing", "20241201", "20241002", "Class I", "Firm 1", "Contamination"),
    report("B", "Ongoing", "20241202", "20241003", "Class I", "Firm 1", "Sterility concern"),
    report("C", "Ongoing", "20241101", "20240922", "Class II", "Firm 2", "Incorrect label"),
    report("C", "Terminated", "20241203", "20240922", "Class II", "Firm 2", "Incorrect label"),
    report("D", "Ongoing", "20241004", "20241001", "Class III", "Firm 3", "Low potency"),
]

source_records = sorted(
    (r for r in reports if start <= datetime.strptime(r["report_date"], "%Y%m%d").date() < end),
    key=lambda r: (r["report_date"], r["recall_number"]),
)[:int(max_records)]
if not source_records:
    raise ValueError(f"No synthetic reports in [{window_start}, {window_end}).")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Seed a reject and build Bronze
# Add one malformed row after filtering so Silver can demonstrate both rejection
# reasons. Keep the original payload for audit, with blank scalar fields stored as null.

# CELL ********************

SEEDED_REJECT = {
    "event_id": "SEEDED-DEFECT-0001",
    "recall_number": "",
    "report_date": "",
    "recalling_firm": "Seeded Data Quality Defect",
    "product_description": "Synthetic record with missing business keys.",
    "reason_for_recall": "Seeded so the data-quality branch is demonstrable.",
    "status": "Terminated",
    "classification": "Class II",
}

records = source_records + ([SEEDED_REJECT] if seed_reject else [])
fields = list(reports[0])
schema = StructType([StructField(field, StringType(), True) for field in fields + ["raw_payload"]])
rows = [
    {**{key: record.get(key) or None for key in fields}, "raw_payload": json.dumps(record, sort_keys=True)}
    for record in records
]
ingested_at = datetime.now(timezone.utc)
source_mode = "synthetic"
bronze_df = (
    spark.createDataFrame(rows, schema=schema)
    .withColumn("source_system", F.lit("Caldova sample"))
    .withColumn("source_mode", F.lit(source_mode))
    .withColumn("source_query", F.lit(f"report_date in [{window_start}, {window_end})"))
    .withColumn("ingested_at_utc", F.lit(ingested_at))
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Write Bronze
# Overwrite the previous window so retries do not append duplicate reports.

# CELL ********************

bronze_table_path = table_path("Caldova_Bronze", "drug_enforcement_raw")
(
    bronze_df.write.format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .save(bronze_table_path)
)

run_summary(
    as_of_date,
    run_mode,
    table=bronze_table_path,
    rows_written=bronze_df.count(),
    source_mode=source_mode,
    max_records=int(max_records),
    seed_reject=seed_reject,
    ingested_at_utc=ingested_at.isoformat(),
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

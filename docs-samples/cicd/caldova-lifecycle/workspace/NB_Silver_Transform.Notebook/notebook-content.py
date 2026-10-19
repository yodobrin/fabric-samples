# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # NB_Silver_Transform
# Turns the raw Bronze payload into a typed, deduplicated, business-ready table, and separates
# out the records that fail the quality rules instead of dropping them.
# Three things happen here, in order: typing and categorization, the quality split, then
# deduplication to one row per recall. Rejected records are written to their own table with the
# reason attached, because a record that silently disappears cannot be investigated.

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

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.window import Window

BRONZE_LAKEHOUSE = "Caldova_Bronze"
SILVER_LAKEHOUSE = "Caldova_Silver"

bronze_table_path = table_path(BRONZE_LAKEHOUSE, "drug_enforcement_raw")
silver_valid_path = table_path(SILVER_LAKEHOUSE, "drug_recalls")
silver_rejected_path = table_path(SILVER_LAKEHOUSE, "drug_recalls_rejected")

raw_df = spark.read.format("delta").load(bronze_table_path)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Typing and categorization
# Dates arrive as `yyyyMMdd` strings and are parsed once, here, so nothing downstream has to
# guess at a format. `reason_category` collapses free-text recall reasons into a small set of
# buckets, which is what makes the Gold aggregation meaningful: grouping by raw
# `reason_for_recall` would produce one group per record.

# CELL ********************

typed_df = (
    raw_df.withColumn(
        "recall_initiation_date",
        F.to_date("recall_initiation_date", "yyyyMMdd"),
    )
    .withColumn(
        "center_classification_date",
        F.to_date("center_classification_date", "yyyyMMdd"),
    )
    .withColumn("report_date", F.to_date("report_date", "yyyyMMdd"))
    .withColumn("classification", F.trim("classification"))
    .withColumn("recall_number", F.trim("recall_number"))
    .withColumn("recalling_firm", F.trim("recalling_firm"))
    .withColumn(
        "is_ongoing",
        F.lower(F.trim("status")).isin("ongoing", "pending"),
    )
    .withColumn(
        "reason_category",
        F.when(
            F.lower("reason_for_recall").rlike("steril|microbial|contamin"),
            F.lit("Contamination or sterility"),
        )
        .when(
            F.lower("reason_for_recall").rlike("label|misbrand|packag"),
            F.lit("Labeling or packaging"),
        )
        .when(
            F.lower("reason_for_recall").rlike("potency|assay|strength"),
            F.lit("Potency or strength"),
        )
        .when(
            F.lower("reason_for_recall").rlike("cgmp|good manufacturing"),
            F.lit("Manufacturing practice"),
        )
        .otherwise(F.lit("Other")),
    )
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## The quality split
# A record needs a recall number and a report date to be usable: one identifies it, the other
# places it in time, and Gold groups by month. Anything missing either is routed to the reject
# table with the reason recorded, rather than filtered away.
# The two filters are derived from a single predicate, so the valid and rejected sets are
# guaranteed complementary. Written as two independent filters, they can drift and silently
# lose or duplicate rows.

# CELL ********************

is_rejected = (
    F.col("recall_number").isNull()
    | (F.length("recall_number") == 0)
    | F.col("report_date").isNull()
)

rejected_df = typed_df.filter(is_rejected).withColumn(
    "rejection_reason",
    F.concat_ws(
        "; ",
        F.when(
            F.col("recall_number").isNull() | (F.length("recall_number") == 0),
            F.lit("missing recall_number"),
        ),
        F.when(F.col("report_date").isNull(), F.lit("invalid report_date")),
    ),
)

valid_df = typed_df.filter(~is_rejected)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Deduplication, and a tiebreaker that actually breaks ties
# One row per `recall_number`, keeping the most recent report.
# The previous tiebreaker was `ingested_at_utc`, which is stamped once per run and is therefore
# **identical for every row**. It could never discriminate, so any two records sharing a recall
# number and report date were ordered arbitrarily by Spark, and two runs over identical input
# could keep different rows. That is a correctness bug on its own, and it is fatal to the
# validation notebook, which asserts that the same input produces the same fingerprint.
# The tiebreaker now ends in a total order: `event_id`, then a hash of the raw payload. The
# hash is the backstop that guarantees determinism even when everything else is equal, since
# two records with the same payload are interchangeable by definition.

# CELL ********************

latest_record = Window.partitionBy("recall_number").orderBy(
    F.col("report_date").desc(),
    F.col("recall_initiation_date").desc_nulls_last(),
    F.col("event_id").desc_nulls_last(),
    F.sha2(F.col("raw_payload"), 256).desc(),
)

silver_df = (
    valid_df.withColumn("_row_number", F.row_number().over(latest_record))
    .filter(F.col("_row_number") == 1)
    .drop("_row_number")
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Write Silver
# Two write paths, chosen by `run_mode`:
# - `full` overwrites. A closed window reloaded end to end, which is what the demo runs and
#   what the validation notebook fingerprints.
# - `incremental` MERGEs on `recall_number`, updating rows that changed and inserting new ones,
#   leaving untouched history alone. This is the path a real pharmacovigilance feed would use,
#   since recalls are amended over time rather than reloaded.
# Both are idempotent: re-running either over the same input reproduces the same table rather
# than appending a second copy. The Gold load depends on that, and so does any stage retry.

# CELL ********************


def write_silver(df, path, merge_keys):
    """Overwrite in full mode; MERGE in incremental mode. Both are idempotent.

    The merge keys must uniquely identify a row in `df`. Delta fails a MERGE at
    runtime when one target row matches several source rows, but only sometimes, so a
    non-unique key produces an error that appears on some runs and not others. That is
    the worst possible shape for a live demo, so uniqueness is asserted up front with a
    message that names the offending key instead of surfacing a Delta internal error.
    """
    if run_mode != "incremental" or not DeltaTable.isDeltaTable(spark, path):
        if run_mode == "incremental":
            print(
                f"run_mode is 'incremental' but no Delta table exists at {path} yet; "
                "writing the initial full load instead."
            )
        (
            df.write.format("delta")
            .mode("overwrite")
            .option("overwriteSchema", "true")
            .save(path)
        )
        return "overwrite"

    total = df.count()
    distinct_keys = df.select(*merge_keys).distinct().count()
    if distinct_keys != total:
        raise ValueError(
            f"MERGE into {path} is keyed on {merge_keys}, but those columns are not "
            f"unique in the source: {total} rows collapse to {distinct_keys} distinct "
            "keys. Delta would either fail with an ambiguous-match error or silently "
            "keep an arbitrary row. Choose a key that is unique per row."
        )

    condition = " AND ".join(f"target.{key} = source.{key}" for key in merge_keys)
    (
        DeltaTable.forPath(spark, path)
        .alias("target")
        .merge(df.alias("source"), condition)
        .whenMatchedUpdateAll()
        .whenNotMatchedInsertAll()
        .execute()
    )
    return "merge"


valid_write_mode = write_silver(silver_df, silver_valid_path, ["recall_number"])
# The reject table is keyed on recall_number for the same reason the valid table is:
# one openFDA event_id spans many recall_number rows, so event_id is not unique per row
# and was never a usable merge key. Rejected rows can have a NULL recall_number (that is
# one of the reasons a row is rejected), so a surrogate is used when it is missing: the
# key must still be stable across runs, hence a hash of the payload rather than a
# random id.
rejected_keyed_df = rejected_df.withColumn(
    "reject_key",
    F.coalesce(F.col("recall_number"), F.concat_ws(":", F.lit("nokey"),
                                                   F.sha2(F.col("raw_payload"), 256))),
)
rejected_write_mode = write_silver(rejected_keyed_df, silver_rejected_path, ["reject_key"])

run_summary(
    as_of_date,
    run_mode,
    valid_table="dbo.drug_recalls",
    valid_rows=silver_df.count(),
    valid_write_mode=valid_write_mode,
    rejected_table="dbo.drug_recalls_rejected",
    rejected_rows=rejected_df.count(),
    rejected_write_mode=rejected_write_mode,
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

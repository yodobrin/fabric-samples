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
# Lands a bounded window of openFDA drug enforcement records in the Bronze Lakehouse, exactly
# as received. Bronze keeps the payload verbatim: no typing, no cleaning, no deduplication.
# Everything that interprets the data happens in Silver, so the raw record stays auditable.
# Source: the live openFDA API when reachable, otherwise a frozen snapshot in OneLake. Which
# one was used is recorded on every row in `source_mode`, so a run is never ambiguous about
# where its data came from.

# PARAMETERS CELL ********************

# Overridden by the orchestrator's base parameters. Defaults keep a standalone
# run reproducible.
as_of_date = "2024-12-31"
run_mode = "full"
allow_snapshot_fallback = True
# The reporting window. An environment value, so the orchestrator sources it from the
# Variable Library: Dev loads a small window, Prod the real one.
window_start = "2024-01-01"
window_end = "2025-01-01"
# Upper bound on records pulled from openFDA. An environment guard-rail, so the
# orchestrator sources it from the Variable Library rather than from a run parameter.
max_records = 1000
# Seeds one deliberately malformed record so the Silver data-quality branch has something to
# reject. Real openFDA data is clean, so without this the reject table is empty and the
# quality beat of the demo shows an empty table, which proves nothing.
seed_reject = True

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Shared environment binding
# `NB_Common` resolves the workspace, the ring-aware Fabric API host, items by display name,
# and OneLake paths. Keeping it in one place is what stops the three medallion notebooks from
# drifting into three different shapes again.

# CELL ********************

%run NB_Common

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json
from datetime import datetime, timedelta, timezone

import requests
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

API_URL = "https://api.fda.gov/drug/enforcement.json"
# openFDA wants yyyyMMdd and an inclusive upper bound, while the window is expressed as a
# half-open interval, so the end is stepped back one day rather than reformatted blindly.
_start = datetime.strptime(window_start, "%Y-%m-%d")
_end = datetime.strptime(window_end, "%Y-%m-%d") - timedelta(days=1)
SEARCH_QUERY = f"report_date:[{_start:%Y%m%d} TO {_end:%Y%m%d}]"

# `as_of_date` is a label carried through every layer's run summary, but it is set
# independently of the reporting window (pipeline parameter default vs Variable Library),
# so the two can silently disagree and every layer will then report a period it did not
# actually cover. It is only a label, which is exactly why nothing else catches it.
_as_of = datetime.strptime(as_of_date, "%Y-%m-%d")
if not (_start <= _as_of <= _end):
    raise ValueError(
        f"as_of_date {as_of_date} falls outside the reporting window "
        f"[{window_start}, {window_end}). Every layer would be labelled with a period "
        "it did not ingest. Align the pipeline parameter with the Variable Library "
        "window before running."
    )
PAGE_SIZE = 500
MAX_RECORDS = int(max_records)

BRONZE_LAKEHOUSE = "Caldova_Bronze"
BRONZE_TABLE = "drug_enforcement_raw"
SNAPSHOT_FILE = "landing/openfda-drug-enforcement-2024.json"

bronze_table_path = table_path(BRONZE_LAKEHOUSE, BRONZE_TABLE)
snapshot_path = files_path(BRONZE_LAKEHOUSE, SNAPSHOT_FILE)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## The record shape
# A fixed field list, so a change in the API surface shows up as a missing value rather than a
# silently different schema. `openfda_json` and `raw_payload` keep the nested original, since
# Bronze's job is to lose nothing.

# CELL ********************

fields = [
    "status",
    "city",
    "state",
    "country",
    "classification",
    "product_type",
    "event_id",
    "recalling_firm",
    "address_1",
    "address_2",
    "postal_code",
    "voluntary_mandated",
    "initial_firm_notification",
    "distribution_pattern",
    "recall_number",
    "product_description",
    "product_quantity",
    "reason_for_recall",
    "recall_initiation_date",
    "center_classification_date",
    "report_date",
    "code_info",
    "openfda_json",
    "raw_payload",
]


def normalize_record(record):
    """Flatten one API record to the fixed field list, preserving the original payload.

    Missing scalars stay NULL rather than becoming "". The previous
    `str(record.get(field, ""))` had two failure modes that both produce plausible but
    wrong Gold: a missing `recalling_firm` became "" and was counted as a real firm by
    countDistinct, and a JSON null became the literal string "None", which can survive
    into a category. It also made "absent" and "genuinely empty" indistinguishable, and
    it is why the reject-path merge key could collide on "".
    """
    out = {}
    for field in fields:
        if field == "openfda_json":
            out[field] = json.dumps(record.get("openfda", {}), sort_keys=True)
        elif field == "raw_payload":
            out[field] = json.dumps(record, sort_keys=True)
        else:
            value = record.get(field)
            # None covers both an absent key and an explicit JSON null. An empty or
            # whitespace-only string is also absence of a value, not a value.
            out[field] = None if value is None or str(value).strip() == "" else str(value)
    return out

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Fetching, with a bounded page loop
# The loop is bounded by `MAX_RECORDS` on the **request**, not only on the exit test. Asking
# for a full page when only part of it is wanted overshoots the declared cap, which makes the
# ingested row count depend on page size rather than on the stated limit, and that in turn
# makes two runs of the same window disagree.

# CELL ********************


def fetch_live_records():
    """Page the openFDA API up to MAX_RECORDS, never past it.

    `sort` is not optional. openFDA does not guarantee a stable default ordering, so
    without it two things break: pages can overlap or skip records as the backend
    reorders between requests, and when the result set is larger than MAX_RECORDS two
    identical runs can return different top-N subsets. The most likely action on stage
    is a retry, and a retry that ingests different data while the pipeline stays green
    is precisely the failure this demo is meant to argue against.

    report_date alone is not a total order because many recalls share a date, so
    recall_number, which is unique per record, is the tiebreaker.
    """
    records = []
    skip = 0
    while skip < MAX_RECORDS:
        page_size = min(PAGE_SIZE, MAX_RECORDS - skip)
        response = requests.get(
            API_URL,
            params={
                "search": SEARCH_QUERY,
                "sort": "report_date:asc",
                "limit": page_size,
                "skip": skip,
            },
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        page = payload.get("results", [])
        records.extend(page)
        total = int(payload.get("meta", {}).get("results", {}).get("total", 0))
        skip += len(page)
        if not page or skip >= total:
            break
    if not records:
        raise RuntimeError("The openFDA response did not contain any records.")
    # Deterministic total order applied locally as well, so the MAX_RECORDS cut is
    # reproducible even if the service ignores or ties on the requested sort.
    records.sort(key=lambda r: (str(r.get("report_date", "")),
                                str(r.get("recall_number", ""))))
    return records[:MAX_RECORDS]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Source selection, and why the fallback is loud
# The frozen snapshot exists so a conference demo does not depend on a public API being up.
# It is a legitimate path, not an error, but it must never be silent: a run that quietly
# served cached data while the presenter says "live from openFDA" is worse than a run that
# fails. The reason is printed, recorded on every row, and returned in the run summary.
# `allow_snapshot_fallback` makes the choice explicit. Set it to `False` to prove the live
# path really works.

# CELL ********************

source_error = None
try:
    source_records = fetch_live_records()
    source_mode = "openfda_live"
except (requests.RequestException, RuntimeError, ValueError) as exc:
    source_error = f"{type(exc).__name__}: {exc}"
    if not allow_snapshot_fallback:
        raise RuntimeError(
            "The live openFDA request failed and allow_snapshot_fallback is False, "
            f"so this run will not silently serve cached data. Cause: {source_error}"
        ) from exc
    print(
        "WARNING: the live openFDA request failed, falling back to the frozen OneLake "
        f"snapshot. This run is NOT live data. Cause: {source_error}"
    )
    snapshot = spark.read.option("multiline", "true").json(snapshot_path).first()
    source_records = [row.asDict(recursive=True) for row in snapshot["results"]]
    # The snapshot must honour the SAME window as the live path. It previously applied
    # only MAX_RECORDS, so a fallback run ingested whatever the snapshot happened to
    # contain while reporting success. Every layer then stayed mutually consistent and
    # described the wrong period, which means the cross-layer derivability check passes
    # too: internally coherent, externally wrong, exactly like the Gold staleness bug.
    _win_start = f"{_start:%Y%m%d}"
    _win_end = f"{_end:%Y%m%d}"
    in_window = [
        r for r in source_records
        if _win_start <= str(r.get("report_date", "")) <= _win_end
    ]
    if not in_window:
        raise RuntimeError(
            f"The frozen snapshot contains no records in the requested window "
            f"[{window_start}, {window_end}). Serving out-of-window cached data would "
            "misreport the period, so this run fails instead."
        )
    if len(in_window) < len(source_records):
        print(f"snapshot filtered to the requested window: "
              f"{len(source_records)} -> {len(in_window)} records")
    in_window.sort(key=lambda r: (str(r.get("report_date", "")),
                                  str(r.get("recall_number", ""))))
    source_records = in_window[:MAX_RECORDS]
    source_mode = "onelake_frozen_snapshot"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## The seeded reject
# openFDA data is clean, so the Silver reject branch never fires and the data-quality beat of
# the demo shows an empty table. That is the opposite of the point being made.
# One synthetic record is appended, missing both business keys. It is deliberately identifiable
# (`event_id = SEEDED-DEFECT-0001`) so nobody mistakes it for real source data, and it is
# governed by a parameter so it can be turned off for a clean run. Seeding at Bronze, rather
# than faking a rejection in Silver, keeps Silver's rule honest: it rejects what is actually
# malformed, and the row is auditable back to Bronze like any other.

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

if seed_reject:
    source_records = list(source_records) + [SEEDED_REJECT]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Write Bronze
# `overwrite` is deliberate here. Bronze is a full reload of a closed window, so a retry
# reproduces the same table rather than appending a second copy. The medallion's incremental
# path is in Silver, where it belongs.

# CELL ********************

schema = StructType([StructField(field, StringType(), True) for field in fields])
ingested_at = datetime.now(timezone.utc)

bronze_df = (
    spark.createDataFrame(
        [normalize_record(record) for record in source_records],
        schema=schema,
    )
    .withColumn("source_system", F.lit("openFDA Drug Enforcement API"))
    .withColumn("source_mode", F.lit(source_mode))
    .withColumn("source_query", F.lit(SEARCH_QUERY))
    .withColumn("ingested_at_utc", F.lit(ingested_at))
)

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
    source_error=source_error,
    max_records=MAX_RECORDS,
    seed_reject=seed_reject,
    ingested_at_utc=ingested_at.isoformat(),
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

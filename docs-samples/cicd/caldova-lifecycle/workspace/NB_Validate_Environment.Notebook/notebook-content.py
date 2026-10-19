# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# MARKDOWN ********************

# # NB_Validate_Environment
# One notebook, one probe, two assertions. Reduces any medallion environment to a
# **fingerprint**: a structural and content signature independent of item IDs, item names,
# physical layout, and the code that produced it.
# | Mode | Assertion |
# |---|---|
# | `gate` | fingerprint(env) satisfies declared expectations. Pre-demo readiness |
# | `compare` | fingerprint(candidate) == fingerprint(baseline). Do both environments match? |
# **Three outcomes, never ambiguous:** `PASS`, `MISMATCH` (the validation notebook worked and found a real
# difference), `ERROR` (it could not judge). The full report is always produced before
# any failure is raised. Never abort on the first failed check.
# **Self-contained on purpose.** No `%run`, no Variable Library dependency in `compare` mode.
# This is the one item that must work when other items are broken.

# PARAMETERS CELL ********************

# Mode: "gate" or "compare".
MODE = "gate"

# gate mode: resolve by name through notebookutils. Never by hardcoded ID.
GATE_CONTRACT = {
    "roles": {
        "bronze.raw": {
            "item_name": "Caldova_Bronze", "item_type": "Lakehouse",
            "schema": "dbo", "table": "drug_enforcement_raw",
        },
        "silver.valid": {
            "item_name": "Caldova_Silver", "item_type": "Lakehouse",
            "schema": "dbo", "table": "drug_recalls",
        },
        "silver.rejected": {
            "item_name": "Caldova_Silver", "item_type": "Lakehouse",
            "schema": "dbo", "table": "drug_recalls_rejected",
        },
        "gold.summary": {
            "item_name": "Caldova_Gold", "item_type": "Warehouse",
            "schema": "dbo", "table": "monthly_recall_summary",
        },
    },
    "expect_min_rows": {
        "bronze.raw": 1, "silver.valid": 1, "gold.summary": 1,
        # NB_Bronze_Ingest deliberately seeds a malformed record so this table is
        # non-empty. The reject ratio check below also bounds it from above.
        "silver.rejected": 1,
    },
    "key_columns": {
        "bronze.raw": ["recall_number"],
        "silver.valid": ["recall_number"],
        "gold.summary": ["month_start", "classification", "reason_category"],
    },
    # Roles whose business key must additionally be UNIQUE. Deliberately not every role:
    # bronze.raw legitimately holds several revisions of the same recall_number, which is
    # exactly what NB_Silver_Transform's latest-record window deduplicates. Asserting
    # uniqueness there would fail a correct pipeline, so the contract states where
    # uniqueness is actually promised: after dedup, and on an aggregate's group-by key.
    "unique_key_roles": ["silver.valid", "gold.summary"],
    # A role with no declared key silently skips every key check, which is the same
    # vacuous PASS as a key column that does not exist. Exemption must therefore be
    # stated, not inferred from an omission. silver.rejected is exempt because a rejected
    # row may be rejected precisely FOR having no usable key.
    "key_exempt_roles": ["silver.rejected"],
    # Roles where a null business key is a defect. bronze.raw is deliberately absent:
    # it is the raw landing zone, pre-validation by definition, and NB_Bronze_Ingest
    # seeds a malformed record there on purpose so the Silver quality branch has
    # something to reject. Asserting key integrity on it is a category error, and it is
    # only visible now because missing values are kept as NULL instead of "".
    #
    # Bronze's null keys are not ignored though: they are reconciled against the reject
    # table below. A keyless Bronze row that does NOT appear as a rejected row means the
    # pipeline dropped it silently, which is the failure worth catching here.
    "null_keys_must_be_zero": ["silver.valid", "gold.summary"],
    "max_rejected_ratio": 0.20,
}

# Cross-layer derivability. Gold is an aggregate OF Silver, so it must be recomputable from
# Silver at read time.
#
# Every other check in this notebook is per-table: row count, null keys, reject ratio. That
# is exactly how a stale Gold passed twice. The pipeline's T-SQL Script activity read the
# Silver staging table through the SQL analytics endpoint, whose refresh after a Spark write
# is asynchronous, so it published the PREVIOUS run's aggregate: silver 50 rows -> gold 98
# groups, then 31 on an otherwise identical rerun. Both runs were green, and this notebook
# said PASS both times, because 98 groups and 31 groups are each individually well-formed.
#
# This check recomputes the aggregate from Silver and asserts equality with what Gold holds.
# It is a deliberate reimplementation of NB_Gold_Publish's aggregation rather than a shared
# import: a validator that calls the code under test can only prove that code ran, not that it
# was right.
DERIVABILITY = {
    "source_role": "silver.valid",
    "target_role": "gold.summary",
    "month_column": "month_start",
    "month_from": "report_date",
    "group_by": ["month_start", "classification", "reason_category"],
    # output column -> (aggregation kind, source column)
    "measures": {
        "recall_count": ("count_distinct", "recall_number"),
        "affected_firm_count": ("count_distinct", "recalling_firm"),
        "ongoing_recall_count": ("sum_bool", "is_ongoing"),
        "latest_report_date": ("max", "report_date"),
    },
}

# compare mode: manifest only. Convention and discovery are deliberately absent, because
# discovery could bind to the curated tables and report a perfect match having never read
# the candidate. Both sides must be declared, with explicit workspace_id and item_id.
COMPARE_CONTRACT = {
    "baseline_fingerprints": {},   # role -> committed fingerprint dict (authoritative)
    "candidate_manifest": {"side": "candidate", "roles": {}},
    "live_baseline_manifest": None,  # optional, diagnostic only, never the pass criterion
    "input_contract": {
        "canon_version": "1",
        "input_snapshot_hash": None,
        "source_window": None,
        "expected_input_mode": "openfda_live",
    },
    "key_columns": {},
    "provenance": {"enabled": True, "expected_item_types": ["Lakehouse", "Lakehouse", "Warehouse"]},
}

# Columns that cannot be equal across two runs. Declared here, never discovered on stage.
EXCLUDED_COLUMNS = ["ingested_at_utc", "source_mode", "run_id"]

# Canonicalization contract version. A mismatch is an ERROR, not a MISMATCH.
CANON_VERSION = "1"

# Where to persist the full report, as a OneLake abfss path. Fabric does not expose
# notebook stdout to the jobs API, and the ERROR and MISMATCH paths raise instead of
# calling notebook.exit, so printing alone makes the report unreachable to any caller
# on exactly the two outcomes that matter. When set, the report is written here before
# anything is raised, which keeps the run red while still delivering the diagnostics.
REPORT_SINK = None

# Per-column overrides for the canonicalization contract.
DECIMAL_SCALE = {}          # column -> scale. Floats REQUIRE an entry here or it is an ERROR.
TIMESTAMP_PRECISION = "second"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Canonicalization core, contract version 1.
#
# Hashes computed in Spark must equal hashes computed over Warehouse data. That does not
# happen by accident, so every encoding decision below is explicit and versioned.

import hashlib
import json
import requests
import unicodedata
from datetime import datetime, timezone

from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType, ByteType, DateType, DecimalType, DoubleType, FloatType,
    IntegerType, LongType, ShortType, StringType, TimestampType,
)

# Render timestamps deterministically regardless of the cluster's session zone. Without this,
# date_format renders in local time and two environments disagree for reasons unrelated to data.
spark.conf.set("spark.sql.session.timeZone", "UTC")

_NULL_SENTINEL = None  # emitted as JSON null, deliberately distinct from the empty string

# Canonical type tokens. Spark boolean/string/timestamp and Warehouse bit/varchar/datetime2
# must normalize to the same token or two correct environments look different.
_CANON_TYPES = {
    BooleanType: "bool",
    ByteType: "int", ShortType: "int", IntegerType: "int", LongType: "int",
    StringType: "string",
    DateType: "date",
    TimestampType: "timestamp",
}


@F.udf(returnType=StringType())
def _nfc(value):
    """Unicode NFC. Compared as binary afterwards, so this is the only normalization applied."""
    if value is None:
        return None
    return unicodedata.normalize("NFC", value)


def canonical_type(spark_type, column_name):
    """Map a Spark type to a canonical token, or raise for types the contract forbids."""
    for cls, token in _CANON_TYPES.items():
        if isinstance(spark_type, cls):
            return token
    if isinstance(spark_type, DecimalType):
        return f"decimal({spark_type.scale})"
    if isinstance(spark_type, (FloatType, DoubleType)):
        # Floats are not permitted in the hash. Two engines will not agree on their text form.
        if column_name not in DECIMAL_SCALE:
            raise ValueError(
                f"column '{column_name}' is floating point and has no DECIMAL_SCALE entry. "
                "Declare a quantization scale; the contract forbids hashing raw floats."
            )
        return f"decimal({DECIMAL_SCALE[column_name]})"
    raise ValueError(f"column '{column_name}' has unsupported type {spark_type} for canon v1")


def canonical_value(column_name, spark_type):
    """A Column expression rendering one field to its canonical string form.

    Nulls survive as nulls all the way into the JSON, which is what keeps a null distinct
    from an empty string.
    """
    col = F.col(f"`{column_name}`")
    if isinstance(spark_type, StringType):
        return _nfc(col)
    if isinstance(spark_type, BooleanType):
        return F.when(col.isNull(), F.lit(None)).otherwise(
            F.when(col, F.lit("true")).otherwise(F.lit("false"))
        )
    if isinstance(spark_type, DateType):
        return F.date_format(col, "yyyy-MM-dd")
    if isinstance(spark_type, TimestampType):
        fmt = ("yyyy-MM-dd'T'HH:mm:ss'Z'" if TIMESTAMP_PRECISION == "second"
               else "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'")
        return F.date_format(col, fmt)
    if isinstance(spark_type, DecimalType):
        return col.cast(DecimalType(38, spark_type.scale)).cast(StringType())
    if isinstance(spark_type, (FloatType, DoubleType)):
        return col.cast(DecimalType(38, DECIMAL_SCALE[column_name])).cast(StringType())
    if isinstance(spark_type, (ByteType, ShortType, IntegerType, LongType)):
        return col.cast(StringType())
    raise ValueError(f"column '{column_name}' has unsupported type {spark_type} for canon v1")


def canonical_row_expr(df, column_map):
    """Canonical JSON per row: keys sorted by SEMANTIC name, explicit field boundaries.

    Never concat_ws. It skips nulls and collides on delimiters, so two different rows can
    produce the same string, which would silently weaken the whole validation.
    """
    types = {f.name: f.dataType for f in df.schema.fields}
    fields = []
    for semantic in sorted(column_map):
        physical = column_map[semantic]
        fields.append(canonical_value(physical, types[physical]).alias(semantic))
    # ignoreNullFields=false is load-bearing: the default drops null keys entirely, which
    # would make {"a": null, "b": 1} and {"b": 1} hash identically.
    return F.to_json(F.struct(*fields), {"ignoreNullFields": "false"})


def row_multiset_hash(df, column_map):
    """sha256 over the SORTED full-row hashes.

    Sorting the multiset preserves duplicates, so a duplicated row changes the fingerprint.
    Streamed with toLocalIterator rather than collect_list, which would pull every row into
    the driver as a single array.
    """
    canon = canonical_row_expr(df, column_map)
    hashed = df.select(F.sha2(canon, 256).alias("h"))
    digest = hashlib.sha256()
    for row in hashed.orderBy("h").toLocalIterator():
        digest.update(row["h"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Role binding and reads.
#
# gate mode resolves by name through notebookutils. compare mode uses the manifest only.
# Neither mode enumerates the Lakehouses through the list-tables REST API: both are
# schema-enabled and that API returns UnsupportedOperationForSchemasEnabledLakehouse.

context = notebookutils.runtime.context
WORKSPACE_ID = context.get("currentWorkspaceId")

REPORT = {
    "mode": MODE,
    "canon_version": CANON_VERSION,
    "workspace_id": WORKSPACE_ID,
    "started_utc": datetime.now(timezone.utc).isoformat(),
    "checks": [],
    "fingerprints": {},
    "warnings": [],
}

_ONELAKE_HOST = {"value": None}


def record(group, name, passed, detail, severity="MISMATCH"):
    """Append a check result. Never raises: the full report is always produced first."""
    REPORT["checks"].append({
        "group": group, "check": name,
        "status": "PASS" if passed else severity,
        "detail": detail,
    })
    return passed


def _onelake_base():
    """The OneLake endpoint for this session.

    Read from the session, never hardcoded and never derived from a contract. The endpoint
    differs between the public cloud and sovereign clouds.
    """
    if not _ONELAKE_HOST["value"]:
        endpoint = notebookutils.conf.get("trident.onelake.endpoint")
        if not endpoint:
            raise RuntimeError(
                "trident.onelake.endpoint is not set on this session, so OneLake paths "
                "cannot be built. This is an environment failure, not a data difference."
            )
        _ONELAKE_HOST["value"] = endpoint.replace("https://", "").rstrip("/")
    return _ONELAKE_HOST["value"]


def table_path(workspace_id, item_id, schema, table):
    """OneLake Delta path for a table.

    Warehouse tables are ordinary Delta tables in OneLake, so a Warehouse and a
    schema-enabled Lakehouse read exactly the same way. Both are Tables/<schema>/<table>.
    A non-schema-enabled Lakehouse would be Tables/<table>, with no schema segment, so a
    helper written for one shape breaks on the other.
    """
    return (f"abfss://{workspace_id}@{_onelake_base()}/"
            f"{item_id}/Tables/{schema}/{table}")


def resolve_gate_role(role, spec):
    """gate mode only. Resolve workspace items by display name."""
    if spec["item_type"] == "Lakehouse":
        item_id = notebookutils.lakehouse.get(spec["item_name"])["id"]
        workspace_id = WORKSPACE_ID
    elif spec["item_type"] == "Warehouse":
        api_host = spark.conf.get("spark.trident.pbiHost", "api.fabric.microsoft.com")
        token = notebookutils.credentials.getToken("https://api.fabric.microsoft.com")
        response = requests.get(
            f"https://{api_host}/v1/workspaces/{WORKSPACE_ID}/items",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
        response.raise_for_status()
        matches = [
            item for item in response.json()["value"]
            if item["displayName"] == spec["item_name"]
            and item["type"] == "Warehouse"
        ]
        if len(matches) != 1:
            raise LookupError(
                f"role '{role}': expected one Warehouse named "
                f"'{spec['item_name']}', found {len(matches)}"
            )
        item_id = matches[0]["id"]
        workspace_id = WORKSPACE_ID
    else:
        raise LookupError(
            f"role '{role}': {spec['item_type']} '{spec['item_name']}' cannot be resolved. "
            "The validation notebook supports Lakehouse and Warehouse roles."
        )
    return {"workspace_id": workspace_id, "item_id": item_id,
            "schema": spec["schema"], "table": spec["table"]}


def read_role_full(binding):
    """Read a bound role as a DataFrame with EVERY column, excluded ones included.

    Provenance columns like source_mode live in EXCLUDED_COLUMNS because they must not
    influence the content hash. They still have to be READABLE, otherwise a contract that
    talks about them can never be enforced.
    """
    return spark.read.format("delta").load(
        table_path(binding["workspace_id"], binding["item_id"],
                   binding["schema"], binding["table"])
    )

def read_role(binding):
    """Read a bound role as a DataFrame, excluding declared nondeterministic columns."""
    df = read_role_full(binding)
    keep = [c for c in df.columns if c not in EXCLUDED_COLUMNS]
    return df.select(*[F.col(f"`{c}`") for c in keep])

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# The probe. Everything else in this notebook is built on this one function.

def fingerprint(role, binding, key_columns):
    """Reduce one bound table to its fingerprint.

    row_multiset_hash is the equivalence assertion. row_count and measure_totals exist so a
    human can see HOW two environments differ, and are never the pass criterion.
    """
    df = read_role(binding)
    # Provenance is read from the UNPROJECTED table. read_role strips EXCLUDED_COLUMNS so
    # they cannot bias the hash, and source_mode is one of them, so asking the projected
    # frame for it always answered "absent" and silently disabled the input contract.
    full_columns = set(read_role_full(binding).columns)
    schema_types = {f.name: f.dataType for f in df.schema.fields}

    columns = sorted((name, canonical_type(t, name)) for name, t in schema_types.items())
    column_map = {name: name for name in schema_types}   # identity unless the manifest remaps

    # Null business keys are rejected BEFORE hashing, and reported with the offending rows.
    # A null key is not a content difference, it is a broken table.
    #
    # A declared key column that does not exist used to be dropped from `present`, and when
    # every declared key was missing the check ran over nothing and reported zero null keys.
    # That is the vacuous PASS this notebook exists to prevent: "I checked and it was fine"
    # and "I could not check" produced the same output. A missing declared key is now an
    # ERROR, because the contract and the table disagree.
    null_key_rows = 0
    blank_key_rows = 0
    duplicate_key_rows = 0
    if key_columns:
        missing = [k for k in key_columns if k not in schema_types]
        if missing:
            raise ValueError(
                f"role '{role}' declares key column(s) {missing} that do not exist in the "
                f"table (columns present: {sorted(schema_types)}). The key check cannot be "
                "performed, so this is an ERROR rather than a pass."
            )
        cond = F.col(f"`{key_columns[0]}`").isNull()
        for k in key_columns[1:]:
            cond = cond | F.col(f"`{k}`").isNull()
        null_key_rows = df.filter(cond).count()

        # A key that is present but empty or whitespace is as broken as a null one, and is
        # the exact shape the Bronze normalizer used to produce before missing values were
        # kept as NULL. isNull() alone would not have caught it.
        blank_cond = None
        for k in key_columns:
            if isinstance(schema_types[k], StringType):
                c = (F.col(f"`{k}`").isNotNull()) & (F.length(F.trim(F.col(f"`{k}`"))) == 0)
                blank_cond = c if blank_cond is None else (blank_cond | c)
        if blank_cond is not None:
            blank_key_rows = df.filter(blank_cond).count()

        # A business key that is not unique means the table cannot be merged into or joined
        # on as declared. Counting rows, not keys, so the number reads as "rows involved in
        # a duplicate key".
        distinct_keys = df.select(*[F.col(f"`{k}`") for k in key_columns]).distinct().count()
        duplicate_key_rows = df.count() - distinct_keys

    row_count = df.count()

    # Diagnostic only. Never a pass criterion.
    totals = {}
    for name, t in schema_types.items():
        if isinstance(t, (ByteType, ShortType, IntegerType, LongType)):
            totals[name] = df.agg(F.sum(F.col(f"`{name}`")).alias("s")).collect()[0]["s"]

    return {
        "canon_version": CANON_VERSION,
        "role": role,
        "bound_to": binding,
        "row_count": row_count,
        "columns": [list(c) for c in columns],
        "row_multiset_hash": row_multiset_hash(df, column_map),
        "excluded_columns": list(EXCLUDED_COLUMNS),
        "measure_totals": totals,
        "null_key_rows": null_key_rows,
        "blank_key_rows": blank_key_rows,
        "duplicate_key_rows": duplicate_key_rows,
        # Provenance carried ON the fingerprint so the input contract can actually be
        # enforced later. NB_Bronze_Ingest stamps source_mode on every row precisely so a
        # run is never ambiguous about whether it served live data or the frozen snapshot,
        # but nothing downstream read it. Absent on tables that do not carry the column.
        "source_modes": (
            sorted(r["source_mode"] for r in
                   read_role_full(binding).select("source_mode").distinct().collect()
                   if r["source_mode"] is not None)
            if "source_mode" in full_columns else None
        ),
    }

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Check groups. Every group collects results; none of them raise.

def run_gate():
    contract = GATE_CONTRACT

    # Fail the contract itself before checking any data. A role that is neither keyed nor
    # explicitly key-exempt would run every key check over an empty column list and report
    # a clean result, which is indistinguishable from having checked.
    unkeyed = [r for r in contract["roles"]
               if not contract["key_columns"].get(r)
               and r not in contract.get("key_exempt_roles", [])]
    if unkeyed:
        record("Contract", "every role declares a key or is explicitly exempt", False,
               {"roles_missing_key_declaration": unkeyed}, severity="ERROR")

    bindings = {}
    for role, spec in contract["roles"].items():
        try:
            bindings[role] = resolve_gate_role(role, spec)
            record("Binding", f"resolve {role}", True, bindings[role])
        except Exception as exc:
            record("Binding", f"resolve {role}", False, str(exc), severity="ERROR")

    for role, binding in bindings.items():
        try:
            fp = fingerprint(role, binding, contract["key_columns"].get(role, []))
            REPORT["fingerprints"][role] = fp
        except Exception as exc:
            record("Structure", f"probe {role}", False, str(exc), severity="ERROR")
            continue

        # A table that resolves is not a table that has data. Two of three Warehouses
        # checked during the read-path prototype had a schema and zero rows.
        floor = contract["expect_min_rows"].get(role)
        if floor is not None:
            record("Volume", f"{role} row_count >= {floor}", fp["row_count"] >= floor,
                   {"row_count": fp["row_count"], "min": floor})

        if role in contract["null_keys_must_be_zero"]:
            record("Quality", f"{role} has no null business keys",
                   fp["null_key_rows"] == 0, {"null_key_rows": fp["null_key_rows"]})
            record("Quality", f"{role} has no blank business keys",
                   fp["blank_key_rows"] == 0, {"blank_key_rows": fp["blank_key_rows"]})
        if role in contract.get("unique_key_roles", []):
            record("Quality", f"{role} business key is unique",
                   fp["duplicate_key_rows"] == 0,
                   {"duplicate_key_rows": fp["duplicate_key_rows"],
                    "key_columns": contract["key_columns"].get(role, [])})

    # Rejection ratio is computed against pre-deduplication input, not deduplicated Silver.
    bronze = REPORT["fingerprints"].get("bronze.raw")
    rejected = REPORT["fingerprints"].get("silver.rejected")

    if bronze:
        # Provenance must be physically present on Bronze, not merely declared. Without it
        # a baseline captured from the frozen snapshot compares clean against a live
        # candidate, which is the failure this notebook exists to prevent.
        record("Provenance", "bronze.raw carries source_mode",
               bool(bronze.get("source_modes")),
               {"source_modes": bronze.get("source_modes")})

    if bronze and rejected and bronze["row_count"]:
        ratio = rejected["row_count"] / bronze["row_count"]
        record("Quality", "rejected ratio within tolerance",
               ratio <= contract["max_rejected_ratio"],
               {"ratio": round(ratio, 4), "max": contract["max_rejected_ratio"]})

        # Reconciliation, not an integrity assertion. Bronze is allowed to contain rows
        # with no business key; it is not allowed to lose them. Every keyless Bronze row
        # must be accounted for in the reject table, otherwise the pipeline discarded
        # data while reporting success, which is the one outcome a demo about trustworthy
        # pipelines cannot survive.
        record("Reconciliation", "keyless bronze rows are accounted for as rejects",
               bronze["null_key_rows"] + bronze["blank_key_rows"] <= rejected["row_count"],
               {"bronze_null_keys": bronze["null_key_rows"],
                "bronze_blank_keys": bronze["blank_key_rows"],
                "rejected_rows": rejected["row_count"],
                "note": "a keyless bronze row that is not rejected was silently dropped"})

    run_derivability(bindings)


def run_derivability(bindings):
    """Assert Gold is recomputable from Silver. See the DERIVABILITY comment for why."""
    spec = DERIVABILITY
    src, tgt = spec["source_role"], spec["target_role"]
    label = f"{tgt} is derivable from {src}"

    missing = [r for r in (src, tgt) if r not in bindings]
    if missing:
        record("Derivability", label, False,
               {"unbound_roles": missing,
                "note": "cannot prove derivability while a role failed to bind"},
               severity="ERROR")
        return

    try:
        silver = read_role(bindings[src])
        gold = read_role(bindings[tgt])

        aggregations = []
        for out_name, (kind, source_column) in spec["measures"].items():
            column = F.col(f"`{source_column}`")
            if kind == "count_distinct":
                aggregations.append(F.countDistinct(column).alias(out_name))
            elif kind == "sum_bool":
                aggregations.append(F.sum(column.cast("long")).alias(out_name))
            elif kind == "max":
                aggregations.append(F.max(column).alias(out_name))
            else:
                raise ValueError(f"unknown measure kind {kind!r} for '{out_name}'")

        expected = (
            silver
            .withColumn(spec["month_column"], F.trunc(spec["month_from"], "month"))
            .groupBy(*spec["group_by"])
            .agg(*aggregations)
        )

        columns = list(spec["group_by"]) + list(spec["measures"])
        absent = [c for c in columns if c not in gold.columns]
        if absent:
            record("Derivability", label, False,
                   {"missing_columns_in_target": absent},
                   severity="ERROR")
            return

        column_map = {name: name for name in columns}
        # Compared on the declared columns only, so a Gold-side audit column cannot fail a
        # check about the aggregate's content.
        expected_hash = row_multiset_hash(expected.select(*columns), column_map)
        actual_hash = row_multiset_hash(gold.select(*columns), column_map)

        detail = {
            "expected_row_count": expected.count(),
            "actual_row_count": gold.count(),
            "expected_hash": expected_hash,
            "actual_hash": actual_hash,
            "compared_columns": columns,
        }

        if expected_hash != actual_hash:
            # A hash inequality on its own is unreadable on stage. Name up to five group keys
            # that differ, which is enough to tell "Gold is stale" from "the maths changed".
            keys = list(spec["group_by"])
            only_expected = expected.select(*keys).subtract(gold.select(*keys))
            only_actual = gold.select(*keys).subtract(expected.select(*keys))
            detail["group_keys_only_in_expected"] = [
                r.asDict() for r in only_expected.limit(5).collect()
            ]
            detail["group_keys_only_in_actual"] = [
                r.asDict() for r in only_actual.limit(5).collect()
            ]
            detail["note"] = (
                "Gold does not match an aggregate recomputed from Silver. If the group keys "
                "match but the measures differ, Gold is stale or the aggregation changed; if "
                "the keys differ, Gold was built from different Silver rows."
            )

        record("Derivability", label, expected_hash == actual_hash, detail)
    except Exception as exc:
        record("Derivability", label, False, str(exc), severity="ERROR")


def run_compare():
    contract = COMPARE_CONTRACT
    baselines = contract["baseline_fingerprints"]
    manifest = contract["candidate_manifest"]

    # Input contract first. Comparing a Dev Q4 baseline to a Test H2 candidate is an
    # input-contract violation, not a data mismatch, and must not read as "Copilot got it wrong".
    ic = contract["input_contract"]
    if not record("Input contract", "canon_version matches",
                  ic.get("canon_version") == CANON_VERSION,
                  {"baseline": ic.get("canon_version"), "notebook": CANON_VERSION},
                  severity="ERROR"):
        return

    if not baselines:
        record("Input contract", "baseline fingerprints present", False,
               "COMPARE_CONTRACT.baseline_fingerprints is empty; nothing to assert against",
               severity="ERROR")
        return

    # The rest of the declared input contract was carried but never enforced, so a baseline
    # captured from the frozen snapshot compared clean against a live candidate and read as
    # "identical". Only canon_version was ever checked.
    #
    # expected_input_mode is asserted against the source_mode stamped on the Bronze rows
    # themselves, not against a self-declared field, so a baseline cannot simply claim to
    # have been live. source_window and input_snapshot_hash have no such physical anchor
    # yet; they are recorded as unenforceable rather than silently skipped, because a
    # contract field that looks enforced and is not is the failure this notebook is about.
    expected_mode = ic.get("expected_input_mode")
    if expected_mode is not None:
        observed = set()
        unanchored = []
        for role, fp in baselines.items():
            modes = fp.get("source_modes")
            if modes is None:
                unanchored.append(role)
            else:
                observed.update(modes)
        if not observed:
            record("Input contract", "input mode matches", False,
                   {"expected": expected_mode,
                    "roles_without_source_mode": sorted(unanchored),
                    "message": "no baseline fingerprint carries source_mode, so the "
                               "declared input mode cannot be verified"},
                   severity="ERROR")
            return
        if not record("Input contract", "input mode matches",
                      observed == {expected_mode},
                      {"expected": expected_mode, "observed": sorted(observed)},
                      severity="ERROR"):
            return

    for field in ("source_window", "input_snapshot_hash"):
        if ic.get(field) is not None:
            record("Input contract", f"{field} is enforceable", False,
                   {"declared": ic[field],
                    "message": f"{field} is declared in the input contract but nothing "
                               "in the fingerprint records it, so it cannot be asserted. "
                               "Set it to None or stamp it onto the data."},
                   severity="ERROR")
            return

    # Declared and previously never read. An item-type mismatch means the two sides are not
    # the same kind of artifact, which invalidates the comparison before any row is read.
    prov = contract.get("provenance", {})
    if prov.get("enabled") and prov.get("expected_item_types"):
        expected_types = sorted(prov["expected_item_types"])
        actual_types = sorted(
            str(r.get("item_type")) for r in manifest.get("roles", {}).values()
        )
        if not record("Provenance", "candidate item types match the declared contract",
                      expected_types == actual_types,
                      {"expected": expected_types, "actual": actual_types},
                      severity="ERROR"):
            return

    # "You are comparing the reference to itself" is the failure mode that makes the whole
    # validation notebook worthless, so it is checked explicitly rather than assumed away.
    baseline_ids = {fp.get("bound_to", {}).get("item_id") for fp in baselines.values()}
    candidate_ids = {r.get("item_id") for r in manifest.get("roles", {}).values()}
    overlap = {i for i in (baseline_ids & candidate_ids) if i}
    if not record("Binding", "candidate and baseline item IDs do not overlap",
                  not overlap,
                  {"overlapping_item_ids": sorted(overlap),
                   "message": "you are comparing the reference to itself"},
                  severity="ERROR"):
        return

    # A truncated baseline used to pass: the loop below iterates the baseline's roles, so a
    # baseline holding one role compared that one role and reported a clean run. The set of
    # roles is therefore pinned to the gate contract, which is the authoritative list of
    # what this demo consists of.
    required_roles = set(GATE_CONTRACT["roles"])
    missing_roles = sorted(required_roles - set(baselines))
    if not record("Input contract", "baseline covers every required role",
                  not missing_roles,
                  {"required": sorted(required_roles),
                   "missing_from_baseline": missing_roles},
                  severity="ERROR"):
        return

    for role, expected in baselines.items():
        spec = manifest.get("roles", {}).get(role)
        if not record("Binding", f"candidate declares {role}", spec is not None,
                      "every role must resolve; a missing binding is an ERROR, "
                      "never a skipped check", severity="ERROR"):
            continue

        binding = {"workspace_id": spec["workspace_id"], "item_id": spec["item_id"],
                   "schema": spec.get("schema", "dbo"), "table": spec["table"]}
        try:
            df = read_role(binding)
            column_map = spec.get("column_map") or {c: c for c in df.columns}
            types = {f.name: f.dataType for f in df.schema.fields}
            cols = sorted((s, canonical_type(types[p], p)) for s, p in column_map.items())
            fp = {
                "canon_version": CANON_VERSION, "role": role, "bound_to": binding,
                "row_count": df.count(), "columns": [list(c) for c in cols],
                "row_multiset_hash": row_multiset_hash(df, column_map),
                "excluded_columns": list(EXCLUDED_COLUMNS), "measure_totals": {},
            }
            REPORT["fingerprints"][role] = fp
        except Exception as exc:
            record("Structure", f"probe candidate {role}", False, str(exc), severity="ERROR")
            continue

        record("Structure", f"{role} columns match",
               fp["columns"] == expected.get("columns"),
               {"candidate": fp["columns"], "baseline": expected.get("columns")})

        # THE assertion. row_count is reported alongside purely so a human can see how far off
        # a mismatch is; it is never what decides the verdict.
        record("Equivalence", f"{role} row_multiset_hash matches baseline",
               fp["row_multiset_hash"] == expected.get("row_multiset_hash"),
               {"candidate_hash": fp["row_multiset_hash"],
                "baseline_hash": expected.get("row_multiset_hash"),
                "candidate_rows": fp["row_count"],
                "baseline_rows": expected.get("row_count")})

    # Provenance reports separately and never gates the content verdict. The fingerprint is
    # deliberately independent of code and layout, so a shortcut or a view over the curated
    # output would pass it. Output equality is not proof that Copilot built a medallion.
    if contract.get("provenance", {}).get("enabled"):
        REPORT["provenance"] = {
            "candidate_item_ids": sorted(i for i in candidate_ids if i),
            "distinct_from_baseline": not overlap,
            "note": "reported separately; does not gate the content verdict",
        }

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Report, then the outcome. The report is always produced before anything is raised.

try:
    if MODE == "gate":
        run_gate()
    elif MODE == "compare":
        run_compare()
    else:
        record("Binding", "mode is valid", False,
               f"MODE must be 'gate' or 'compare', got {MODE!r}", severity="ERROR")
except Exception as exc:
    record("Binding", "validation completed", False,
           f"unhandled failure: {exc}", severity="ERROR")

errors = [c for c in REPORT["checks"] if c["status"] == "ERROR"]
mismatches = [c for c in REPORT["checks"] if c["status"] == "MISMATCH"]

# ERROR outranks MISMATCH. Distinguishing them is what stops the stage failure mode where a
# binding problem is read by the room as "Copilot got it wrong".
REPORT["outcome"] = "ERROR" if errors else ("MISMATCH" if mismatches else "PASS")
REPORT["summary"] = {
    "total": len(REPORT["checks"]),
    "passed": len([c for c in REPORT["checks"] if c["status"] == "PASS"]),
    "mismatches": len(mismatches),
    "errors": len(errors),
}

print(json.dumps(REPORT, indent=2, default=str))


def emit_report():
    """Persist the report before any raise. Never let a sink failure hide the outcome.

    A sink failure used to be printed and otherwise ignored, so a run whose report never
    reached OneLake still exited PASS. The verdict was then unreviewable: the only
    surviving evidence was console output in a session that is about to end. The outcome
    is not downgraded (the data really was checked), but the failure is recorded in the
    report and re-raised after the verdict is rendered, so it cannot pass unnoticed.
    """
    if not REPORT_SINK:
        return None
    try:
        notebookutils.fs.put(REPORT_SINK, json.dumps(REPORT, default=str), True)
        return None
    except Exception as exc:
        message = f"could not write REPORT_SINK {REPORT_SINK}: {exc}"
        print(message)
        REPORT["sink_error"] = message
        return message


sink_error = emit_report()

if REPORT["outcome"] == "ERROR":
    raise RuntimeError(
        f"VALIDATION ERROR: could not judge this environment. {len(errors)} blocking failure(s). "
        "This is an infrastructure, binding, or contract failure, NOT a data difference."
    )
if REPORT["outcome"] == "MISMATCH":
    raise AssertionError(
        f"MISMATCH: validation worked and found {len(mismatches)} real difference(s). "
        "See the report above for which checks failed."
    )
if sink_error:
    raise RuntimeError(
        f"Validation itself PASSED, but the report could not be persisted, so there is no "
        f"durable evidence of that verdict. {sink_error}"
    )

notebookutils.notebook.exit(json.dumps(REPORT, default=str))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

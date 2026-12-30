#!/usr/bin/env python3
"""Test the Caldova transformations on fictional data in local Spark.

Run `python scripts/check-data.py` with Python 3.11, Java 17 and the packages
in requirements-data.txt. It checks both reporting windows against the
reviewed solution tests. Before correcting Gold, add `--enhanced` to require
that recalls aged exactly 90 days count. No Fabric jobs or storage are used.
"""

import argparse
import ast
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.window import Window


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "workspace"
LIBRARY = WORKSPACE / "VL_Caldova.VariableLibrary"
AS_OF = "2024-12-31"
OCTOBER = "2024-10-01"
NOVEMBER = "2024-11-01"
END = "2025-01-01"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def run_cells(notebook, *assignments, **inputs):
    """Run only the parameters and named transformation cells from the trusted checkout."""
    path = WORKSPACE / f"NB_{notebook}.Notebook" / "notebook-content.py"
    cells = re.findall(
        r"^# (PARAMETERS CELL|CELL) \*+\n(.*?)^# METADATA \*+",
        path.read_text(encoding="utf-8"),
        flags=re.MULTILINE | re.DOTALL,
    )
    (parameters,) = [code for kind, code in cells if kind == "PARAMETERS CELL"]
    scope = {"F": F, "Window": Window}
    exec(compile(parameters, str(path), "exec"), scope)
    scope.update(inputs)
    for name in assignments:
        matches = [code for kind, code in cells if kind == "CELL" and f"\n{name} = " in code]
        check(f"{notebook} cell defining {name}", len(matches), 1)
        exec(compile(matches[0], str(path), "exec"), scope)
    return scope


def check_settings(expected):
    check("source mode", expected["sourceMode"], "synthetic")
    check("as of date", expected["asOfDate"], AS_OF)
    check("exclusive end", expected["windowEndExclusive"], END)
    windows = [(w["windowStart"], w["valueSets"]) for w in expected["windows"]]
    check("value sets", windows, [(OCTOBER, ["Default", "dev"]), (NOVEMBER, ["test", "prod"])])

    variables = read_json(LIBRARY / "variables.json")["variables"]
    defaults = {v["name"]: v["value"] for v in variables}
    settings = read_json(LIBRARY / "settings.json")
    check("library value sets", sorted(settings["valueSetsOrder"]), ["dev", "prod", "test"])
    pipeline = read_json(WORKSPACE / "PL_Orchestrate_Recall_Medallion.DataPipeline"
                         / "pipeline-content.json")["properties"]
    check("pipeline as of date", pipeline["parameters"]["as_of_date"]["defaultValue"], AS_OF)
    bronze_id = read_json(WORKSPACE / "NB_Bronze_Ingest.Notebook" / ".platform")["config"]["logicalId"]
    (bronze_params,) = [
        a["typeProperties"]["parameters"] for a in pipeline["activities"]
        if a["typeProperties"].get("notebookId") == bronze_id
    ]
    standalone = run_cells("Bronze_Ingest")
    check("standalone as of date", standalone["as_of_date"], AS_OF)
    bindings = {"window_start": "ingest_window_start", "window_end": "ingest_window_end",
                "max_records": "max_records"}
    for param, variable in bindings.items():
        check(f"standalone {param}", standalone[param], defaults[variable])
        key = f"VL_Caldova_{variable}"
        binding = pipeline["libraryVariables"][key]
        check(key, (binding["libraryName"], binding["variableName"]), ("VL_Caldova", variable))
        check(f"pipeline {param}", bronze_params[param]["value"],
              {"type": "Expression", "value": f"@pipeline().libraryVariables.{key}"})

    inputs = {}
    for start, names in windows:
        for name in names:
            values = defaults.copy()
            if name != "Default":
                value_set = read_json(LIBRARY / "valueSets" / f"{name}.json")
                check("value set name", value_set["name"], name)
                for override in value_set["variableOverrides"]:
                    values[override["name"]] = override["value"]
            params = {param: values[variable] for param, variable in bindings.items()}
            check(name, params, {"window_start": start, "window_end": END, "max_records": 1000})
            inputs[start] = params
    gate = run_cells("Validate_Environment")
    check("compare source mode", gate["COMPARE_CONTRACT"]["input_contract"]["expected_input_mode"],
          expected["sourceMode"])
    return gate["GATE_CONTRACT"], inputs


def check_publish_and_gate(spark, silver, frame, enhanced):
    """Run the real insert loop against a JDBC spy, then validate its rows in Spark."""
    source = (WORKSPACE / "NB_Gold_Publish.Notebook/notebook-content.py").read_text()
    publish = source[source.index("def publish_summary("):source.index("\n(\n    summary_df.write")]
    connection = MagicMock()
    scope = {"warehouse_connection": lambda: connection}
    exec(publish, scope)
    scope["publish_summary"](frame)
    connection.commit.assert_called_once()
    sql, = connection.prepareStatement.call_args.args
    columns = frame.columns
    check("insert columns", sql.split("(", 1)[1].split(")")[0].split(", "), columns)
    check("aging column selected", "aged_recall_count" in columns, True)
    rows, values = [], {}
    for method, args, _ in connection.prepareStatement.return_value.method_calls:
        if method == "executeUpdate":
            check("parameter indexes", sorted(values), list(range(1, len(columns) + 1)))
            row = [values[k] for k in sorted(values)]
            for name in ("month_start", "latest_report_date"):
                i = columns.index(name)
                row[i] = date.fromisoformat(row[i])
            rows.append(tuple(row))
            values.clear()
        else:
            check("supported setter", method in ("setLong", "setString"), True)
            values[args[0]] = args[1]
    gold = spark.createDataFrame(rows, frame.schema)

    validator = (WORKSPACE / "NB_Validate_Environment.Notebook/notebook-content.py").read_text()
    scope = run_cells("Validate_Environment", spark=spark)
    check("plan default", scope["EXPECTED_STATE"], "baseline")
    core = validator[validator.index("import hashlib"):validator.index(
        "# METADATA", validator.index("def row_multiset_hash"))]
    exec(core, scope)
    fn, = [node for node in ast.parse(validator).body
           if isinstance(node, ast.FunctionDef) and node.name == "run_derivability"]
    exec(ast.get_source_segment(validator, fn), scope)

    def judge(state, candidate, expected):
        results = []
        scope.update(EXPECTED_STATE=state, read_role=lambda x: x,
                     record=lambda *a, **kw: results.append((a[2], kw.get("severity"), a[3])))
        scope["run_derivability"]({"silver.valid": silver, "gold.summary": candidate})
        (passed, severity, detail), = results
        if (passed, severity) != expected:
            raise AssertionError((state, detail, expected))
    state = "feature" if enhanced else "baseline"
    judge(state, gold, (True, None))
    judge("baseline" if enhanced else "feature", gold, (False, None))
    judge(state, gold.drop("aged_recall_count"), (False, "ERROR"))
    judge("unknown", gold, (False, "ERROR"))
    if enhanced:
        judge(state, gold.withColumn("aged_recall_count",
              F.when(F.col("classification") != "Class I", F.col("aged_recall_count"))),
              (False, None))
        strict = source[source.index("summary_df = ("):source.index(
            "# METADATA", source.index("summary_df = ("))].replace(">= 90", "> 90")
        mutated = {"F": F, "recalls_df": silver, "as_of_date": AS_OF}
        exec(strict, mutated)
        judge(state, mutated["summary_df"], (False, None))
    print(f"PASS {state}: insert parameters, independent Silver comparison and negative cases")


def check_window(spark, window, params, gate, spec):
    enhanced = spec["state"] == "feature"
    start = window["windowStart"]
    wide = start == OCTOBER
    bronze = run_cells("Bronze_Ingest", "reports", "bronze_df", spark=spark, **params)
    silver = run_cells("Silver_Transform", "typed_df", "is_rejected", "silver_df",
                       raw_df=bronze["bronze_df"])
    silver["silver_df"] = silver["silver_df"].cache()
    gold = run_cells("Gold_Publish", "summary_df", recalls_df=silver["silver_df"])
    for layer in (bronze, silver, gold):
        check("as of date", layer["as_of_date"], AS_OF)

    raw = bronze["bronze_df"].collect()
    accepted = silver["silver_df"].collect()
    rejected = silver["rejected_df"].collect()
    summary = gold["summary_df"].collect()
    counts = {"bronze.raw": len(raw), "silver.valid": len(accepted),
              "silver.rejected": len(rejected), "gold.summary": len(summary)}
    check("active window gate", counts, gate["expected_rows"][start])
    check("Bronze rows", len(raw), window["bronzeRows"])
    check("Silver accepted", len(accepted), window["silverAcceptedRows"])
    check("Silver rejected", len(rejected), window["silverRejectedRows"])
    check("Gold groups", len(summary), window["goldSummaryRows"])

    check("source mode", {r.source_mode for r in raw}, {"synthetic"})
    check("C reports", sorted(
        (r.report_date, r.recall_initiation_date, r.status) for r in raw if r.recall_number == "C"
    ), [("20241101", "20240922", "Ongoing"), ("20241203", "20240922", "Terminated")])
    check("seeded reject", [(r.event_id, r.rejection_reason) for r in rejected],
          [("SEEDED-DEFECT-0001", "missing recall_number; invalid report_date")])
    ratio = len(rejected) / len(raw)
    check("rejected ratio", ratio, 1 / 6 if wide else 1 / 5)
    if ratio > gate["max_rejected_ratio"]:
        raise AssertionError(f"Reject ratio {ratio} exceeds the environment gate")

    recalls = [
        ("A", "2024-12-01", "Ongoing", 90),
        ("B", "2024-12-02", "Ongoing", 89),
        ("C", "2024-12-03", "Terminated", 100),
    ]
    if wide:
        recalls.append(("D", "2024-10-04", "Ongoing", 91))
    check("latest recalls and age in days", sorted(
        (r.recall_number, r.report_date.isoformat(), r.status,
         (date.fromisoformat(AS_OF) - r.recall_initiation_date).days) for r in accepted
    ), recalls)
    if enhanced:
        case = spec["day90"]
        check("day-90 example", (case["recall"], case["days"]), ("A", 90))
        check("day-90 inclusion", case["countsAsAged"] is True, True)

    # Month, class, category, recalls, firms, ongoing, latest report, aged ongoing.
    groups = [
        ("2024-12-01", "Class I", "Contamination or sterility", 2, 1, 2, "2024-12-02",
         int(case["countsAsAged"]) if enhanced else 0),
        ("2024-12-01", "Class II", "Labeling or packaging", 1, 1, 0, "2024-12-03", 0),
    ]
    if wide:
        groups.append(("2024-10-01", "Class III", "Potency or strength", 1, 1, 1, "2024-10-04", 1))
    actual = [
        (r.month_start.isoformat(), r.classification, r.reason_category, r.recall_count,
         r.affected_firm_count, r.ongoing_recall_count, r.latest_report_date.isoformat(),
         r.aged_recall_count) for r in summary
    ]
    check("Gold groups", sorted(actual), sorted(groups))
    check("recalls", sum(r.recall_count for r in summary), window["recallCount"])
    ongoing = sum(r.ongoing_recall_count for r in summary)
    check("ongoing", ongoing, window["ongoingRecallCount"])
    aged = sum(r.aged_recall_count for r in summary)
    for stage in (["Dev"] if wide else ["Test", "Production"]):
        check(f"{stage} cards", {"[Open]": ongoing, "[Aged]": aged}, spec["expected"][stage])
    detail = f"ongoing={ongoing}, aged={aged}"
    print(f"PASS {'/'.join(window['valueSets'])}: Bronze={len(raw)}, Silver={len(accepted)}, "
          f"rejected={len(rejected)} ({ratio:.2%}), Gold groups={len(summary)}, {detail}")
    check_publish_and_gate(spark, silver["silver_df"], gold["summary_df"], enhanced)
    silver["silver_df"].unpersist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enhanced", action="store_true", help="Require the inclusive 90-day result.")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11):
        raise SystemExit("Use Python 3.11 and install requirements-data.txt.")
    expected = read_json(ROOT / "sample-manifest.json")["expectedResults"]
    spec = read_json(ROOT / "tests" / ("day-90.json" if args.enhanced else "solution.json"))
    gate, inputs = check_settings(expected)
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    spark = (SparkSession.builder.master("local[2]").appName("Caldova data check")
             .config("spark.ui.enabled", "false")
             .config("spark.ui.showConsoleProgress", "false")
             .config("spark.sql.shuffle.partitions", "2")
             .getOrCreate())
    try:
        java = spark.sparkContext._jvm.java.lang.System.getProperty("java.specification.version")
        check("Java version", java, "17")
        for window in expected["windows"]:
            check_window(spark, window, inputs[window["windowStart"]], gate, spec)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

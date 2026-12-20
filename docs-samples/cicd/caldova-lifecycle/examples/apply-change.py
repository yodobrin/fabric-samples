#!/usr/bin/env python3
"""Add the Ongoing 90+ Days card to a configured Caldova feature branch."""

import base64
import gzip
import json
import re
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parents[1] / "workspace"
MODEL = WORKSPACE / "Caldova_Recall_Model.SemanticModel/definition"
GOLD = WORKSPACE / "NB_Gold_Publish.Notebook/notebook-content.py"
BOOTSTRAP = WORKSPACE / "NB_Bootstrap_Warehouse.Notebook/notebook-content.py"
TABLE = WORKSPACE / "Caldova_Gold.Warehouse/dbo/Tables/monthly_recall_summary.sql"
MODEL_TABLE = MODEL / "tables/monthly_recall_summary.tmdl"
REPORT = WORKSPACE / "Caldova_Drug_Recall_Overview.Report/report.json"


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise SystemExit(f"Expected the configured baseline. Check this line: {before.strip()}")
    return text.replace(before, after)


def add_column(text):
    return replace_once(
        text,
        "    [latest_report_date]   DATE          NULL\n",
        "    [latest_report_date]   DATE          NULL,\n"
        "    [aged_recall_count]    BIGINT        NULL\n",
    )


def add_card(text):
    report = json.loads(text)
    page = next(p for p in report["sections"] if p["name"] == "caldovaRecallOverview")
    visuals = page["visualContainers"]
    cards = {json.loads(v["config"])["name"]: v for v in visuals}
    source = cards["ongoingRecalls"]
    card = source.copy()
    card["config"] = (
        source["config"].replace("ongoingRecalls", "agedRecalls")
        .replace("Ongoing Recalls", "Ongoing 90+ Days")
        .replace("Ongoing recalls", "Ongoing 90+ Days")
    )
    # The report also stores the executable query separately from the visual.
    query = gzip.decompress(base64.b64decode(source["queryBinary"]))
    query = query.replace(b"Ongoing Recalls", b"Ongoing 90+ Days")
    card["queryBinary"] = base64.b64encode(gzip.compress(query, mtime=0)).decode("ascii")
    visuals.append(card)

    row = [cards["totalRecalls"], source, card, cards["ongoingRate"], cards["latestReport"]]
    for index, visual in enumerate(row):
        config = json.loads(visual["config"])
        position = {"x": 20 + 252 * index, "width": 232}
        visual.update(position)
        config["layouts"][0]["position"].update(position)
        visual["config"] = json.dumps(config, separators=(",", ":"))
    # Preserve the template's two decimal places on unchanged coordinates.
    return re.sub(r"(?m)(: \d+\.0)(,?)$", r"\g<1>0\2", json.dumps(report, indent=2))


def main():
    expression = MODEL / "expressions.tmdl"
    if not expression.is_file() or "REPLACE_WITH_TARGET_" in expression.read_text(encoding="utf-8"):
        raise SystemExit("Run scripts/configure-presentation.py before applying this example.")

    # Prepare all five edits before writing, retaining the original line endings.
    files = (GOLD, TABLE, BOOTSTRAP, MODEL_TABLE, REPORT)
    originals = {path: path.read_bytes() for path in files}
    edits = {path: data.decode("utf-8").replace("\r\n", "\n") for path, data in originals.items()}
    if "aged_recall_count" in edits[GOLD]:
        raise SystemExit("The Gold change is already present. Start from the configured baseline.")

    edits[GOLD] = replace_once(
        edits[GOLD],
        '        F.max("report_date").alias("latest_report_date"),',
        '''        F.max("report_date").alias("latest_report_date"),
        F.sum(
            F.when(
                F.col("is_ongoing")
                & (F.datediff(F.to_date(F.lit(as_of_date)), "recall_initiation_date") >= 90),
                1,
            ).otherwise(0)
        ).alias("aged_recall_count"),''',
    )
    edits[TABLE] = add_column(edits[TABLE])
    edits[GOLD] = replace_once(
        edits[GOLD],
        '"ongoing_recall_count", "latest_report_date"]',
        '"ongoing_recall_count", "latest_report_date", "aged_recall_count"]',
    )
    edits[BOOTSTRAP] = replace_once(
        add_column(edits[BOOTSTRAP]),
        '        print("created:", table_name)',
        '''        print("created:", table_name)

    # Upgrade an existing baseline without dropping the table or its rows.
    result = statement.executeQuery(
        "SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA='dbo' AND TABLE_NAME='monthly_recall_summary' "
        "AND COLUMN_NAME='aged_recall_count'"
    )
    result.next()
    if not result.getInt(1):
        statement.executeUpdate(
            "ALTER TABLE [dbo].[monthly_recall_summary] ADD [aged_recall_count] BIGINT NULL"
        )''',
    )
    edits[MODEL_TABLE] = replace_once(
        edits[MODEL_TABLE],
        "\tcolumn month_start\n",
        """\tmeasure 'Ongoing 90+ Days' = SUM('monthly_recall_summary'[aged_recall_count])
\t\tformatString: #,0

\tcolumn aged_recall_count
\t\tdataType: int64
\t\tisHidden
\t\tsummarizeBy: sum
\t\tsourceColumn: aged_recall_count

\tcolumn month_start
""",
    )
    edits[REPORT] = add_card(edits[REPORT])

    for path, text in edits.items():
        newline = "\r\n" if b"\r\n" in originals[path] else "\n"
        path.write_bytes(text.replace("\n", newline).encode("utf-8"))
        print("Updated", path.relative_to(WORKSPACE.parent))


if __name__ == "__main__":
    main()

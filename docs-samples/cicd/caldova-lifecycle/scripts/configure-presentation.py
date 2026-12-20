#!/usr/bin/env python3

import argparse
import re
import shutil
from pathlib import Path


SAMPLE_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = SAMPLE_ROOT / "workspace"
TEMPLATE_ROOT = SAMPLE_ROOT / "templates" / "presentation"
MODEL_EXPRESSION = (
    "Caldova_Recall_Model.SemanticModel/definition/expressions.tmdl"
)
WAREHOUSE_ID_PLACEHOLDER = "REPLACE_WITH_TARGET_WAREHOUSE_ID"
SQL_ENDPOINT_PLACEHOLDER = "REPLACE_WITH_TARGET_WAREHOUSE_SQL_ENDPOINT"
GUID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
ENDPOINT_PATTERN = re.compile(
    r"^[A-Za-z0-9.-]+(?:\.datawarehouse|-datawarehouse)"
    r"\.fabric\.microsoft\.com$",
    re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Copy the presentation items into the Git workspace and bind the "
            "Direct Lake semantic model to the target Caldova_Gold Warehouse."
        )
    )
    parser.add_argument("--warehouse-id", required=True)
    parser.add_argument("--warehouse-sql-endpoint", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    warehouse_id = args.warehouse_id.strip()
    endpoint = args.warehouse_sql_endpoint.strip().lower().removeprefix("tcp:")
    endpoint = endpoint.split(",")[0].split(":")[0].rstrip("/")

    if not GUID_PATTERN.fullmatch(warehouse_id):
        raise SystemExit("--warehouse-id must be a GUID.")
    if not ENDPOINT_PATTERN.fullmatch(endpoint):
        raise SystemExit(
            "--warehouse-sql-endpoint must be a Fabric Warehouse SQL endpoint "
            "without a scheme, port, or database name."
        )

    sources = [path for path in TEMPLATE_ROOT.iterdir() if path.is_dir()]
    if any((WORKSPACE_ROOT / source.name).exists() for source in sources):
        raise SystemExit("Presentation items already exist. Refusing to overwrite your work.")
    expression = (TEMPLATE_ROOT / MODEL_EXPRESSION).read_text(encoding="utf-8")
    if (
        WAREHOUSE_ID_PLACEHOLDER not in expression
        or SQL_ENDPOINT_PLACEHOLDER not in expression
    ):
        raise SystemExit(
            "The semantic model template placeholders are missing. Restore the "
            "template before configuring the presentation items."
        )

    expression = expression.replace(WAREHOUSE_ID_PLACEHOLDER, warehouse_id)
    expression = expression.replace(SQL_ENDPOINT_PLACEHOLDER, endpoint)
    for source in sources:
        shutil.copytree(source, WORKSPACE_ROOT / source.name)
    (WORKSPACE_ROOT / MODEL_EXPRESSION).write_text(expression, encoding="utf-8")

    print("Configured semantic model, report, and full Deployment Plan in workspace/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

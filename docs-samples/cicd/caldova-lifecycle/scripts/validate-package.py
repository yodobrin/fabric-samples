#!/usr/bin/env python3
"""Check the local sample inventory and definitions without contacting Fabric.

Run `python scripts/validate-package.py` after extracting the ZIP to check
the portable items and templates. After configuring the presentation, run
`python scripts/validate-package.py --configured` to check the expanded
workspace and the generated model instead. Neither command edits files or
verifies the live Warehouse connection.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


SAMPLE_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = SAMPLE_ROOT / "workspace"
TEMPLATE_ROOT = SAMPLE_ROOT / "templates" / "presentation"
MANIFEST_PATH = SAMPLE_ROOT / "sample-manifest.json"
WORKSPACE_SENTINEL = "00000000-0000-0000-0000-000000000000"

FORBIDDEN_TOKEN_HASHES = {
    "6bd068382ac2d18c9f7974f2102c99f7cd41f7322786d62d7377f402fc04f837": (
        "private Azure DevOps organization"
    ),
    "2f47cf42be7c30a0f94ca90214c130352143ca67adbeb0b282670b77111b4f4a": (
        "source workspace ID"
    ),
    "45cbd78fc1c610acf00cfe40cc0cb6212241c8d3868b34143013129a38783522": (
        "validation workspace ID"
    ),
    "fdf95a5cc3c6005412e68fd099ae7e03752fcbf288384c004667961da5988bab": (
        "source semantic model ID"
    ),
    "e47c72f3603ceaacc29b3352a2c769e18829414842f429819a103ac5ffee8126": (
        "validation semantic model ID"
    ),
    "32669243ee3a1ab7b639f106d54a01e9174ee720f0fe0dd1f2f3b87562540278": (
        "validation Warehouse ID"
    ),
    "08c3674d97350ef401525727baa562ef02bfb32348932efc8565f31197772b56": (
        "private Fabric connection ID"
    ),
    "1a34f8b0b24ba96050ff1899102ac45321531db8a3c51cb76c1122e0dcd53269": (
        "validation Warehouse SQL endpoint"
    ),
}
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9-]{12,}")


def fail(message: str) -> None:
    print(f"ERROR: {message}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate the public or target-configured Caldova sample package."
    )
    parser.add_argument(
        "--configured",
        action="store_true",
        help=(
            "Validate a private target clone after configure-presentation.py "
            "has copied and bound the presentation items."
        ),
    )
    return parser.parse_args()


def walk_json(value, path=""):
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else key
            yield child_path, key, child
            yield from walk_json(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_json(child, f"{path}[{index}]")


def main() -> int:
    args = parse_args()
    errors = 0

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_count = manifest["itemCount"]
    expected_base_count = manifest["baseItemCount"]
    expected_template_count = manifest["presentationTemplateItemCount"]
    base_item_dirs = sorted(path for path in WORKSPACE_ROOT.iterdir() if path.is_dir())
    template_item_dirs = sorted(path for path in TEMPLATE_ROOT.iterdir() if path.is_dir())
    item_dirs = base_item_dirs + template_item_dirs

    expected_folders = {
        f"{display_name}.{item_type}"
        for item_type, display_names in manifest["items"].items()
        for display_name in display_names
    }
    actual_folders = {path.name for path in item_dirs}

    expected_total_dirs = expected_count + (
        expected_template_count if args.configured else 0
    )
    expected_configured_base_count = (
        expected_count if args.configured else expected_base_count
    )

    if len(item_dirs) != expected_total_dirs:
        fail(
            f"Expected {expected_total_dirs} item folders for this validation "
            f"mode, found {len(item_dirs)}."
        )
        errors += 1
    if len(base_item_dirs) != expected_configured_base_count:
        fail(
            f"Expected {expected_configured_base_count} workspace item folders, "
            f"found {len(base_item_dirs)}."
        )
        errors += 1
    if len(template_item_dirs) != expected_template_count:
        fail(
            f"Expected {expected_template_count} presentation template folders, "
            f"found {len(template_item_dirs)}."
        )
        errors += 1
    if actual_folders != expected_folders:
        missing = sorted(expected_folders - actual_folders)
        unexpected = sorted(actual_folders - expected_folders)
        fail(f"Item inventory mismatch. Missing={missing}, unexpected={unexpected}.")
        errors += 1

    for path in SAMPLE_ROOT.rglob("*"):
        if (
            not path.is_file()
            or {".git", "__pycache__", ".terraform", ".venv"} & set(path.parts)
            or path.suffix in {".tfstate", ".tfplan", ".tfvars"}
            or path.suffix == ".pyc"
        ):
            continue

        if path.suffix == ".json" or path.name == ".platform":
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                fail(f"Invalid JSON in {path.relative_to(SAMPLE_ROOT)}: {exc}")
                errors += 1
            else:
                for json_path, key, value in walk_json(payload):
                    if key == "workspaceId" and value != WORKSPACE_SENTINEL:
                        fail(
                            f"{path.relative_to(SAMPLE_ROOT)} has a nonportable "
                            f"workspaceId at {json_path}."
                        )
                        errors += 1
                    if key == "connectionId":
                        fail(
                            f"{path.relative_to(SAMPLE_ROOT)} contains a "
                            f"connectionId at {json_path}."
                        )
                        errors += 1

        text = path.read_text(encoding="utf-8", errors="replace")
        for token in TOKEN_PATTERN.findall(text):
            token_hash = hashlib.sha256(token.lower().encode("utf-8")).hexdigest()
            description = FORBIDDEN_TOKEN_HASHES.get(token_hash)
            if description:
                configured_expression = (
                    args.configured
                    and path
                    == (
                        WORKSPACE_ROOT
                        / "Caldova_Recall_Model.SemanticModel"
                        / "definition"
                        / "expressions.tmdl"
                    )
                )
                if configured_expression:
                    continue
                fail(
                    f"{path.relative_to(SAMPLE_ROOT)} contains a blocked "
                    f"{description}."
                )
                errors += 1

    semantic_expression = (
        TEMPLATE_ROOT
        / "Caldova_Recall_Model.SemanticModel"
        / "definition"
        / "expressions.tmdl"
    ).read_text(encoding="utf-8")
    for placeholder in (
        "REPLACE_WITH_TARGET_WAREHOUSE_SQL_ENDPOINT",
        "REPLACE_WITH_TARGET_WAREHOUSE_ID",
    ):
        if placeholder not in semantic_expression:
            fail(f"Semantic model is missing required placeholder {placeholder}.")
            errors += 1

    configured_expression_path = (
        WORKSPACE_ROOT
        / "Caldova_Recall_Model.SemanticModel"
        / "definition"
        / "expressions.tmdl"
    )
    if args.configured:
        configured_expression = configured_expression_path.read_text(encoding="utf-8")
        if (
            "REPLACE_WITH_TARGET_WAREHOUSE_SQL_ENDPOINT" in configured_expression
            or "REPLACE_WITH_TARGET_WAREHOUSE_ID" in configured_expression
        ):
            fail("Configured semantic model still contains template placeholders.")
            errors += 1
        if not re.search(
            r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",
            configured_expression,
        ):
            fail("Configured semantic model does not contain a Warehouse item GUID.")
            errors += 1
        if not re.search(
            r"[A-Za-z0-9.-]+(?:\.datawarehouse|-datawarehouse)"
            r"\.fabric\.microsoft\.com",
            configured_expression,
            re.IGNORECASE,
        ):
            fail("Configured semantic model does not contain a Warehouse SQL endpoint.")
            errors += 1
    elif configured_expression_path.exists():
        fail(
            "Presentation items exist in workspace. Use --configured or remove "
            "the generated copies before validating the public package."
        )
        errors += 1

    refresh_platform = json.loads(
        (
            WORKSPACE_ROOT
            / "NB_Refresh_Caldova_Model.Notebook"
            / ".platform"
        ).read_text(encoding="utf-8")
    )
    refresh_notebook_id = refresh_platform["config"]["logicalId"]
    for relative_path in (
        "PL_Orchestrate_Recall_Medallion.DataPipeline/pipeline-content.json",
        "PL_Refresh_Caldova_Insights.DataPipeline/pipeline-content.json",
    ):
        pipeline_text = (WORKSPACE_ROOT / relative_path).read_text(encoding="utf-8")
        if refresh_notebook_id not in pipeline_text:
            fail(f"{relative_path} does not call the portable refresh notebook.")
            errors += 1

    variable_definition = json.loads(
        (
            WORKSPACE_ROOT
            / "VL_Caldova.VariableLibrary"
            / "variables.json"
        ).read_text(encoding="utf-8")
    )
    if any(
        variable["name"] == "gold_warehouse"
        for variable in variable_definition["variables"]
    ):
        fail("Variable Library still contains the nonportable gold_warehouse item reference.")
        errors += 1

    if errors:
        print(f"Package validation failed with {errors} error(s).")
        return 1

    mode = "configured target" if args.configured else "public template"
    print(
        f"{mode.capitalize()} validation passed for {len(base_item_dirs)} "
        f"workspace items and {len(template_item_dirs)} presentation templates."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

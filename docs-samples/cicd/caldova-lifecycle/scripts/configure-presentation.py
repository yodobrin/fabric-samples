#!/usr/bin/env python3

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote


FABRIC = "https://api.fabric.microsoft.com"
PRESENTATION = {
    "Caldova_Recall_Model.SemanticModel",
    "Caldova_Drug_Recall_Overview.Report",
    "bronze-silver-gold-semantic.DeploymentPlan",
}
MODEL_EXPRESSION = (
    "Caldova_Recall_Model.SemanticModel/definition/expressions.tmdl"
)
WAREHOUSE_ID_PLACEHOLDER = "REPLACE_WITH_TARGET_WAREHOUSE_ID"
SQL_ENDPOINT_PLACEHOLDER = "REPLACE_WITH_TARGET_WAREHOUSE_SQL_ENDPOINT"
GUID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
SQL_HOST = r"[a-z0-9.-]+(?:\.datawarehouse|-datawarehouse)\.fabric\.microsoft\.com"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Copy the presentation items into the Git workspace and bind the "
            "Direct Lake semantic model to the target Caldova_Gold Warehouse."
        )
    )
    parser.add_argument("--from-terraform", nargs="?", type=Path, const=Path("../caldova-infra"),
                        metavar="DIR", help="Find Dev using applied outputs (default: ../caldova-infra).")
    parser.add_argument("--warehouse-id")
    parser.add_argument("--warehouse-sql-endpoint")
    parser.add_argument("--preview-source-only", action="store_true",
                        help="Change only the existing model source on a clean preview/ branch.")
    args = parser.parse_args()
    if args.from_terraform:
        if args.warehouse_id is not None or args.warehouse_sql_endpoint is not None or args.preview_source_only:
            parser.error("--from-terraform discovers Dev only. Don't combine it with other options.")
    elif not (args.warehouse_id and args.warehouse_sql_endpoint):
        parser.error("Use --from-terraform or supply both --warehouse-id and --warehouse-sql-endpoint.")
    return args


def read_json(*command):
    try:
        return json.loads(subprocess.check_output(command, text=True))
    except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        advice = ("Check the original applied Terraform directory." if command[0] == "terraform"
                  else "Check Azure CLI sign-in and permission to read the Dev Warehouse.")
        raise SystemExit(f"{command[0]} {command[1]} failed. {advice}") from exc


def warehouse_in_dev(directory):
    def output(name):
        return read_json("terraform", f"-chdir={directory}", "output", "-json", name)

    tenant = output("runner_tenant_id")
    workspaces = output("workspace_ids")
    dev = workspaces.get("Dev") if isinstance(workspaces, dict) else None
    if not all(isinstance(value, str) and GUID_PATTERN.fullmatch(value) for value in (tenant, dev)):
        raise SystemExit("Expected applied runner_tenant_id and workspace_ids.Dev Terraform outputs.")
    # Resolve the Azure CLI launcher, including az.cmd on Windows.
    az = shutil.which("az")
    if not az:
        raise SystemExit("Azure CLI not found. Install it and check that az is on PATH.")
    account = read_json(az, "account", "show", "--query", "tenantId", "-o", "json")
    if not isinstance(account, str) or account.lower() != tenant.lower():
        raise SystemExit("Azure CLI is in a different tenant. Select the practice subscription first.")

    def get(suffix="", *options):
        return read_json(az, "rest", "--method", "get", "--resource", FABRIC,
                         "--url", f"{FABRIC}/v1/workspaces/{dev}/warehouses{suffix}",
                         "--headers", "x-ms-fabric-skill=sqldw-cli", "-o", "json", *options)

    matches = []
    seen = set()
    suffix = ""
    while True:
        page = get(suffix, "--query", "{matches:value[?displayName=='Caldova_Gold'],"
                   "token:continuationToken,more:continuationUri}")
        if not isinstance(page, dict) or not isinstance(page.get("matches"), list):
            raise SystemExit("Fabric didn't return a Warehouse list. Check Dev access.")
        matches.extend(page["matches"])
        token = page.get("token")
        if not token and not page.get("more"):
            break
        if not isinstance(token, str) or not token or token in seen:
            raise SystemExit("Couldn't verify all Dev Warehouses. Check Fabric and retry.")
        seen.add(token)
        suffix = "?continuationToken=" + quote(token, safe="")
    if len(matches) != 1:
        raise SystemExit(f"Expected one Caldova_Gold Warehouse in Dev, found {len(matches)}. "
                         "Check the Git sync and Warehouse name.")
    warehouse_id = matches[0].get("id") if isinstance(matches[0], dict) else None
    if not isinstance(warehouse_id, str) or not GUID_PATTERN.fullmatch(warehouse_id):
        raise SystemExit("Fabric didn't return a valid Caldova_Gold item ID.")
    item = get("/" + warehouse_id)
    if (not isinstance(item, dict) or item.get("id") != warehouse_id
            or item.get("workspaceId") != dev or item.get("displayName") != "Caldova_Gold"
            or item.get("type") != "Warehouse"):
        raise SystemExit("Warehouse details don't match Caldova_Gold in Dev. Check the Git sync.")
    properties = item.get("properties")
    endpoint = properties.get("connectionString") if isinstance(properties, dict) else None
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise SystemExit("Caldova_Gold has no SQL endpoint yet. Wait for it to be ready and retry.")
    return warehouse_id, endpoint


def main() -> int:
    args = parse_args()
    # An earlier ZIP can use the updated helper without changing its tracked scripts.
    root = Path.cwd() if args.from_terraform else Path(__file__).resolve().parents[1]
    workspace = root / "workspace"
    templates = root / "templates" / "presentation"

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    if args.from_terraform and (
        not (root / "sample-manifest.json").is_file()
        or not (workspace / "Caldova_Gold.Warehouse").is_dir()
        or Path(git("rev-parse", "--show-toplevel")).resolve() != root
        or git("branch", "--show-current") not in ("lab/start", "setup/presentation")
    ):
        raise SystemExit("Run from the private clone root on lab/start or setup/presentation.")
    sources = [path for path in templates.iterdir() if path.is_dir()]
    if {path.name for path in sources} != PRESENTATION:
        raise SystemExit("Expected the original model, report and full plan templates.")
    if not args.preview_source_only and any(
        (workspace / source.name).exists() for source in sources
    ):
        raise SystemExit("Presentation items already exist. Refusing to overwrite your work.")
    if args.from_terraform and git("status", "--porcelain"):
        raise SystemExit("Review git status first. Start with a clean practice checkout.")
    expression = (templates / MODEL_EXPRESSION).read_text(encoding="utf-8")
    if (
        WAREHOUSE_ID_PLACEHOLDER not in expression
        or SQL_ENDPOINT_PLACEHOLDER not in expression
    ):
        raise SystemExit(
            "The semantic model template placeholders are missing. Restore the "
            "template before configuring the presentation items."
        )

    target = workspace / MODEL_EXPRESSION
    if args.preview_source_only:
        if (Path(git("rev-parse", "--show-toplevel")) != root
                or not git("branch", "--show-current").startswith("preview/")
                or git("status", "--porcelain")):
            raise SystemExit("Use a clean preview/ branch in the private sample repository.")
        pattern = re.escape(expression).replace(
            SQL_ENDPOINT_PLACEHOLDER, SQL_HOST
        ).replace(WAREHOUSE_ID_PLACEHOLDER, GUID_PATTERN.pattern[1:-1])
        if not target.is_file() or not re.fullmatch(
            pattern, target.read_text(encoding="utf-8"), re.IGNORECASE
        ):
            raise SystemExit("Expected the configured sample expression. Review the model first.")

    if args.from_terraform:
        warehouse_id, endpoint = warehouse_in_dev(args.from_terraform)
    else:
        warehouse_id, endpoint = args.warehouse_id.strip(), args.warehouse_sql_endpoint
    host = re.fullmatch(rf"(?:tcp:)?({SQL_HOST})(?:[,:]\d+)?/?", endpoint.strip().lower())
    if not GUID_PATTERN.fullmatch(warehouse_id):
        raise SystemExit("--warehouse-id must be a GUID.")
    if not host:
        raise SystemExit("Expected a Fabric Warehouse SQL endpoint hostname.")
    expression = expression.replace(WAREHOUSE_ID_PLACEHOLDER, warehouse_id)
    expression = expression.replace(SQL_ENDPOINT_PLACEHOLDER, host[1])
    if args.preview_source_only:
        target.write_text(expression, encoding="utf-8")
        print("Review expressions.tmdl and commit only to Preview. Verify the live connection.")
        return 0
    for source in sources:
        shutil.copytree(source, workspace / source.name)
    target.write_text(expression, encoding="utf-8")

    if args.from_terraform:
        print("Found Caldova_Gold in Terraform's Dev workspace. Bound the local model to its SQL endpoint.")
        print("Review these new folders before committing:")
        for name in sorted(PRESENTATION):
            print(f"  workspace/{name}")
    print("Configured semantic model, report, and full Deployment Plan in workspace/.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FileNotFoundError as exc:
        raise SystemExit(f"Required tool or file not found: {exc.filename}") from exc
    except subprocess.CalledProcessError as exc:
        raise SystemExit("Couldn't read Git status. Check the private checkout.") from exc

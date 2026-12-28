"""Verify that the report, semantic model, and Warehouse belong to one workspace.

Run `python scripts/verify-report.py Dev` from the clone root. Dev selects a
workspace in `terraform output -json workspace_ids`. Use Preview, Test, or
Production to check another workspace. Pass `--from-terraform infra/terraform`
if you applied Terraform there instead of in ../caldova-infra.

`az rest --method get` reads the Fabric items and Power BI report and data
sources. PASS means the report uses the local model and its SQL server and
database match the local Warehouse. This doesn't test SQL permissions, load
data, refresh the model, or change connections.
"""

import argparse
import json
import shutil
import subprocess
import sys
from uuid import UUID


FABRIC = "https://api.fabric.microsoft.com"
POWER_BI = "https://analysis.windows.net/powerbi/api"


def read_json(*command):
    try:
        return json.loads(subprocess.check_output(command))
    except FileNotFoundError as exc:
        raise ValueError(f"Install {command[0]} and check your terminal's PATH.") from exc
    except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        if command[0] == "terraform":
            raise ValueError("Check the directory where you applied Terraform.") from exc
        raise ValueError("Check Azure CLI sign-in, workspace access and model write permission.") from exc


def guid(value, label):
    try:
        return UUID(str(value))
    except ValueError as exc:
        raise ValueError(f"Missing or invalid {label}.") from exc


def workspace_id(stage, directory, az):
    def output(name):
        return read_json("terraform", f"-chdir={directory}", "output", "-json", name)

    tenant = output("runner_tenant_id")
    workspaces = output("workspace_ids")
    if not isinstance(workspaces, dict) or stage not in workspaces:
        raise ValueError(f"Terraform didn't return a workspace ID for {stage}.")
    account = read_json(az, "account", "show", "--query", "tenantId", "-o", "json")
    if guid(account, "Azure CLI tenant ID") != guid(tenant, "Terraform tenant ID"):
        raise ValueError("Select the Azure CLI subscription in the Terraform tenant.")
    return guid(workspaces[stage], f"{stage} workspace ID")


def verify(stage, directory):
    az = shutil.which("az")
    if not az:
        raise ValueError("Install Azure CLI and check that az is on PATH.")
    workspace = workspace_id(stage, directory, az)
    fabric = f"{FABRIC}/v1/workspaces/{workspace}"
    powerbi = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace}"

    def get(url, resource):
        page = read_json(az, "rest", "--method", "get", "--url", url,
                         "--resource", resource, "-o", "json")
        if not isinstance(page, dict) or not isinstance(page.get("value"), list):
            raise ValueError("Unexpected REST response. Check workspace access.")
        if page.get("continuationToken") or page.get("continuationUri") or page.get("@odata.nextLink"):
            raise ValueError("Incomplete item list. Use a dedicated Caldova workspace.")
        return page["value"]

    def find(items, key, name):
        matches = [item for item in items if item[key] == name]
        if len(matches) != 1:
            raise ValueError(f"Expected one {name} in {stage}, found {len(matches)}. Check the sync.")
        return matches[0]

    gold = find(get(fabric + "/warehouses", FABRIC), "displayName", "Caldova_Gold")
    model = find(get(fabric + "/semanticModels", FABRIC), "displayName", "Caldova_Recall_Model")
    report = find(get(powerbi + "/reports", POWER_BI), "name", "Caldova_Drug_Recall_Overview")
    model_id = guid(model["id"], "semantic model ID")
    if guid(report["datasetId"], "report's semantic model ID") != model_id:
        raise ValueError(f"The report doesn't use Caldova_Recall_Model in {stage}.")

    sources = get(f"{powerbi}/datasets/{model_id}/datasources", POWER_BI)
    if len(sources) != 1 or sources[0]["datasourceType"] != "Sql":
        raise ValueError("Expected one SQL source for Caldova_Recall_Model.")
    source = sources[0]["connectionDetails"]
    endpoint = gold["properties"]["connectionString"]
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValueError(f"The {stage} Warehouse SQL endpoint isn't ready.")
    host = endpoint.strip().lower().removeprefix("tcp:").split(",")[0].split(":")[0]
    if not host or host != str(source["server"]).lower():
        raise ValueError(f"The SQL server doesn't match Caldova_Gold in {stage}.")
    if guid(source["database"], "SQL database ID") != guid(gold["id"], "Warehouse ID"):
        raise ValueError(f"The database isn't the Caldova_Gold item ID in {stage}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=["Dev", "Preview", "Test", "Production"],
                        help="Workspace key in Terraform's workspace_ids output.")
    parser.add_argument("--from-terraform", default="../caldova-infra", metavar="DIR",
                        help="Applied Terraform directory (default: ../caldova-infra).")
    args = parser.parse_args()
    try:
        verify(args.stage, args.from_terraform)
    except (KeyError, TypeError):
        sys.exit(f"STOP: Incomplete {args.stage} connection details. Check the sync and model settings.")
    except ValueError as exc:
        sys.exit(f"STOP: {exc}")
    print(f"PASS: {args.stage} report uses Caldova_Recall_Model and local Caldova_Gold.")


if __name__ == "__main__":
    main()

"""Verify the live Caldova report and optionally its pipeline notebook targets.

Run `python scripts/verify-report.py Dev` from the clone root. Dev selects a
workspace in `terraform output -json workspace_ids`. Use Preview, Test, or
Production to check another workspace. Pass `--from-terraform infra/terraform`
if you applied Terraform there instead of in ../caldova-infra.

`az rest --method get` reads the Fabric items and Power BI report and data
sources. PASS means the report uses the local model and its SQL server and
database match the local Warehouse. After applying the cloud connection, run
`python scripts/verify-report.py Test --connection "Caldova Gold Test"` to
also check the saved mapping and workspace identity settings. Add --pipeline
to read the deployed orchestration pipeline and check each notebook by ID.
Use `python scripts/verify-report.py Test --rule-values` instead to print the
target Warehouse server and database for a deployment rule, not a report check.
The checks don't run the pipeline, test SQL permissions, or change connections.
"""

import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import time
from uuid import UUID


FABRIC = "https://api.fabric.microsoft.com"
POWER_BI = "https://analysis.windows.net/powerbi/api"
PIPELINE = "PL_Orchestrate_Recall_Medallion"
NOTEBOOKS = {
    "Ingest Bronze": "NB_Bronze_Ingest",
    "Transform Silver": "NB_Silver_Transform",
    "Publish Gold": "NB_Gold_Publish",
    "Refresh Caldova semantic model": "NB_Refresh_Caldova_Model",
}


def read_json(*command):
    try:
        return json.loads(subprocess.check_output(command))
    except FileNotFoundError as exc:
        raise ValueError(f"Install {command[0]} and check your terminal's PATH.") from exc
    except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        if command[0] == "terraform":
            raise ValueError("Check the directory where you applied Terraform.") from exc
        raise ValueError("Check Azure CLI sign-in, workspace access, model write "
                         "permission and access to the cloud connection.") from exc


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


def check_connection(stage, name, bindings, host, database, get_json):
    if len(bindings) != 1:
        raise ValueError(f"Expected one saved SQL connection for the {stage} model.")
    binding = bindings[0]
    mode = binding.get("connectivityType")
    if mode != "ShareableCloud" or not binding.get("id"):
        raise ValueError(
            f"{stage} model connection: {mode or 'unknown'}. In Gateway and cloud "
            f"connections, select Maps to > {name}, then Apply."
        )
    connection_id = guid(binding["id"], "bound connection ID")
    connection = get_json(f"{FABRIC}/v1/connections/{connection_id}", FABRIC)
    if (guid(connection["id"], "cloud connection ID") != connection_id
            or connection["connectivityType"] != "ShareableCloud"
            or connection["displayName"] != name):
        raise ValueError(f"Check Maps to in {stage}. Select {name}, then Apply.")
    for item in (binding, connection):
        details = item["connectionDetails"]
        if (details["type"] != "SQL"
                or str(details["path"]).lower() != f"{host};{database}"):
            raise ValueError(f"The cloud connection doesn't match Caldova_Gold in {stage}.")
    auth = connection["credentialDetails"]
    if auth.get("credentialType") != "WorkspaceIdentity" or auth.get("singleSignOnType") != "None":
        raise ValueError(f"Check {name}: select Workspace identity and turn off SSO.")
    if (auth.get("connectionEncryption") != "Encrypted"
            or connection.get("privacyLevel") != "Organizational"):
        raise ValueError(f"Check {name}: use Encrypted and Organizational.")


def pipeline_definition(az, url, get_json):
    # az rest exposes the operation headers for an asynchronous read only in verbose output.
    response = subprocess.run(
        [az, "rest", "--method", "post", "--url", url + "/getDefinition",
         "--resource", FABRIC, "-o", "json", "--verbose"], capture_output=True,
    )
    if response.returncode:
        raise ValueError(f"Can't read {PIPELINE}. Check Azure CLI sign-in and pipeline read/write access.")
    if response.stdout.strip():
        return json.loads(response.stdout)
    headers = response.stderr.decode(errors="replace")
    operation = re.search(r"['\"]x-ms-operation-id['\"]:\s*['\"]([^'\"]+)['\"]", headers, re.I)
    if not operation:
        raise ValueError("No pipeline definition or operation ID returned. Check activity Settings.")
    poll = f"{FABRIC}/v1/operations/{guid(operation[1], 'operation ID')}"
    retry = re.search(r"['\"]Retry-After['\"]:\s*['\"](\d+)['\"]", headers, re.I)
    delay = max(1, int(retry[1])) if retry else 5
    deadline = time.monotonic() + 180
    while time.monotonic() + delay <= deadline:
        time.sleep(delay)
        status = get_json(poll, FABRIC)["status"]
        if status == "Succeeded":
            return get_json(poll + "/result", FABRIC)
        if status not in ("NotStarted", "Running"):
            raise ValueError(f"Reading {PIPELINE} ended with status {status}. Check activity Settings.")
    raise ValueError("Timed out reading the pipeline definition. Check activity Settings.")


def find(items, key, name, stage):
    matches = [item for item in items if item[key] == name]
    if len(matches) != 1:
        raise ValueError(f"Expected one {name} in {stage}, found {len(matches)}. Check the sync.")
    return matches[0]


def check_pipeline(stage, workspace, items, definition):
    part = find(definition["definition"]["parts"], "path", "pipeline-content.json", stage)
    if part["payloadType"] != "InlineBase64":
        raise ValueError("Unexpected pipeline definition format.")
    content = json.loads(base64.b64decode(part["payload"], validate=True))
    activities = content["properties"]["activities"]
    if not isinstance(activities, list) or len(activities) != len(NOTEBOOKS):
        raise ValueError(f"Expected {len(NOTEBOOKS)} activities in {stage}'s {PIPELINE}.")
    notebooks = [item for item in items if item["type"] == "Notebook"]
    for name, expected in NOTEBOOKS.items():
        activity = find(activities, "name", name, stage)
        if activity["type"] != "TridentNotebook":
            raise ValueError(f"{name} isn't a notebook activity in {stage}.")
        if activity.get("state", "Active") != "Active":
            raise ValueError(f"{name} isn't active in {stage}. Activate it before running the pipeline.")
        target = activity["typeProperties"]
        notebook = find(notebooks, "displayName", expected, stage)
        expected_id = guid(notebook["id"], "notebook ID")
        if (guid(target.get("workspaceId"), f"{name} workspace ID") != workspace
                or guid(notebook["workspaceId"], "notebook workspace ID") != workspace
                or guid(target.get("notebookId"), f"{name} notebook ID") != expected_id):
            raise ValueError(f"Check {name} > Settings. Expected {expected} in {stage}. "
                             "Don't run the pipeline.")


def verify(stage, directory, connection_name=None, pipeline=False, rule_values=False):
    az = shutil.which("az")
    if not az:
        raise ValueError("Install Azure CLI and check that az is on PATH.")
    workspace = workspace_id(stage, directory, az)
    fabric = f"{FABRIC}/v1/workspaces/{workspace}"
    powerbi = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace}"

    def get_json(url, resource):
        return read_json(az, "rest", "--method", "get", "--url", url,
                         "--resource", resource, "-o", "json")

    def get(url, resource):
        page = get_json(url, resource)
        if not isinstance(page, dict) or not isinstance(page.get("value"), list):
            raise ValueError("Unexpected REST response. Check workspace access.")
        if page.get("continuationToken") or page.get("continuationUri") or page.get("@odata.nextLink"):
            raise ValueError("Incomplete item list. Use a dedicated Caldova workspace.")
        return page["value"]

    gold = find(get(fabric + "/warehouses", FABRIC), "displayName", "Caldova_Gold", stage)
    endpoint = gold["properties"]["connectionString"]
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValueError(f"The {stage} Warehouse SQL endpoint isn't ready.")
    host = endpoint.strip().lower().removeprefix("tcp:").split(",")[0].split(":")[0]
    if not host:
        raise ValueError(f"The {stage} Warehouse SQL endpoint isn't ready.")
    database = guid(gold["id"], "Warehouse ID")
    if rule_values:
        print(f"Server: {host}\nDatabase: {database}")
        return

    model = find(get(fabric + "/semanticModels", FABRIC), "displayName", "Caldova_Recall_Model", stage)
    report = find(get(powerbi + "/reports", POWER_BI), "name", "Caldova_Drug_Recall_Overview", stage)
    model_id = guid(model["id"], "semantic model ID")
    if guid(report["datasetId"], "report's semantic model ID") != model_id:
        raise ValueError(f"The report doesn't use Caldova_Recall_Model in {stage}.")

    sources = get(f"{powerbi}/datasets/{model_id}/datasources", POWER_BI)
    if len(sources) != 1 or sources[0]["datasourceType"] != "Sql":
        raise ValueError("Expected one SQL source for Caldova_Recall_Model.")
    source = sources[0]["connectionDetails"]
    if host != str(source["server"]).lower():
        raise ValueError(f"The SQL server doesn't match Caldova_Gold in {stage}.")
    if guid(source["database"], "SQL database ID") != database:
        raise ValueError(f"The database isn't the Caldova_Gold item ID in {stage}.")
    if connection_name is not None:
        bindings = get(f"{fabric}/items/{model_id}/connections", FABRIC)
        check_connection(stage, connection_name, bindings, host, database, get_json)
    if pipeline:
        items = get(fabric + "/items", FABRIC)
        flows = [item for item in items if item["type"] == "DataPipeline"]
        flow = find(flows, "displayName", PIPELINE, stage)
        flow_id = guid(flow["id"], "data pipeline ID")
        definition = pipeline_definition(az, f"{fabric}/dataPipelines/{flow_id}", get_json)
        check_pipeline(stage, workspace, items, definition)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=["Dev", "Preview", "Test", "Production"],
                        help="Workspace key in Terraform's workspace_ids output.")
    parser.add_argument("--from-terraform", default="../caldova-infra", metavar="DIR",
                        help="Applied Terraform directory (default: ../caldova-infra).")
    parser.add_argument("--connection", metavar="NAME",
                        help="Check the Test or Production workspace identity connection after Apply.")
    parser.add_argument("--pipeline", action="store_true",
                        help="Check the deployed pipeline's notebook targets without running it.")
    parser.add_argument("--rule-values", action="store_true",
                        help="Print the target Server and Database instead of verifying the report.")
    args = parser.parse_args()
    if args.rule_values and (args.stage not in ("Test", "Production")
                             or args.pipeline or args.connection is not None):
        parser.error("Use --rule-values with Test or Production and no verification options.")
    if args.connection is not None and (
            args.stage not in ("Test", "Production") or not args.connection.strip()):
        parser.error("--connection requires Test or Production and a nonempty connection name.")
    try:
        verify(args.stage, args.from_terraform, args.connection, args.pipeline, args.rule_values)
    except (KeyError, TypeError):
        sys.exit(f"STOP: Incomplete {args.stage} item details. Check the sync and item settings.")
    except ValueError as exc:
        sys.exit(f"STOP: {exc}")
    if args.rule_values:
        return
    print(f"PASS: {args.stage} report uses Caldova_Recall_Model and local Caldova_Gold.")
    if args.pipeline:
        for name, notebook in NOTEBOOKS.items():
            print(f"PASS: {name} uses {notebook} in {args.stage}.")
    if args.connection:
        print(f"PASS: {args.stage} model maps to {args.connection} with Workspace identity and SSO off.")
        print("SQL read access isn't tested. Check the pipeline refresh and report.")


if __name__ == "__main__":
    main()

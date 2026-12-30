"""Review and apply the dedicated Fabric Git connection, never the release app.

Run create, repair, rotate or destroy from the clone root. The Git reader identity
must already exist. No passwords are read from or written to Terraform state.
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from uuid import UUID

import requests
from azure.core.exceptions import AzureError, ClientAuthenticationError
from azure.identity import AzureCliCredential, ClientSecretCredential


READER = Path(__file__).resolve().parents[1] / "infra/terraform/git-reader"
CONNECTION = READER / "connection"
GRAPH = "https://graph.microsoft.com"


def output(directory, name):
    return json.loads(subprocess.check_output(
        ["terraform", f"-chdir={directory}", "output", "-json", name]))


def current_version(reader):
    state = json.loads(subprocess.check_output(
        ["terraform", "show", "-json"], cwd=CONNECTION))
    resources = state.get("values", {}).get("root_module", {}).get("resources", [])
    for resource in resources:
        if resource["address"] != "fabric_connection.git":
            continue
        connection = resource["values"]
        credentials = connection["credential_details"]["service_principal_credentials"]
        if (connection["display_name"] != reader["name"]
                or credentials["client_id"] != reader["client_id"]
                or credentials["tenant_id"] != reader["tenant_id"]):
            raise SystemExit("STOP: The saved connection doesn't belong to this Git reader.")
        return credentials["client_secret_wo_version"]
    raise SystemExit("STOP: No saved connection. Check Fabric and the original state first.")


def review(action, reader, generation, plan_path):
    env = dict(os.environ, TF_VAR_reader=json.dumps(reader), TF_VAR_generation=str(generation),
               TF_VAR_git_reader_secret="unused-during-plan")
    flags = ["-destroy"] if action == "destroy" else []
    subprocess.run(["terraform", "plan", "-input=false", *flags, f"-out={plan_path}"],
                   cwd=CONNECTION, env=env, check=True)
    plan = json.loads(subprocess.check_output(
        ["terraform", "show", "-json", plan_path], cwd=CONNECTION))
    changes = {item["address"]: item["change"]["actions"]
               for item in plan.get("resource_changes", []) if item["change"]["actions"] != ["no-op"]}
    expected = {
        "create": {"fabric_connection.git": ["create"],
                   "fabric_connection_role_assignment.runner": ["create"]},
        "repair": {"fabric_connection_role_assignment.runner": ["create"]},
        "rotate": {"fabric_connection.git": ["update"]},
        "destroy": {"fabric_connection.git": ["delete"],
                    "fabric_connection_role_assignment.runner": ["delete"]},
    }
    # Terraform can preserve the original TF_VAR string in saved-plan JSON.
    if (changes != expected[action] or plan["variables"]["reader"]["value"] != reader
            or str(plan["variables"]["generation"]["value"]) != str(generation)):
        raise SystemExit("STOP: Unexpected plan. Check the reader inputs and original state.")
    print(f"{action}: {reader['name']} for {reader['url']}")
    print(f"Release service principal: {reader['runner_object_id']}")
    if input(f"Type {action} to apply this plan: ").strip() != action:
        raise SystemExit("Cancelled. No credential requested or plan applied.")


def reader_app(reader):
    app = str(UUID(reader["application_id"]))
    url = f"{GRAPH}/v1.0/applications/{app}"
    token = AzureCliCredential(tenant_id=reader["tenant_id"]).get_token(GRAPH + "/.default")
    headers = {"Authorization": "Bearer " + token.token}
    response = requests.get(url, params={"$select": "appId,displayName,passwordCredentials"},
                            headers=headers, timeout=30, allow_redirects=False)
    if response.status_code != 200:
        raise SystemExit(f"STOP: Can't verify the Git reader (HTTP {response.status_code}).")
    application = response.json()
    if application["appId"] != reader["client_id"] or application["displayName"] != reader["name"]:
        raise SystemExit("STOP: Wrong app. Review the reader in Entra.")
    return url, headers, application["passwordCredentials"]


def issue(url, headers, generation):
    label = f"Caldova Git reader v{generation}"
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    print(f"Requesting {label}. If interrupted, check this label in Entra before retrying.",
          flush=True)
    response = requests.post(url + "/addPassword", headers=headers, timeout=30,
                             allow_redirects=False, json={"passwordCredential": {
                                 "displayName": label,
                                 "endDateTime": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
                             }})
    if response.status_code != 200:
        raise SystemExit(f"STOP: Credential not confirmed (HTTP {response.status_code}). "
                         "Check the Git reader in Entra before retrying.")
    result = response.json()
    if not result.get("secretText"):
        raise SystemExit("STOP: No credential returned. Review the Git reader in Entra.")
    expiry = datetime.fromisoformat(result["endDateTime"]).astimezone()
    print(f"Secret ID: {UUID(result['keyId'])}. Expires: {expiry.isoformat()}.", flush=True)
    return result["secretText"]


def wait_for_reader(reader, secret):
    path = urlsplit(reader["url"]).path.strip("/").split("/")
    if len(path) != 4 or path[2] != "_git":
        raise SystemExit("STOP: Check the reader's repository URL. No Fabric apply started.")
    org, project, _, repo = path
    url = f"https://dev.azure.com/{org}/{project}/_apis/git/repositories/{repo}"
    with ClientSecretCredential(reader["tenant_id"], reader["client_id"], secret) as credential:
        for delay in (0, 5, 10, 20, 30, 45, 60):
            if delay:
                print(f"Waiting for {reason}. Retrying the same reader in {delay}s.", flush=True)
                time.sleep(delay)
            try:
                token = credential.get_token("https://app.vssps.visualstudio.com/.default")
            except ClientAuthenticationError as exc:
                if not any(code in str(exc) for code in ("AADSTS7000215", "AADSTS700016")):
                    raise SystemExit("STOP: Entra rejected the reader. No Fabric apply started.") from None
                reason = "Entra to recognize the new credential"
                continue
            response = requests.get(url, params={"api-version": "7.1"}, timeout=15,
                                    headers={"Authorization": "Bearer " + token.token},
                                    allow_redirects=False)
            if response.status_code == 200:
                if "Caldova Git Reader " + str(UUID(response.json()["id"])) != reader["name"]:
                    raise SystemExit("STOP: Repository ID mismatch. No Fabric apply started.")
                return
            reason = f"Azure Repos read access (HTTP {response.status_code})"
            if response.status_code not in (401, 403, 404):
                break
    raise SystemExit(f"STOP: Couldn't confirm {reason}. No Fabric apply started. "
                     "Check the reader and its grant before retrying. See SETUP.md.")


def apply_diagnostic(stdout):
    # Provider messages can contain credentials. Only report known resource names and status codes.
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "diagnostic" or event.get("@level") != "error":
            continue
        diagnostic = event["diagnostic"]
        address = diagnostic.get("address")
        if address not in ("fabric_connection.git", "fabric_connection_role_assignment.runner"):
            address = "Terraform"
        status = re.search(r"(?i)\b(?:HTTP|status(?: code)?)[: ]+([45]\d\d)\b",
                           diagnostic.get("detail", ""))
        return address + (f" (HTTP {status[1]})" if status else "")
    return "Terraform"


def run(action):
    if any(k.startswith(("TF_LOG", "TF_CLI_ARGS", "TF_VAR_")) or k in
           ("TF_DATA_DIR", "TF_WORKSPACE", "TF_REATTACH_PROVIDERS") for k in os.environ):
        raise SystemExit("STOP: Use a clean terminal without Terraform overrides or tracing.")
    reader = output(READER, "reader")
    generation = 1 if action == "create" else current_version(reader)
    needs_secret = action in ("create", "rotate")
    if needs_secret:
        url, headers, keys = reader_app(reader)
        labels = {key.get("displayName") for key in keys}
        if action == "create" and keys:
            raise SystemExit("STOP: An earlier attempt exists. Review the reader in Entra.")
        if action == "rotate":
            generation += 1
            if f"Caldova Git reader v{generation}" in labels:
                print("An earlier rotation may have reached Fabric. Keep existing keys.")
                if input("Type recover to use a new version: ").strip() != "recover":
                    raise SystemExit("Cancelled. No credential requested or plan applied.")
                while f"Caldova Git reader v{generation}" in labels:
                    generation += 1
    with tempfile.TemporaryDirectory(dir=CONNECTION / ".terraform") as directory:
        plan = str(Path(directory) / "connection.tfplan")
        review(action, reader, generation, plan)
        # A saved plan omits ephemeral inputs. Only a connection write needs a real key.
        secret = issue(url, headers, generation) if needs_secret else "unused-no-connection-write"
        if needs_secret:
            wait_for_reader(reader, secret)
        result = subprocess.run(["terraform", "apply", "-json", "-input=false", plan], cwd=CONNECTION,
                                env=dict(os.environ, TF_VAR_git_reader_secret=secret),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise SystemExit(f"STOP: Apply not confirmed at {apply_diagnostic(result.stdout)}. "
                         "Check Terraform state, the Fabric connection "
                         "and Entra credential labels before retrying. Don't remove a working key.")
    if action != "destroy":
        print(f"Fabric Git connection ID: {UUID(output(CONNECTION, 'connection_id'))}")
        print("Run the manual Git setup on dev, then verify the baseline before retiring any key.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "repair", "rotate", "destroy"])
    try:
        run(parser.parse_args().action)
    except (AzureError, requests.RequestException, OSError, subprocess.CalledProcessError,
            KeyError, ValueError) as exc:
        sys.exit(f"STOP: {type(exc).__name__}. Check the original state and Git reader in "
                 "Entra before retrying. Don't remove a working key.")

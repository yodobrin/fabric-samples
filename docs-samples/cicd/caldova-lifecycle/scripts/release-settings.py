"""Print the connection settings or release variables for the Caldova sample.

Run `python scripts/release-settings.py` from the clone root. `az account show`
reads the selected subscription and signed-in user. `terraform output` reads
the tenant and release app from the Fabric setup. Use --from-terraform
infra/terraform for an in-clone setup. For pipeline variables, Git checks
the feature commit against dev on origin. No files or resources are changed.
"""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import UUID


def read(*command):
    try:
        return json.loads(subprocess.check_output(command))
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        if command[0] == "terraform":
            if command[-1] == "pipeline_id":
                raise ValueError("Can't read the Azure pipeline ID. Restore the original CI state. "
                                 "For a pipeline managed outside Terraform, use --pipeline instead.") from exc
            raise ValueError(f"Can't read {command[-1]} from {command[1]}. "
                             "Check the original Terraform folder and state.") from exc
        raise ValueError("Can't read the Azure CLI account. Check your sign-in.") from exc


def identifier(value, label):
    try:
        return str(UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"Missing or invalid {label}.") from exc


def output(directory, name):
    return read("terraform", f"-chdir={directory}", "output", "-json", name)


def settings(directory):
    az = shutil.which("az")
    if not az or not shutil.which("terraform"):
        raise ValueError("Install Azure CLI and Terraform and check your PATH.")
    account = read(az, "account", "show", "-o", "json")
    tenant = identifier(output(directory, "runner_tenant_id"), "Fabric tenant ID")
    if (account["user"]["type"] != "user"
            or identifier(account["tenantId"], "Azure CLI tenant ID") != tenant):
        raise ValueError("Sign in as yourself in the Fabric tenant.")
    subscription = identifier(account["id"], "subscription ID")
    if account["state"] != "Enabled" or subscription == tenant:
        raise ValueError("Select an enabled Azure subscription in the Fabric tenant.")
    values = {
        "dev_operator": account["user"]["name"],
        "runner_tenant_id": tenant,
        "runner_client_id": identifier(output(directory, "runner_client_id"), "release app client ID"),
        "subscription_id": subscription,
        "subscription_name": account["name"],
    }
    if not all(isinstance(value, str) and value.strip() for value in values.values()):
        raise ValueError("Check the signed-in user and subscription name in Azure CLI.")
    return values


def starting_commit():
    if not Path("sample-manifest.json").is_file():
        raise ValueError("Run from the root of your private Caldova clone.")
    try:
        remote = subprocess.check_output(
            ["git", "ls-remote", "--heads", "origin", "refs/heads/dev",
             "refs/heads/feature/aged-recalls"], text=True)
        parents = subprocess.check_output(
            ["git", "rev-list", "-1", "--parents", "refs/remotes/origin/feature/aged-recalls"],
            text=True).split()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("Check your Git access and run git fetch origin in the clone.") from exc
    refs = {ref: sha for sha, ref in (line.split() for line in remote.splitlines())}
    base = refs.get("refs/heads/dev", "")
    tip = refs.get("refs/heads/feature/aged-recalls")
    if not re.fullmatch("[0-9a-f]{40}", base) or parents != [tip, base]:
        raise ValueError("Run git fetch origin and repeat the part 2 comparison. "
                         "The feature must be one commit directly on the current dev branch.")
    return base


def pipeline_settings(directory):
    workspaces = output(directory, "workspace_ids")
    if not isinstance(workspaces, dict):
        raise ValueError("Check the workspace_ids output from the Fabric setup.")
    values = {
        "dev_id": identifier(workspaces.get("Dev"), "Dev workspace ID"),
        "test_id": identifier(workspaces.get("Test"), "Test workspace ID"),
        "prod_id": identifier(workspaces.get("Production"), "Production workspace ID"),
        "pipeline_id": identifier(output(directory, "deployment_pipeline_id"), "Fabric pipeline ID"),
    }
    if len(set(values.values())) != len(values) or str(UUID(int=0)) in values.values():
        raise ValueError("Use distinct, nonzero workspace and Fabric deployment pipeline IDs.")
    values["base"] = starting_commit()
    return values


def hcl(value):
    # Keep Terraform template markers literal inside quoted strings.
    return json.dumps(value, ensure_ascii=False).replace("{", r"\u007b")


def release_block(values):
    pipeline = output("infra/terraform/azure-devops-ci", "pipeline_id")
    if type(pipeline) is not int or pipeline < 1:
        raise ValueError("Check the original Azure Pipelines Terraform state.")
    print(f"Azure pipeline ID: {pipeline}. Confirm it matches the connection setup.", file=sys.stderr)
    print("Independent Production approver (Azure DevOps account or group): ", end="", file=sys.stderr)
    try:
        approver = input().strip()
    except EOFError as exc:
        raise ValueError("Enter the Production approver.") from exc
    if not approver.strip(", \t"):
        raise ValueError("Enter the Production approver.")
    print("release = {")
    for key, value in values.items():
        print(f"  {key} = {hcl(value)}")
    print(f"  approvers = {hcl(approver)}")
    print("  enabled = false")
    print("}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pipeline", action="store_true",
                      help="Print name=value pairs for Azure Pipelines or GitHub Actions.")
    mode.add_argument("--release-block", action="store_true",
                      help="Print the release block for a Terraform-managed Azure pipeline.")
    parser.add_argument("--from-terraform", default="../caldova-infra", metavar="DIR",
                        help="Fabric Terraform directory (default: ../caldova-infra).")
    args = parser.parse_args()
    try:
        if args.pipeline or args.release_block:
            values = pipeline_settings(args.from_terraform)
            if args.release_block:
                release_block(values)
            else:
                for key, value in values.items():
                    print(f"CALDOVA_{key.upper()}={value}")
                print("CALDOVA_ENABLED=false")
            return
        values = settings(args.from_terraform)
    except (KeyError, TypeError):
        sys.exit("STOP: Incomplete Azure account. Check your sign-in and subscription.")
    except ValueError as exc:
        sys.exit(f"STOP: {exc}")
    for key, value in values.items():
        print(key, "=", hcl(value))


if __name__ == "__main__":
    main()

"""Print the five Azure release settings to review before copying into terraform.tfvars.

Run `python scripts/release-settings.py` from the clone root. `az account show`
reads the selected subscription and signed-in user. `terraform output` reads
the tenant and release app from the Fabric setup. Use --from-terraform
infra/terraform for an in-clone setup. No files or resources are changed.
"""

import argparse
import json
import shutil
import subprocess
import sys
from uuid import UUID


def read(*command):
    try:
        return json.loads(subprocess.check_output(command))
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        if command[0] == "terraform":
            raise ValueError(f"Can't read {command[-1]}. Check the Fabric Terraform folder "
                             "and outputs. For a team-provided app, use the manual values.") from exc
        raise ValueError("Can't read the Azure CLI account. Check your sign-in.") from exc


def identifier(value, label):
    try:
        return str(UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"Missing or invalid {label}.") from exc


def settings(directory):
    def output(name):
        return read("terraform", f"-chdir={directory}", "output", "-json", name)

    az = shutil.which("az")
    if not az or not shutil.which("terraform"):
        raise ValueError("Install Azure CLI and Terraform and check your PATH.")
    account = read(az, "account", "show", "-o", "json")
    tenant = identifier(output("runner_tenant_id"), "Fabric tenant ID")
    if (account["user"]["type"] != "user"
            or identifier(account["tenantId"], "Azure CLI tenant ID") != tenant):
        raise ValueError("Sign in as yourself in the Fabric tenant.")
    subscription = identifier(account["id"], "subscription ID")
    if account["state"] != "Enabled" or subscription == tenant:
        raise ValueError("Select an enabled Azure subscription in the Fabric tenant.")
    values = {
        "dev_operator": account["user"]["name"],
        "runner_tenant_id": tenant,
        "runner_client_id": identifier(output("runner_client_id"), "release app client ID"),
        "subscription_id": subscription,
        "subscription_name": account["name"],
    }
    if not all(isinstance(value, str) and value.strip() for value in values.values()):
        raise ValueError("Check the signed-in user and subscription name in Azure CLI.")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-terraform", default="../caldova-infra", metavar="DIR",
                        help="Fabric Terraform directory (default: ../caldova-infra).")
    args = parser.parse_args()
    try:
        values = settings(args.from_terraform)
    except (KeyError, TypeError):
        sys.exit("STOP: Incomplete Azure account. Check your sign-in and subscription.")
    except ValueError as exc:
        sys.exit(f"STOP: {exc}")
    for key, value in values.items():
        # Keep Terraform template markers literal inside quoted strings.
        print(key, "=", json.dumps(value, ensure_ascii=False).replace("{", r"\u007b"))


if __name__ == "__main__":
    main()

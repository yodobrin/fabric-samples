"""Prepare the Azure Repos inputs for Terraform without creating cloud resources.

Run `python scripts/prepare-terraform.py` from the pushed clone on lab/start
or dev. `git ls-remote` checks that origin has your commit. `az account show`
identifies the tenant. Confirm both before entering your capacity and names.
The command creates ../caldova-infra beside the clone. Keep it private.
In part 3, --git-reader prepares a separate set of inputs from origin and
the existing Fabric outputs. It doesn't create another Fabric environment.
"""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import UUID


SOURCE = Path(__file__).resolve().parents[1] / "infra" / "terraform"


def repository(url, branch):
    remote = urlsplit(url)
    parts = [unquote(part) for part in remote.path.strip("/").split("/")]
    if (
        remote.scheme != "https" or remote.hostname != "dev.azure.com"
        or remote.password is not None or remote.query or remote.fragment
        or len(parts) != 4 or parts[2] != "_git"
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*", parts[0])
        or any(not part.strip() or "/" in part for part in parts)
    ):
        raise SystemExit("Use the Azure Repos HTTPS clone URL on dev.azure.com without a token.")
    return dict(provider="AzureDevOps", organization=parts[0], project=parts[1],
                repository=parts[3], branch=branch)


def read(*args):
    return subprocess.check_output(args, text=True).strip()


def prepare_reader(directory):
    if not Path("sample-manifest.json").is_file() or read("git", "rev-parse", "--show-prefix"):
        raise SystemExit("Run from the root of the private Caldova clone.")
    if read("git", "branch", "--show-current") != "dev":
        raise SystemExit("Prepare the reader from dev, not the exercise branch.")
    git = repository(read("git", "remote", "get-url", "origin"), "dev")
    reader = SOURCE / "git-reader"
    if any(reader.glob("*.tfstate*")) or any(reader.glob("*.tfvars*")):
        raise SystemExit("Existing Git reader setup. Use the original inputs and state.")
    values = {key: git[key] for key in ("organization", "project", "repository")}
    for key, name in (("tenant_id", "runner_tenant_id"), ("runner_object_id", "runner_object_id")):
        try:
            value = UUID(read("terraform", f"-chdir={directory}", "output", "-raw", name))
        except (ValueError, subprocess.CalledProcessError) as exc:
            raise SystemExit(f"Can't read {name} from {directory}. Use --from-terraform "
                             "with the original Fabric setup directory and state.") from exc
        if not value.int:
            raise SystemExit(f"Missing {name} from the Fabric setup.")
        values[key] = str(value)
    with (reader / "terraform.tfvars.json").open("x", encoding="utf-8") as target:
        json.dump(values, target, indent=2)
    print("Review infra/terraform/git-reader/terraform.tfvars.json. No resources created.")


def main():
    root = Path.cwd()
    target = root.parent / "caldova-infra"
    if not (root / "sample-manifest.json").is_file() or read("git", "rev-parse", "--show-prefix"):
        raise SystemExit("Run from the root of the private Caldova clone.")
    if target.exists() or any((root / "infra/terraform").glob("*.tfstate*")):
        raise SystemExit("Existing setup found. Check the original Terraform directory and state first.")
    branch = read("git", "branch", "--show-current")
    if branch not in ("lab/start", "dev"):
        raise SystemExit("Start from lab/start or dev, not a feature branch.")
    if read("git", "status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("Tracked files changed. Review git status before preparing the import.")
    git = repository(read("git", "remote", "get-url", "origin"), branch)
    head = read("git", "rev-parse", "HEAD")
    ref = f"refs/heads/{branch}"
    if read("git", "ls-remote", "--heads", "origin", ref) != f"{head}\t{ref}":
        raise SystemExit("The remote branch must match your local commit. Check the initial push.")
    az = shutil.which("az")
    if not az:
        raise SystemExit("Azure CLI not found. Install it and check that az is on PATH.")
    try:
        tenant = str(UUID(read(az, "account", "show", "--query", "tenantId", "-o", "tsv")))
    except ValueError as exc:
        raise SystemExit("Azure CLI didn't return a valid tenant. Check your sign-in.") from exc
    print(f"Azure CLI tenant: {tenant}")
    print(f"Dev source: {git['organization']}/{git['project']}/{git['repository']} "
          f"on {branch} at /workspace ({head})")
    print("If the tenant or source is wrong, press Ctrl+C.")
    capacity = input("Existing Fabric capacity name: ").strip()
    prefix = input("Unique name prefix for the practice environment: ").strip()
    if not capacity or not prefix:
        raise SystemExit("Enter both a capacity name and a unique prefix.")
    names = {}
    for role in ("Dev", "Preview", "Test", "Production"):
        default = f"{prefix} {role}"
        names[role] = input(f"{role} workspace [{default}]: ").strip() or default
    if len({name.casefold() for name in names.values()}) != len(names):
        raise SystemExit("Choose a different name for each workspace.")
    if not names["Preview"].endswith(" Preview"):
        raise SystemExit("Use '<prefix> Preview' so the branch-out notebook recognizes the workspace.")

    variables = dict(tenant_id=tenant, capacity_name=capacity, name_prefix=prefix,
                     workspace_names=names, dev_git=git)
    target.mkdir(mode=0o700)
    for name in ("main.tf", ".terraform.lock.hcl", ".gitignore"):
        shutil.copyfile(SOURCE / name, target / name)
    (target / "terraform.tfvars.json").write_text(json.dumps(variables, indent=2) + "\n")
    print(f"Prepared {target}. No resources created. Keep this directory private for cleanup.")


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--git-reader", action="store_true")
        parser.add_argument("--from-terraform")
        args = parser.parse_args()
        if args.git_reader:
            prepare_reader(args.from_terraform or "../caldova-infra")
        elif args.from_terraform:
            parser.error("--from-terraform requires --git-reader")
        else:
            main()
    except FileNotFoundError as exc:
        raise SystemExit(f"Required tool or file not found: {exc.filename}") from exc
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"{exc.cmd[0]} failed. Check your sign-in and repository access.") from exc

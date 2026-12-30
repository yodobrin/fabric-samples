"""Validate the sample and the proposed Git change without deploying it.

`python scripts/ci.py` checks item references, the report card, unit tests
and Spark results. In a standalone clone, `--base <commit>` also compares
HEAD with the specified ancestor to check the PR scope. The release job
adds `--release` to check squash history and write release.json.
"""

import argparse
import json
import subprocess
import sys

import yaml
from scope_check import MODEL, ROOT, WORKSPACE, reviewed, solution


def check_links(configured):
    folders = list(WORKSPACE.glob("*/.platform"))
    if not configured:
        folders += list((ROOT / "templates/presentation").glob("*/.platform"))
    names = {}
    for path in folders:
        item = json.loads(path.read_text())
        meta = item["metadata"]
        key = item["config"]["logicalId"]
        if key in names or path.parent.name != f"{meta['displayName']}.{meta['type']}":
            raise ValueError(f"Duplicate logical ID or wrong metadata: {path}")
        names[key] = path.parent.name
    for path in folders:
        folder = path.parent
        if folder.suffix == ".DeploymentPlan":
            groups = yaml.safe_load((folder / "plan.yml").read_text())["groups"]
            for group in groups:
                if group["logicalId"] not in names:
                    raise ValueError(f"Missing item for {group['name']}")
                for action in group.get("postActions", []):
                    if not names.get(action["job"]["logicalId"], "").endswith(".Notebook"):
                        raise ValueError(f"Missing notebook for {action['name']}")
        if folder.suffix == ".DataPipeline":
            pipeline = json.loads((folder / "pipeline-content.json").read_text())
            for activity in pipeline["properties"]["activities"]:
                notebook = activity["typeProperties"]["notebookId"]
                if not names.get(notebook, "").endswith(".Notebook"):
                    raise ValueError(f"Missing notebook for {activity['name']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="PR target or verified baseline commit")
    parser.add_argument("--release", action="store_true", help="Prepare a selective release")
    args = parser.parse_args()
    configured = (WORKSPACE / MODEL).is_dir()

    def run(*cmd):
        subprocess.run([sys.executable, *cmd], check=True, cwd=ROOT)

    run("scripts/validate-package.py", *(["--configured"] if configured else []))
    check_links(configured)
    solution.check_aging_card(WORKSPACE if configured else ROOT / "templates/presentation", solution.load())
    if args.release and (not args.base or not configured):
        parser.error("Release requires --base and a configured workspace.")
    if args.base:
        manifest = reviewed(args.base, release=args.release, compare=True)
        print("Changed workspace items:", manifest["items"])
    run("-m", "unittest", "discover", "-b", "-s", "tests")
    run("scripts/check-data.py")
    if args.release:
        (ROOT / "release.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

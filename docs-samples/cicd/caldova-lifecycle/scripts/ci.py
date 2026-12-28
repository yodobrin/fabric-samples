"""Validate the sample and the proposed Git change without deploying it.

`python scripts/ci.py` checks item references, the report card, unit tests
and Spark results. In a standalone clone, `--base <commit>` also compares
HEAD with the specified ancestor to check the PR scope. The release job
adds `--release` to require the Gold-only fix and write release.json.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import yaml
from release import GOLD, MODEL, REPORT, SELECTION

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "workspace"
VISUALS = Path(REPORT) / "definition/pages/caldovaRecallOverview/visuals"
NOTEBOOK = f"workspace/{GOLD}/notebook-content.py"
BOUNDARY = '"recall_initiation_date") > 90)'
CORRECTED = '"recall_initiation_date") >= 90)'


def git(*args):
    return subprocess.check_output(["git", *args], text=True, cwd=ROOT).strip()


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


def check_aging_card(folder):
    path = folder / VISUALS / "6cbf05bb0d702e43e206/visual.json"
    card = json.loads(path.read_text(encoding="utf-8"))
    visual = card["visual"]
    values, = visual["query"]["queryState"]["Values"]["projections"]
    measure = "Ongoing 90+ Days"
    table = "monthly_recall_summary"
    if (card["name"] != path.parent.name or visual["visualType"] != "multiRowCard"
            or values["field"] != {"Measure": {"Property": measure,
                                               "Expression": {"SourceRef": {"Entity": table}}}}
            or values["queryRef"] != f"{table}.{measure}"
            or values.get("displayName", measure) != measure
            or visual.get("isHidden") or card.get("isHidden")):
        raise ValueError("The existing card must show Ongoing 90+ Days.")


def check_exercise(base, paths):
    if paths != [NOTEBOOK]:
        raise ValueError(f"Expected only the Gold notebook. Review: {paths}")
    original = subprocess.check_output(["git", "show", f"{base}:{NOTEBOOK}"], cwd=ROOT)
    current = subprocess.check_output(["git", "show", f"HEAD:{NOTEBOOK}"], cwd=ROOT)
    if (original.count(BOUNDARY.encode()) != 1
            or current != original.replace(BOUNDARY.encode(), CORRECTED.encode())
            or git("diff", "--summary", base, "HEAD", "--", NOTEBOOK)):
        raise ValueError("Change only the Gold comparison from > 90 to >= 90.")
    if git("log", "--full-history", "--format=%H", f"{base}..HEAD", "--", f"workspace/{MODEL}"):
        raise ValueError("Unexpected semantic model changes in the feature history.")


def changed(base, *, release=False):
    from fabric_cicd import get_changed_items

    if Path(git("rev-parse", "--show-toplevel")) != ROOT:
        raise ValueError("Compare revisions only in the standalone private sample repo.")
    base = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    if git("merge-base", base, "HEAD") != base:
        raise ValueError("The comparison base must be an ancestor of this revision.")
    if git("status", "--porcelain", "--", "workspace"):
        raise ValueError("Commit workspace edits before comparing revisions.")
    if git("diff", "--no-renames", "--diff-filter=D", "--name-only", base, "HEAD", "--", "workspace"):
        raise ValueError("Deletions and renames require a separate review.")
    paths = git("diff", "--name-only", base, "HEAD").splitlines()
    if release or git("ls-tree", base, "--", f"workspace/{MODEL}/.platform"):
        check_exercise(base, paths)
    else:
        expected = {p.name for p in (ROOT / "templates/presentation").iterdir() if p.is_dir()}
        if (any(not p.startswith("workspace/") for p in paths)
                or {Path(p).parts[1] for p in paths} != expected):
            raise ValueError("Setup must add only the original presentation items.")
    folders = {Path(path).parts[1] for path in paths}
    candidates = set(get_changed_items(WORKSPACE, git_compare_ref=base))
    if candidates != folders:
        raise ValueError(f"Review Git changes {folders} vs fabric-cicd candidates {candidates}.")
    print("Changed workspace items:", sorted(folders))
    return folders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="PR target or verified baseline commit")
    parser.add_argument("--release", action="store_true", help="Prepare the 90-day release")
    args = parser.parse_args()
    configured = (WORKSPACE / MODEL).is_dir()
    enhanced = CORRECTED in (ROOT / NOTEBOOK).read_text(encoding="utf-8")

    def run(*cmd):
        subprocess.run([sys.executable, *cmd], check=True, cwd=ROOT)

    run("scripts/validate-package.py", *(["--configured"] if configured else []))
    check_links(configured)
    check_aging_card(WORKSPACE if configured else ROOT / "templates/presentation")
    if args.release and (not args.base or not configured or not enhanced):
        parser.error("Release requires --base and the configured 90-day correction.")
    if args.base:
        items = changed(args.base, release=args.release)
        if enhanced != (items == SELECTION):
            raise ValueError("Expected the original calculation for setup and the fix for review.")
    run("-m", "unittest", "discover", "-b", "-s", "tests")
    run("scripts/check-data.py", *(["--enhanced"] if enhanced else []))
    if args.release:
        manifest = {"commit": git("rev-parse", "HEAD"), "items": sorted(SELECTION)}
        (ROOT / "release.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

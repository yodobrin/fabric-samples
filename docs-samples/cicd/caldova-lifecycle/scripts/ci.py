"""Run the same offline checks in a checkout, Azure Pipelines or GitHub Actions."""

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


def aging_card():
    """Identify the new PBIR visual by its saved query, not its generated ID."""
    original = ROOT / "templates/presentation" / VISUALS
    current = WORKSPACE / VISUALS
    existing = {p.name for p in original.iterdir() if p.is_dir()}
    actual = {p.name for p in current.iterdir() if p.is_dir()}
    if not existing or not existing <= actual:
        raise ValueError("Missing original Recall Overview visuals.")
    if existing == actual:
        return None
    if len(actual - existing) != 1:
        raise ValueError("Review unexpected visuals on Recall Overview.")
    path = current / (actual - existing).pop() / "visual.json"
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
        raise ValueError("The copied card must show Ongoing 90+ Days.")
    return path.relative_to(ROOT).as_posix()


def check_exercise(base, paths, card):
    if not card or set(paths) != {NOTEBOOK, card}:
        raise ValueError(f"Expected the Gold calculation and a new report card. Review: {paths}")
    if git("ls-tree", base, "--", card):
        raise ValueError("The aging card must be new.")
    original = git("show", f"{base}:{NOTEBOOK}")
    start = original.index("        # F.sum(", original.index("# Tutorial: Ongoing 90+ Days"))
    end = original.index('\n', original.index(').alias("aged_recall_count"),', start))
    expected = original[:start] + original[start:end].replace("        # ", "        ") + original[end:]
    if git("show", f"HEAD:{NOTEBOOK}") != expected:
        raise ValueError("Uncomment only the marked Gold calculation.")
    if git("log", "--format=%H", f"{base}..HEAD", "--", f"workspace/{MODEL}/definition/expressions.tmdl"):
        raise ValueError("Preview source in history. Cherry-pick only the business commit onto dev.")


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
        check_exercise(base, paths, aging_card())
    else:
        expected = {p.name for p in (ROOT / "templates/presentation").iterdir() if p.is_dir()}
        if (any(not p.startswith("workspace/") for p in paths)
                or {Path(p).parts[1] for p in paths} != expected or aging_card()):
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
    enhanced = configured and aging_card() is not None

    def run(*cmd):
        subprocess.run([sys.executable, *cmd], check=True, cwd=ROOT)

    run("scripts/validate-package.py", *(["--configured"] if configured else []))
    check_links(configured)
    run("-m", "unittest", "discover", "-b", "-s", "tests")
    run("scripts/check-data.py", *(["--enhanced"] if enhanced else []))
    if args.release and (not args.base or not enhanced):
        parser.error("Release requires --base and the configured 90-day change.")
    if args.base:
        items = changed(args.base, release=args.release)
        if args.release:
            if items != SELECTION:
                raise ValueError(f"Review missing or extra items: {sorted(SELECTION ^ items)}")
            manifest = {"commit": git("rev-parse", "HEAD"), "items": sorted(SELECTION)}
            (ROOT / "release.json").write_text(json.dumps(manifest, indent=2) + "\n")
            print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

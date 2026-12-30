"""Derive a selective release from a clean standalone checkout, never from a file list supplied by a PR."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests import solution

WORKSPACE = ROOT / "workspace"
MODEL = "Caldova_Recall_Model.SemanticModel"


def git(*args):
    return subprocess.check_output(["git", *args], text=True, cwd=ROOT).strip()


def reviewed(base, *, release=False, compare=False):
    if Path(git("rev-parse", "--show-toplevel")) != ROOT:
        raise ValueError("Compare revisions only in the standalone private sample repo.")
    if release and not re.fullmatch("[0-9a-f]{40}", base):
        raise ValueError("Use the full initial CALDOVA_BASE commit ID.")
    anchor = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    head = git("rev-parse", "HEAD")
    if git("merge-base", anchor, head) != anchor or anchor == head:
        raise ValueError("The comparison base must be an earlier ancestor of this revision.")
    if git("status", "--porcelain", "--", "workspace", solution.CONTRACT):
        raise ValueError("Commit workspace and test edits before comparing revisions.")
    base = anchor
    if release:
        if git("rev-list", "--merges", f"{anchor}..HEAD"):
            raise ValueError("Squash each reviewed pull request into dev.")
        base = git("rev-parse", "HEAD^1")
    paths = git("diff", "--name-only", "--no-renames", base, head).splitlines()
    folders = {Path(path).parts[1] for path in paths if path.startswith("workspace/")}
    spec = solution.load()
    if release or git("ls-tree", base, "--", f"workspace/{MODEL}/.platform"):
        if git("diff", "--summary", "--no-renames", base, head):
            raise ValueError("Additions, mode changes, deletions and renames require separate review.")
        if git("log", "--full-history", "--format=%H", f"{base}..HEAD", "--", f"workspace/{MODEL}"):
            raise ValueError("Unexpected semantic model changes in the feature history.")

        def previous(path):
            return subprocess.check_output(["git", "show", f"{base}:{path}"], cwd=ROOT, text=True)

        solution.check_change(paths, previous, spec)
        if release and (base == anchor) != (spec["target"] == "test"):
            raise ValueError("The first release after setup must be the Test-only rehearsal.")
    else:
        expected = {p.name for p in (ROOT / "templates/presentation").iterdir() if p.is_dir()}
        if (any(not p.startswith("workspace/") for p in paths) or folders != expected
                or git("diff", "--no-renames", "--diff-filter=D", "--name-only", base, head)):
            raise ValueError("Setup must add only the original presentation items.")
    if not folders:
        raise ValueError("No workspace items selected.")
    for folder in folders:
        metadata = json.loads((WORKSPACE / folder / ".platform").read_bytes())["metadata"]
        if folder != f"{metadata['displayName']}.{metadata['type']}":
            raise ValueError(f"Item identity mismatch: {folder}")
    if compare:
        from fabric_cicd import get_changed_items
        candidates = set(get_changed_items(WORKSPACE, git_compare_ref=base))
        if candidates != folders:
            raise ValueError(f"Review Git changes {folders} vs fabric-cicd candidates {candidates}.")
    manifest = {"commit": head, "parent": base, "anchor": anchor, "items": sorted(folders),
                "target": spec["target"], "state": spec["state"], "expected": spec["expected"]}
    if release and os.getenv("CALDOVA_EXPERIMENT_PLAN"):
        plan_id = UUID(os.environ["CALDOVA_EXPERIMENT_PLAN"])
        if not plan_id.int or folders != {solution.GOLD} or spec["state"] != "feature":
            raise ValueError("The Test plan experiment requires the reviewed Gold fix and a Test plan ID.")
        manifest.update(target="test", testPlan=str(plan_id))
    return manifest

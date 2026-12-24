"""Rehearse the feature and release selection locally, with no remote or tenant."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main():
    if (ROOT / "workspace/Caldova_Recall_Model.SemanticModel").exists():
        raise SystemExit("Start the rehearsal from the unconfigured sample.")
    with TemporaryDirectory() as directory:
        repo = Path(directory)
        for name in ("workspace", "templates", "examples", "scripts", "tests", ".github"):
            shutil.copytree(ROOT / name, repo / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("sample-manifest.json", ".gitignore", "azure-pipelines.yml"):
            shutil.copyfile(ROOT / name, repo / name)

        def run(*args):
            subprocess.run(args, cwd=repo, check=True)

        def commit(message):
            run("git", "add", "workspace")
            run("git", "-c", "user.name=Caldova", "-c", "user.email=local@example.invalid",  # pii-allow
                "-c", "commit.gpgSign=false", "commit", "-qm", message)

        run("git", "init", "-q", "-b", "dev")
        run("git", "add", ".")
        commit("Portable practice items")
        run(sys.executable, "scripts/configure-presentation.py",
            "--warehouse-id", "00000000-0000-0000-0000-000000000001",
            "--warehouse-sql-endpoint", "example.datawarehouse.fabric.microsoft.com")
        run(sys.executable, "scripts/validate-package.py", "--configured")
        commit("Configured practice baseline")
        run(sys.executable, "scripts/ci.py", "--base", "HEAD^1")
        run("git", "switch", "-qc", "preview/owner")
        run(sys.executable, "scripts/configure-presentation.py", "--preview-source-only",
            "--warehouse-id", "00000000-0000-0000-0000-000000000002",
            "--warehouse-sql-endpoint", "preview.datawarehouse.fabric.microsoft.com")
        commit("Bind only Preview")
        # Replay the actual Fabric save in this throwaway repository, never the reader's copy.
        run("git", "apply", "-p2", "--directory=workspace", "tests/fixtures/reader-change.patch")
        gold = repo / "workspace/NB_Gold_Publish.Notebook/notebook-content.py"
        correct = gold.read_text()
        gold.write_text(correct.replace(">= 90", "> 90"))
        failure = subprocess.run([sys.executable, "scripts/check-data.py", "--enhanced"],
                                 cwd=repo, capture_output=True, text=True)
        if not failure.returncode or "AssertionError: Gold groups" not in failure.stderr:
            raise RuntimeError("Expected the 90-day boundary failure.\n" + failure.stderr)
        print("Expected failure: > 90 excluded recall A. Restoring >= 90.", flush=True)
        gold.write_text(correct)
        commit("Include recalls open exactly 90 days")
        run("git", "switch", "-qc", "feature/aged-recalls", "dev")
        run("git", "cherry-pick", "--no-commit", "preview/owner")
        commit("Review the calculation and card without Preview setup")
        run("git", "diff", "--exit-code", "preview/owner", "HEAD", "--", ".",
            ":(exclude)workspace/Caldova_Recall_Model.SemanticModel/definition/expressions.tmdl")
        run(sys.executable, "scripts/ci.py", "--release", "--base", "dev")
        items = json.loads((repo / "release.json").read_text())["items"]
        print(f"Offline rehearsal passed: {len(items)} selected items. No deployment.")


if __name__ == "__main__":
    main()

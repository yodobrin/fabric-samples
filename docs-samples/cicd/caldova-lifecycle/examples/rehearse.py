"""Rehearse the 90-day correction and release selection without deploying.

Run `python examples/rehearse.py` from an unconfigured sample with the CI
dependencies installed. It creates a temporary Git repository, demonstrates
the failing boundary case, applies the fix there, and checks that release.json
selects only the Gold notebook. It doesn't change your checkout or Fabric.
"""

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
        for name in ("workspace", "templates", "examples", "scripts", "tests", ".github", "infra"):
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
        run("git", "switch", "-qc", "feature/aged-recalls")
        failure = subprocess.run([sys.executable, "scripts/check-data.py", "--enhanced"],
                                 cwd=repo, capture_output=True, text=True)
        if not failure.returncode or "AssertionError: Gold groups" not in failure.stderr:
            raise RuntimeError("Expected the 90-day boundary failure.\n" + failure.stderr)
        print("Expected failure: > 90 excluded recall A. Applying the correction.", flush=True)
        gold = repo / "workspace/NB_Gold_Publish.Notebook/notebook-content.py"
        original = gold.read_bytes()
        if original.count(b"> 90)") != 1:
            raise RuntimeError("Expected a single strict comparison in the starting notebook.")
        gold.write_bytes(original.replace(b"> 90)", b">= 90)"))
        commit("Include recalls open exactly 90 days")
        run("git", "--no-pager", "diff", "--unified=0", "dev", "HEAD")
        run(sys.executable, "scripts/ci.py", "--base", "dev")
        run(sys.executable, "scripts/ci.py", "--release", "--base", "dev")
        items = json.loads((repo / "release.json").read_text())["items"]
        if items != ["NB_Gold_Publish.Notebook"]:
            raise RuntimeError(f"Unexpected release selection: {items}")
        print("Offline rehearsal passed: Gold notebook only. No deployment.")


if __name__ == "__main__":
    main()

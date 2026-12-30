"""Rehearse setup, the 90-day correction and a report layout release without deploying.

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
            run("git", "add", "workspace", "tests/solution.json")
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
        anchor = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        gold = repo / "workspace/NB_Gold_Publish.Notebook/notebook-content.py"
        contract = repo / "tests/solution.json"

        def release(branch, item, target):
            run(sys.executable, "scripts/ci.py", "--base", "dev")
            run("git", "switch", "-q", "dev")
            run("git", "-c", "user.name=Caldova", "-c", "user.email=local@example.invalid",  # pii-allow
                "merge", "-q", "--squash", branch)
            commit(branch)
            run(sys.executable, "scripts/ci.py", "--release", "--base", anchor)
            manifest = json.loads((repo / "release.json").read_text())
            if manifest["items"] != [item] or manifest["target"] != target or manifest["anchor"] != anchor:
                raise RuntimeError(f"Unexpected release manifest: {manifest}")

        run("git", "switch", "-qc", "setup/rehearsal")
        gold.write_text(gold.read_text().replace('run_mode = "full"\n',
                                                'run_mode = "full"\n# Verify the release path.\n'))
        contract.write_text(contract.read_text().replace('"production"', '"test"'))
        commit("Rehearse through Test")
        release("setup/rehearsal", "NB_Gold_Publish.Notebook", "test")
        run("git", "switch", "-qc", "feature/aged-recalls")
        failure = subprocess.run([sys.executable, "scripts/check-data.py", "--enhanced"],
                                 cwd=repo, capture_output=True, text=True)
        if not failure.returncode or "AssertionError: Gold groups" not in failure.stderr:
            raise RuntimeError("Expected the 90-day boundary failure.\n" + failure.stderr)
        print("Expected failure: > 90 excluded recall A. Applying the correction.", flush=True)
        original = gold.read_bytes()
        if original.count(b"> 90)") != 1:
            raise RuntimeError("Expected a single strict comparison in the starting notebook.")
        gold.write_bytes(original.replace(b"> 90)", b">= 90)"))
        commit("Include recalls open exactly 90 days")
        run(sys.executable, "examples/prepare-fix.py")
        commit("Test day 90")
        run("git", "--no-pager", "diff", "--unified=0", "dev", "HEAD")
        release("feature/aged-recalls", "NB_Gold_Publish.Notebook", "production")
        run("git", "switch", "-qc", "feature/layout")
        report = "Caldova_Drug_Recall_Overview.Report"
        card, = (repo / "workspace" / report).glob("definition/pages/*/visuals/6cbf*/visual.json")
        visual = json.loads(card.read_bytes())
        visual["position"]["width"] = 242
        card.write_text(json.dumps(visual, indent=2))
        tests = json.loads(contract.read_bytes())
        tests["cardPosition"] = visual["position"]
        contract.write_text(json.dumps(tests, indent=2))
        commit("Widen the aging card and check its layout")
        release("feature/layout", report, "production")
        print("Offline rehearsal passed: Test-only setup, Gold fix, then report only. No deployment.")


if __name__ == "__main__":
    main()

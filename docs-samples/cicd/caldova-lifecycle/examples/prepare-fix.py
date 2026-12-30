"""Add the day-90 regression case to the notebook change. Never stage or push."""

from pathlib import Path
import json
import shutil

root = Path(__file__).resolve().parents[1]
gold = root / "workspace/NB_Gold_Publish.Notebook/notebook-content.py"
tests = root / "tests/solution.json"
contract = json.loads(tests.read_bytes())
if (contract["target"], contract["state"]) != ("test", "baseline"):
    raise SystemExit("Start from the verified Test rehearsal. Review tests/solution.json.")
if gold.read_text(encoding="utf-8").count('"recall_initiation_date") >= 90)') != 1:
    raise SystemExit("Switch to the feature branch with the corrected notebook first.")
shutil.copyfile(root / "tests/day-90.json", tests)
print("Review git diff -- tests/solution.json before committing the regression test.")

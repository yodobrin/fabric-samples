"""Caldova-specific scope and regression checks, independent of the release provider."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "tests/solution.json"
GOLD = "NB_Gold_Publish.Notebook"
REPORT = "Caldova_Drug_Recall_Overview.Report"
NOTEBOOK = f"workspace/{GOLD}/notebook-content.py"
VISUALS = Path(REPORT) / "definition/pages/caldovaRecallOverview/visuals"
CARD = VISUALS / "6cbf05bb0d702e43e206/visual.json"
VISUAL = "workspace/" + CARD.as_posix()
QUERY = 'EVALUATE ROW("Open", [Ongoing Recalls], "Aged", [Ongoing 90+ Days])'
BOUNDARY = '"recall_initiation_date") > 90)'
CORRECTED = '"recall_initiation_date") >= 90)'
MARKER = 'run_mode = "full"\n'
COMMENT = "# Verify the release path.\n"


def load():
    spec = json.loads((ROOT / CONTRACT).read_bytes())
    keys = {"version", "target", "state", "expected"}
    if spec.get("state") == "feature":
        keys.add("day90")
        if "cardPosition" in spec:
            keys.add("cardPosition")
    if (set(spec) != keys or type(spec["version"]) is not int or spec["version"] != 1
            or spec["target"] not in ("test", "production")
            or spec["state"] not in ("baseline", "feature")
            or set(spec["expected"]) != {"Dev", "Test", "Production"}):
        raise ValueError("Check the version, target, state and stages in tests/solution.json.")
    for row in spec["expected"].values():
        if set(row) != {"[Open]", "[Aged]"} or any(type(n) is not int or n < 0 for n in row.values()):
            raise ValueError("Provide both expected card counts for every stage.")
    return spec


def check_change(paths, previous, spec):
    if set(paths) != {NOTEBOOK, CONTRACT} and set(paths) != {VISUAL, CONTRACT}:
        raise ValueError(f"Review scope: expected one solution change and {CONTRACT}, got {paths}.")
    old = json.loads(previous(CONTRACT))
    if VISUAL in paths:
        before = json.loads(previous(VISUAL))
        after = json.loads((ROOT / VISUAL).read_bytes())
        position = after.pop("position")
        original = before.pop("position")
        if (old["state"] != "feature" or old["target"] != "production"
                or spec != {**old, "cardPosition": position}
                or before != after or original == position or set(original) != set(position)
                or any(type(v) not in (int, float) for v in position.values())):
            raise ValueError("Change only the card layout and its cardPosition test; keep all regressions.")
        return

    original = previous(NOTEBOOK)
    current = (ROOT / NOTEBOOK).read_text(encoding="utf-8")
    if spec["target"] == "test":
        if (old["state"] != "baseline" or old["target"] != "production"
                or spec != {**old, "target": "test"} or original.count(MARKER) != 1
                or COMMENT in original or current != original.replace(MARKER, MARKER + COMMENT)):
            raise ValueError("Rehearsal: add only the release comment and change target to test.")
    elif (old["target"] != "test" or old["state"] != "baseline"
          or spec["state"] != "feature" or "day90" not in spec
          or original.count(BOUNDARY) != 1 or current != original.replace(BOUNDARY, CORRECTED)):
        raise ValueError("Change only the Gold comparison from > 90 to >= 90 and add the day-90 test.")


def check_aging_card(folder, spec=None):
    path = folder / CARD
    card = json.loads(path.read_bytes())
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
    if spec and "cardPosition" in spec and card["position"] != spec["cardPosition"]:
        raise ValueError("The aging card doesn't match its reviewed position.")

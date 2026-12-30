"""Exercise the validation notebook offline without a Spark session or Fabric calls."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import unittest
from unittest.mock import MagicMock


NOTEBOOK = (Path(__file__).resolve().parents[1] / "workspace"
            / "NB_Validate_Environment.Notebook" / "notebook-content.py")
SINK = "abfss://workspace@example.invalid/reports/validation.json"  # pii-allow: synthetic OneLake path


class ValidatorOutputTests(unittest.TestCase):
    def setUp(self):
        self.output = StringIO()
        self.utils = MagicMock()
        self.utils.runtime.context = {"currentWorkspaceId": "local"}
        self.utils.variableLibrary.getLibrary.return_value.ingest_window_start = "2024-10-01"
        self.utils.fs.put.return_value = True
        self.scope = {"notebookutils": self.utils, "spark": MagicMock()}

    def validate(self, **parameters):
        cells = re.split(r"^# CELL \*+\n", NOTEBOOK.read_text(encoding="utf-8"), flags=re.M)
        with redirect_stdout(self.output):
            exec(cells[0], self.scope)
            self.scope.update(parameters)
            for cell in cells[1:-1]:
                exec(cell, self.scope)
            # Keep the real gate and compare checks, replacing only data access and Spark work.
            self.scope.update(resolve_gate_role=lambda role, spec: spec,
                              fingerprint=self.fingerprint,
                              run_derivability=lambda bindings: self.scope["record"](
                                  "Derivability", "Gold from Silver", True, {}))
            exec(cells[-1], self.scope)

    def fingerprint(self, role, binding, keys):
        counts = self.scope["GATE_CONTRACT"]["expected_rows"]["2024-10-01"]
        return {"row_count": counts[role], "null_key_rows": 0, "blank_key_rows": 0,
                "duplicate_key_rows": 0, "source_modes": ["synthetic"]}

    def saved_report(self):
        self.utils.fs.put.assert_called_once()
        path, payload, overwrite = self.utils.fs.put.call_args.args
        self.assertEqual((path, overwrite), (SINK, True))
        return json.loads(payload)

    def test_interactive_pass_prints_only_pass(self):
        self.validate()
        self.assertEqual(self.output.getvalue(), "PASS\n")
        self.utils.notebook.exit.assert_not_called()
        self.utils.fs.put.assert_not_called()

    def test_sink_does_not_enable_exit(self):
        self.validate(REPORT_SINK=SINK, RETURN_REPORT="false")
        self.assertEqual(self.output.getvalue(), "PASS\n")
        self.utils.notebook.exit.assert_not_called()
        self.assertEqual(self.saved_report()["outcome"], "PASS")

    def test_automation_returns_the_same_full_report_as_the_sink(self):
        self.validate(RETURN_REPORT=True, REPORT_SINK=SINK)
        self.utils.notebook.exit.assert_called_once()
        report = json.loads(self.utils.notebook.exit.call_args.args[0])
        self.assertEqual(report, self.saved_report())
        self.assertEqual(report["outcome"], "PASS")
        self.assertEqual(report["summary"]["passed"], len(report["checks"]))
        self.assertIn("gold.summary", report["fingerprints"])
        self.assertEqual(self.output.getvalue(), "")

    def test_mismatch_saves_and_prints_all_checks_before_failing(self):
        self.utils.variableLibrary.getLibrary.return_value.ingest_window_start = "2024-11-01"
        with self.assertRaisesRegex(AssertionError, "MISMATCH"):
            self.validate(RETURN_REPORT=True, REPORT_SINK=SINK)
        report = json.loads(self.output.getvalue())
        self.assertEqual(report, self.saved_report())
        self.assertEqual(report["outcome"], "MISMATCH")
        self.assertEqual(report["summary"]["mismatches"], 3)
        self.assertEqual(report["checks"][-1]["group"], "Derivability")
        self.utils.notebook.exit.assert_not_called()

    def test_probe_error_takes_priority_without_losing_mismatches(self):
        self.utils.variableLibrary.getLibrary.return_value.ingest_window_start = "2024-11-01"
        probe = self.fingerprint

        def fail_bronze(role, binding, keys):
            if role == "bronze.raw":
                raise OSError("unreadable table")
            return probe(role, binding, keys)

        self.fingerprint = fail_bronze
        with self.assertRaisesRegex(RuntimeError, "VALIDATION ERROR"):
            self.validate()
        report = json.loads(self.output.getvalue())
        self.assertEqual(report["outcome"], "ERROR")
        self.assertEqual(report["summary"]["errors"], 1)
        self.assertEqual(report["summary"]["mismatches"], 2)
        self.assertIn("unreadable table", [c["detail"] for c in report["checks"]])
        self.utils.notebook.exit.assert_not_called()

    def test_compare_contract_error_preserves_diagnostics_even_when_save_fails(self):
        self.utils.fs.put.side_effect = OSError("write denied")
        with self.assertRaisesRegex(RuntimeError, "VALIDATION ERROR"):
            self.validate(MODE="compare", RETURN_REPORT=True, REPORT_SINK=SINK)
        report = json.loads(self.output.getvalue())
        self.assertEqual(report["outcome"], "ERROR")
        self.assertIn("baseline_fingerprints is empty", report["checks"][-1]["detail"])
        self.assertIn("write denied", report["sink_error"])
        self.utils.variableLibrary.getLibrary.assert_not_called()
        self.utils.notebook.exit.assert_not_called()

    def test_failed_save_blocks_an_otherwise_passing_run(self):
        self.utils.fs.put.return_value = False
        with self.assertRaisesRegex(RuntimeError, "REPORT_SINK"):
            self.validate(REPORT_SINK=SINK, RETURN_REPORT=True)
        report = json.loads(self.output.getvalue())
        self.assertIn("fs.put returned False", report.pop("sink_error"))
        self.assertEqual(report, self.saved_report())
        self.assertEqual(report["outcome"], "PASS")
        self.utils.notebook.exit.assert_not_called()


if __name__ == "__main__":
    unittest.main()

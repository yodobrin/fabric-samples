"""Exercise the feature-branch example offline, without changing the checkout."""

import ast
import base64
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
MODEL = "Caldova_Recall_Model.SemanticModel/definition"
REPORT = "Caldova_Drug_Recall_Overview.Report/report.json"
GOLD = "NB_Gold_Publish.Notebook/notebook-content.py"
BOOTSTRAP = "NB_Bootstrap_Warehouse.Notebook/notebook-content.py"
TABLE = "Caldova_Gold.Warehouse/dbo/Tables/monthly_recall_summary.sql"
MODEL_TABLE = f"{MODEL}/tables/monthly_recall_summary.tmdl"


class ChangeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for name in ("workspace", "templates", "scripts", "examples"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "sample-manifest.json", self.root / "sample-manifest.json")
        self.workspace = self.root / "workspace"

    def run_script(self, *args, success=True):
        result = subprocess.run(
            [sys.executable, *args], cwd=self.root, capture_output=True, text=True
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stderr

    def snapshot(self):
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for folder in ("workspace", "templates")
            for path in (self.root / folder).rglob("*") if path.is_file()
        }

    def test_requires_configured_presentation(self):
        (self.workspace / MODEL / "expressions.tmdl").unlink(missing_ok=True)
        before = self.snapshot()
        error = self.run_script("examples/apply-change.py", success=False)
        self.assertIn("configure-presentation.py", error)
        self.assertEqual(before, self.snapshot())

    def test_gold_write_is_transactional(self):
        source = (self.workspace / GOLD).read_text().split("def publish_summary", 1)[1]
        function = "def publish_summary" + source.split("\n(\n", 1)[0]
        scope = {"warehouse_connection": Mock()}
        exec(compile(function, GOLD, "exec"), scope)
        connection = scope["warehouse_connection"].return_value
        frame = Mock()
        frame.columns = ["month_start", "classification", "reason_category", "recall_count",
                         "affected_firm_count", "ongoing_recall_count", "latest_report_date"]
        row = ["2024-12-01", "Class I", "Category", 2, 1, 2, "2024-12-02"]
        if "aged_recall_count" in function:
            frame.columns.append("aged_recall_count")
            row.append(1)
        frame.take.return_value = [row, row]
        scope["publish_summary"](frame)
        connection.setAutoCommit.assert_called_once_with(False)
        connection.commit.assert_called_once()
        insert = connection.prepareStatement.return_value
        self.assertEqual(insert.executeUpdate.call_count, 2)
        insert.executeUpdate.side_effect = RuntimeError("write failed")
        with self.assertRaisesRegex(RuntimeError, "write failed"):
            scope["publish_summary"](frame)
        connection.rollback.assert_called_once()
        connection.commit.assert_called_once()
        self.assertEqual(connection.close.call_count, 2)

    def test_configured_and_enhanced_artifacts(self):
        # On an enhanced branch, inspect the actual edited files instead of
        # overwriting the presentation or applying the example twice.
        if not (self.workspace / MODEL / "expressions.tmdl").exists():
            self.run_script(
                "scripts/configure-presentation.py",
                "--warehouse-id", "00000000-0000-0000-0000-000000000001",
                "--warehouse-sql-endpoint", "example.datawarehouse.fabric.microsoft.com",
            )
        if "aged_recall_count" not in (self.workspace / GOLD).read_text(encoding="utf-8"):
            self.run_script("scripts/validate-package.py", "--configured")
            before = self.snapshot()
            self.run_script("examples/apply-change.py")
            after = self.snapshot()
            self.assertEqual(before.keys(), after.keys())
            self.assertEqual(
                {path for path in before if before[path] != after[path]},
                {f"workspace/{path}" for path in (GOLD, TABLE, BOOTSTRAP, MODEL_TABLE, REPORT)},
            )
        self.run_script("scripts/validate-package.py", "--configured")
        self.check_bootstrap()
        self.check_presentation()

    def check_bootstrap(self):
        sql = (self.workspace / TABLE).read_text(encoding="utf-8").split(";")[0].strip()
        self.assertIn("[aged_recall_count]    BIGINT        NULL", sql)
        notebook = ast.parse((self.workspace / BOOTSTRAP).read_text().split("%run NB_Common")[-1])
        # Exercise only the DDL list and JDBC loop, never the Fabric connection.
        ddl = next(node for node in notebook.body if isinstance(node, ast.Assign)
                   and node.targets[0].id == "STATEMENTS")
        loop = next(node for node in notebook.body if isinstance(node, ast.Try))
        program = compile(ast.Module(body=[ddl, loop], type_ignores=[]), BOOTSTRAP, "exec")
        alter = "ALTER TABLE [dbo].[monthly_recall_summary] ADD [aged_recall_count] BIGINT NULL"
        for table, column, expected in [(0, 1, [sql]), (1, 0, [alter]), (1, 1, [])]:
            with self.subTest(existing_table=table, existing_column=column):
                statement = Mock()
                statement.executeQuery.return_value.getInt.side_effect = [table, column]
                exec(program, {"statement": statement, "connection": Mock(), "print": Mock()})
                self.assertEqual([c.args[0] for c in statement.executeUpdate.call_args_list], expected)
                self.assertIn("COLUMN_NAME='aged_recall_count'", statement.executeQuery.call_args.args[0])

    def check_presentation(self):
        model = (self.workspace / MODEL_TABLE).read_text(encoding="utf-8")
        self.assertIn("mode: directLake", model)
        self.assertIn("column aged_recall_count\n\t\tdataType: int64", model)
        self.assertIn("sourceColumn: aged_recall_count", model)
        self.assertIn("measure 'Ongoing 90+ Days' = SUM('monthly_recall_summary'[aged_recall_count])", model)
        page = json.loads((self.workspace / REPORT).read_bytes())["sections"][0]
        visuals = page["visualContainers"]
        for visual in visuals:
            position = json.loads(visual["config"])["layouts"][0]["position"]
            for key in ("x", "y", "width", "height"):
                self.assertEqual(visual[key], position[key])
            for axis, size in (("x", "width"), ("y", "height")):
                self.assertGreaterEqual(visual[axis], 0)
                self.assertGreater(visual[size], 0)
                self.assertLessEqual(visual[axis] + visual[size], page[size])
        for a, b in combinations(visuals, 2):
            self.assertTrue(
                a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"]
                or a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"]
            )
        card, = [v for v in visuals if json.loads(v["config"])["name"] == "agedRecalls"]
        visual = json.loads(card["config"])["singleVisual"]
        self.assertEqual(visual["visualType"], "multiRowCard")
        ref = "monthly_recall_summary.Ongoing 90+ Days"
        self.assertEqual(visual["projections"]["Values"], [{"queryRef": ref}])
        payload = json.loads(gzip.decompress(base64.b64decode(card["queryBinary"])))
        query = payload["Commands"][0]["SemanticQueryDataShapeCommand"]["Query"]
        self.assertEqual(query, visual["prototypeQuery"])
        self.assertEqual(query["Select"][0]["Measure"]["Property"], "Ongoing 90+ Days")

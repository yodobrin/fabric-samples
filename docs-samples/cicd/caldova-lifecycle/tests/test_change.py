"""Exercise the feature-branch example offline, without changing the checkout."""

import ast
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import scope_check
from scope_check import solution

MODEL = "Caldova_Recall_Model.SemanticModel/definition"
GOLD = "NB_Gold_Publish.Notebook/notebook-content.py"
BOOTSTRAP = "NB_Bootstrap_Warehouse.Notebook/notebook-content.py"
TABLE = "Caldova_Gold.Warehouse/dbo/Tables/monthly_recall_summary.sql"
MODEL_TABLE = f"{MODEL}/tables/monthly_recall_summary.tmdl"


class ChangeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        for name in ("workspace", "templates", "scripts", "examples"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "sample-manifest.json", self.root / "sample-manifest.json")
        self.workspace = self.root / "workspace"
        if not (self.workspace / MODEL / "expressions.tmdl").exists():
            self.run_script(
                "scripts/configure-presentation.py",
                "--warehouse-id", "00000000-0000-0000-0000-000000000001",
                "--warehouse-sql-endpoint", "example.datawarehouse.fabric.microsoft.com",
            )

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

    def test_setup_does_not_overwrite_an_existing_model(self):
        args = ("scripts/configure-presentation.py",
                "--warehouse-id", "00000000-0000-0000-0000-000000000002",
                "--warehouse-sql-endpoint", "preview.datawarehouse.fabric.microsoft.com")
        before = self.snapshot()
        self.assertIn("Refusing to overwrite", self.run_script(*args, success=False))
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
        self.run_script("scripts/validate-package.py", "--configured")
        self.check_bootstrap()
        self.check_presentation()

    def test_query_not_title_selects_the_aging_measure(self):
        solution.check_aging_card(self.workspace)
        path, = [p for p in (self.workspace / solution.VISUALS).glob("*/visual.json")
                 if "Ongoing 90+ Days" in p.read_text()]
        card = json.loads(path.read_bytes())
        values = card["visual"]["query"]["queryState"]["Values"]["projections"]
        values[0]["field"]["Measure"]["Property"] = "Ongoing Recalls"
        path.write_text(json.dumps(card))
        with self.assertRaisesRegex(ValueError, "existing card"):
            solution.check_aging_card(self.workspace)

    def test_review_rejects_setup_or_incomplete_change(self):
        card = "workspace/report/visual.json"
        for paths in ([], [card], [solution.NOTEBOOK], [solution.NOTEBOOK, card],
                      [solution.NOTEBOOK, f"workspace/{MODEL}/expressions.tmdl"]):
            with self.assertRaisesRegex(ValueError, "Review"):
                solution.check_change(paths, Mock(), {})

    def test_review_rejects_unrelated_notebook_edits(self):
        original = '("recall_initiation_date") > 90)\n'
        (self.root / solution.NOTEBOOK).write_text(original.replace("> 90", ">= 90") + "# unrelated\n")
        with patch.object(solution, "ROOT", self.root):
            with self.assertRaisesRegex(ValueError, "Change only"):
                solution.check_change([solution.NOTEBOOK, solution.CONTRACT],
                                      Mock(side_effect=['{"target":"test","state":"baseline"}', original]),
                                      json.loads((ROOT / "tests/day-90.json").read_bytes()))

    def test_review_rejects_reverted_model_address_in_history(self):
        with patch.object(scope_check, "git", side_effect=[
                str(ROOT), "dev", "head", "dev", "", solution.NOTEBOOK, "model", "", "model edit"]):
            with self.assertRaisesRegex(ValueError, "feature history"):
                scope_check.reviewed("dev")

    def test_release_rejects_deleted_items_setup_drift_and_a_moved_anchor(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

        def commit():
            git("add", ".")
            git("-c", "user.name=Practice", "-c", "user.email=local@example.invalid",  # pii-allow
                "-c", "commit.gpgSign=false", "commit", "-qm", "Review change")
            return git("rev-parse", "HEAD")

        git("init", "-q")
        contract = self.root / solution.CONTRACT
        contract.parent.mkdir()
        spec = json.loads((ROOT / "tests/day-90.json").read_bytes())
        spec.pop("day90")
        spec.update(state="baseline")
        contract.write_text(json.dumps(spec))
        notebook = self.root / solution.NOTEBOOK
        notebook.write_text(solution.MARKER + solution.BOUNDARY)
        anchor = commit()
        (self.root / "config").write_text("not a workspace change")
        setup = commit()
        with patch.object(scope_check, "ROOT", self.root), patch.object(scope_check, "WORKSPACE", self.workspace), \
                patch.object(solution, "ROOT", self.root), patch.dict("os.environ", CALDOVA_EXPERIMENT_PLAN=""):
            with self.assertRaisesRegex(ValueError, "separate review"):
                scope_check.reviewed(anchor, release=True)
            notebook.write_text(solution.MARKER + solution.COMMENT + solution.BOUNDARY)
            contract.write_text(json.dumps(dict(spec, target="test")))
            rehearsal = commit()
            with self.assertRaisesRegex(ValueError, "first release"):
                scope_check.reviewed(anchor, release=True)
            self.assertEqual(scope_check.reviewed(setup, release=True)["items"], [solution.GOLD])
            with self.assertRaisesRegex(ValueError, "earlier ancestor"):
                scope_check.reviewed(rehearsal, release=True)
            git("rm", "-qr", f"workspace/{solution.REPORT}")
            commit()
            with self.assertRaisesRegex(ValueError, "deletions"):
                scope_check.reviewed(setup, release=True)

    def test_preview_source_action(self):
        notebook = self.workspace / "NB_Configure_Preview_Source.Notebook/notebook-content.py"
        utils = Mock()
        utils.runtime.context = {"currentWorkspaceId": "00000000-0000-0000-0000-000000000004"}  # pii-allow: synthetic fixture
        utils.credentials.getToken.return_value = "mock"
        scope = {"notebookutils": utils}
        source = notebook.read_text().split("\nconfigure()\n")[0]
        exec(compile(source, str(notebook), "exec"), scope)
        wid = "00000000-0000-0000-0000-000000000002"
        old = "00000000-0000-0000-0000-000000000001"
        host = "preview.datawarehouse.fabric.microsoft.com"
        current = "example.datawarehouse.fabric.microsoft.com;" + old
        target = host + ";" + wid
        expression = "definition/expressions.tmdl"
        template = (self.root / "templates/presentation" / MODEL / "expressions.tmdl").read_text()
        sql = template.replace("REPLACE_WITH_TARGET_WAREHOUSE_SQL_ENDPOINT", current.split(";")[0])
        files = {expression: sql.replace("REPLACE_WITH_TARGET_WAREHOUSE_ID", old).encode(),
                 "definition/model.tmdl": b"model Model\n"}
        writes = []

        def call(path, body=None):
            if path == scope["root"][:-1]:
                return {"displayName": "Practice Preview"}
            if path.endswith("/warehouses/" + wid):
                return {"properties": {"connectionString": "tcp:" + host + ",1433"}}
            if path.endswith("/updateDefinition"):
                writes.append(body)
                files.update({r["path"]: base64.b64decode(r["payload"])
                              for r in body["definition"]["parts"]})
                return
            self.fail(f"Unexpected operation: {path}")

        scope.update(call=call, item=Mock(side_effect=lambda kind, name: wid if kind == "Warehouse" else old),
                     definition=lambda path: files.copy(), connection=Mock(return_value="wrong"))
        with self.assertRaisesRegex(RuntimeError, "disagree"):
            scope["configure"]()
        self.assertFalse(writes)
        scope["connection"].side_effect = [current, target, target, target]
        scope["configure"]()
        scope["configure"]()
        self.assertEqual(len(writes), 1)
        self.assertIn(f'Sql.Database("{host}", "{wid}")'.encode(), files[expression])
        self.assertEqual(files["definition/model.tmdl"], b"model Model\n")
        scope["connection"].side_effect = [target]
        files[expression] += b"\nexpression AnotherSource = 1\n"
        with self.assertRaisesRegex(RuntimeError, "DatabaseQuery"):
            scope["configure"]()
        self.assertEqual(len(writes), 1)
        scope["call"] = Mock(return_value={"displayName": "Practice Dev"})
        with self.assertRaisesRegex(RuntimeError, "Preview"):
            scope["configure"]()
        scope["call"].assert_called_once_with(scope["root"][:-1])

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
        folder = self.workspace / solution.VISUALS
        page = json.loads((folder.parent / "page.json").read_bytes())
        visuals = [json.loads(path.read_bytes())["position"] for path in folder.glob("*/visual.json")]
        for visual in visuals:
            for axis, size in (("x", "width"), ("y", "height")):
                self.assertGreaterEqual(visual[axis], 0)
                self.assertGreater(visual[size], 0)
                self.assertLessEqual(visual[axis] + visual[size], page[size])
        for a, b in combinations(visuals, 2):
            self.assertTrue(
                a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"]
                or a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"]
            )

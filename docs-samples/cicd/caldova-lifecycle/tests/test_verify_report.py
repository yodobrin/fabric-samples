"""Check workspace isolation offline with `python -m unittest discover -s tests -p test_verify_report.py`."""

import json
from pathlib import Path
import runpy
import subprocess
import unittest
from unittest.mock import patch
from uuid import uuid4


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify-report.py"


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tenant, self.preview, self.model, self.gold = (str(uuid4()) for _ in range(4))
        self.account = self.tenant
        self.report = {"name": "Caldova_Drug_Recall_Overview", "datasetId": self.model}
        self.sql = {"server": "preview.datawarehouse.fabric.microsoft.com", "database": self.gold}
        self.sources = [{"datasourceType": "Sql", "connectionDetails": self.sql}]
        self.warehouses = [{"displayName": "Caldova_Gold", "id": self.gold, "properties": {
            "connectionString": "tcp:" + self.sql["server"].upper() + ",1433"}}]
        self.responses = {
            "warehouses": self.warehouses,
            "semanticModels": [{"displayName": "Caldova_Recall_Model", "id": self.model}],
            "reports": [self.report],
            "datasources": self.sources,
        }

    def command(self, cmd):
        if cmd[0] == "terraform":
            self.assertEqual(cmd[1:4], ("-chdir=infra/terraform", "output", "-json"))
            return json.dumps({"runner_tenant_id": self.tenant, "workspace_ids": {
                "Dev": str(uuid4()), "Preview": self.preview}}[cmd[-1]])
        if cmd[1] == "account":
            return json.dumps(self.account)
        self.assertEqual(cmd[:4], ("az.cmd", "rest", "--method", "get"))
        url = cmd[cmd.index("--url") + 1]
        self.assertIn(f"/{self.preview}/", url)
        if url.endswith("/datasources"):
            self.assertTrue(url.endswith(f"/datasets/{self.model}/datasources"))
        return json.dumps({"value": self.responses[url.split("/")[-1]]})

    def run_check(self):
        with patch("sys.argv", [str(SCRIPT), "Preview", "--from-terraform", "infra/terraform"]), \
                patch("shutil.which", return_value="az.cmd"), \
                patch("subprocess.check_output", side_effect=self.command):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_preview_uses_local_model_and_normalized_endpoint(self):
        with patch("builtins.print") as output:
            self.run_check()
        output.assert_called_once_with("PASS: Preview report uses Caldova_Recall_Model and local Caldova_Gold.")

    def test_wrong_binding_or_tenant_stops_before_refresh(self):
        for item, key, wrong, message in [
            (self.report, "datasetId", str(uuid4()), "doesn't use"),
            (self.sql, "database", str(uuid4()), "database"),
            (self.sql, "server", "dev.datawarehouse.fabric.microsoft.com", "SQL server"),
            (self.sources[0], "datasourceType", "Other", "one SQL source"),
        ]:
            with self.subTest(key=key), patch.dict(item, {key: wrong}), \
                    self.assertRaisesRegex(SystemExit, "STOP: .*" + message):
                self.run_check()
        self.account = str(uuid4())
        with self.assertRaisesRegex(SystemExit, "STOP: .*tenant"):
            self.run_check()

    def test_absent_or_ambiguous_items_never_pass(self):
        for name in self.responses:
            for items in ([], self.responses[name] * 2):
                with self.subTest(name=name, count=len(items)), patch.dict(self.responses, {name: items}), \
                        self.assertRaisesRegex(SystemExit, "STOP: Expected"):
                    self.run_check()

    def test_denied_read_is_not_a_match(self):
        with patch.object(self, "command", side_effect=subprocess.CalledProcessError(1, "terraform")), \
                self.assertRaisesRegex(SystemExit, "STOP: .*Terraform"):
            self.run_check()

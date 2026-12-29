"""Check workspace isolation offline with `python -m unittest discover -s tests -p test_verify_report.py`."""

import base64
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
                "Dev": str(uuid4()), "Preview": self.preview, self.stage: self.preview}}[cmd[-1]])
        if cmd[1] == "account":
            return json.dumps(self.account)
        self.assertEqual(cmd[:4], ("az.cmd", "rest", "--method", "get"))
        url = cmd[cmd.index("--url") + 1]
        if url.startswith("https://api.fabric.microsoft.com/v1/operations/"):
            self.assertIn(url, [self.poll_url, self.poll_url + "/result"])
            return json.dumps(self.definition() if url.endswith("/result") else {"status": self.status})
        if url.startswith("https://api.fabric.microsoft.com/v1/connections/"):
            self.assertTrue(url.endswith("/" + self.connection["id"]))
            return json.dumps(self.connection)
        self.assertIn(f"/{self.preview}/", url)
        if url.endswith("/connections"):
            self.assertTrue(url.endswith(f"/items/{self.model}/connections"))
        if url.endswith("/datasources"):
            self.assertTrue(url.endswith(f"/datasets/{self.model}/datasources"))
        return json.dumps({"value": self.responses[url.split("/")[-1]]})

    def run_check(self, stage="Preview", *args):
        self.stage = stage
        with patch("sys.argv", [str(SCRIPT), stage, "--from-terraform", "infra/terraform", *args]), \
                patch("shutil.which", return_value="az.cmd"), \
                patch("subprocess.check_output", side_effect=self.command):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_preview_uses_local_model_and_normalized_endpoint(self):
        with patch("builtins.print") as output:
            self.run_check()
        output.assert_called_once_with("PASS: Preview report uses Caldova_Recall_Model and local Caldova_Gold.")

    def test_rule_values_read_target_warehouse_without_claiming_a_report_check(self):
        self.responses = {"warehouses": self.warehouses}
        for stage in ("Test", "Production"):
            with self.subTest(stage=stage), patch("builtins.print") as output:
                self.run_check(stage, "--rule-values")
                output.assert_called_once_with(f"Server: {self.sql['server']}\nDatabase: {self.gold}")

    def test_rule_lookup_cannot_skip_a_requested_verification(self):
        for args in [("Dev",), ("Test", "--pipeline"), ("Production", "--connection", "Gold")]:
            with self.subTest(args=args), patch("sys.stderr"), self.assertRaisesRegex(SystemExit, "2"):
                self.run_check(*args, "--rule-values")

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

    def cloud_setup(self, name):
        source = {"type": "SQL", "path": f"{self.sql['server']};{self.gold}"}
        self.binding = {"connectivityType": "ShareableCloud", "id": str(uuid4()),
                        "connectionDetails": source}
        self.responses["connections"] = [self.binding]
        self.connection = {
            **self.binding, "displayName": name, "privacyLevel": "Organizational",
            "credentialDetails": {"credentialType": "WorkspaceIdentity",
                                  "singleSignOnType": "None", "connectionEncryption": "Encrypted"},
        }

    def test_created_but_not_applied_passes_only_routing(self):
        self.responses["connections"] = [{"connectivityType": "Automatic"}]
        with patch("builtins.print") as output:
            self.run_check("Test")
            output.reset_mock()
            with self.assertRaisesRegex(SystemExit, "Automatic.*Maps to > Caldova Gold Test.*Apply"):
                self.run_check("Test", "--connection", "Caldova Gold Test")
            output.assert_not_called()

    def test_saved_workspace_identity_connection(self):
        for stage, name in (("Test", "Caldova Gold Test WI"), ("Production", "Caldova Gold Production")):
            self.cloud_setup(name)
            with self.subTest(stage=stage), patch("builtins.print") as output:
                self.run_check(stage, "--connection", name)
                output.assert_any_call(
                    f"PASS: {stage} model maps to {name} with Workspace identity and SSO off.")

    def test_wrong_cloud_connection_or_settings_never_pass(self):
        self.cloud_setup("Caldova Gold Test")
        auth = self.connection["credentialDetails"]
        for item, key, wrong, message in [
            (self.connection, "displayName", "Caldova Gold Production", "Maps to"),
            (self.binding, "connectivityType", "PersonalCloud", "Maps to"),
            (self.connection, "connectionDetails", {"type": "SQL", "path": "dev;other"}, "Caldova_Gold"),
            (auth, "credentialType", "OAuth2", "Workspace identity"),
            (auth, "singleSignOnType", "AzureAD", "SSO"),
            (auth, "singleSignOnType", None, "SSO"),
            (auth, "connectionEncryption", "NotEncrypted", "Encrypted"),
            (self.connection, "privacyLevel", "Public", "Organizational"),
        ]:
            with self.subTest(key=key), patch.dict(item, {key: wrong}), \
                    self.assertRaisesRegex(SystemExit, "STOP: .*" + message):
                self.run_check("Test", "--connection", "Caldova Gold Test")

    def pipeline_setup(self):
        workspace = SCRIPT.parents[1] / "workspace"
        flow = workspace / "PL_Orchestrate_Recall_Medallion.DataPipeline"
        self.flow_id = str(uuid4())
        self.responses["items"] = [{"type": "DataPipeline", "id": self.flow_id,
                                    "displayName": flow.stem, "workspaceId": self.preview}]
        ids = {}
        for path in workspace.glob("*.Notebook/.platform"):
            metadata = json.loads(path.read_text(encoding="utf-8"))
            item_id = str(uuid4())
            ids[metadata["config"]["logicalId"]] = item_id
            self.responses["items"].append({"id": item_id, "workspaceId": self.preview,
                                            "type": "Notebook", "displayName": path.parent.stem})
        self.content = json.loads((flow / "pipeline-content.json").read_text(encoding="utf-8"))
        self.activities = self.content["properties"]["activities"]
        for activity in self.activities:
            target = activity["typeProperties"]
            target["workspaceId"] = self.preview
            target["notebookId"] = ids[target["notebookId"]]

    def definition(self):
        payload = base64.b64encode(json.dumps(self.content).encode()).decode()
        return {"definition": {"parts": [{"path": "pipeline-content.json",
                                          "payload": payload, "payloadType": "InlineBase64"}]}}

    def pipeline_read(self, cmd, **kwargs):
        self.assertEqual(cmd[:4], ["az.cmd", "rest", "--method", "post"])
        self.assertEqual(cmd[cmd.index("--url") + 1],
                         f"https://api.fabric.microsoft.com/v1/workspaces/{self.preview}"
                         f"/dataPipelines/{self.flow_id}/getDefinition")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(self.definition()).encode(), b"")

    def test_live_notebook_ids_match_the_sample_activity_by_activity(self):
        self.pipeline_setup()
        self.cloud_setup("Caldova Gold Test")
        with patch("subprocess.run", side_effect=self.pipeline_read), patch("builtins.print") as output:
            self.run_check("Test", "--connection", "Caldova Gold Test", "--pipeline")
            output.assert_any_call("PASS: Refresh Caldova semantic model uses NB_Refresh_Caldova_Model in Test.")

    def test_pipeline_rejects_wrong_workspace_swaps_and_incomplete_definitions(self):
        self.pipeline_setup()
        target = self.activities[0]["typeProperties"]
        other = self.activities[1]["typeProperties"]["notebookId"]
        with patch("subprocess.run", side_effect=self.pipeline_read), patch("builtins.print") as output:
            for item, key, wrong in [
                (target, "workspaceId", str(uuid4())),
                (target, "notebookId", other),
                (target, "notebookId", {"type": "Expression", "value": "@pipeline().parameters.id"}),
                (self.content["properties"], "activities", self.activities[:-1]),
                (self.activities[1], "name", self.activities[0]["name"]),
                (self.activities[1], "type", "ForEach"),
                (self.activities[-1], "state", "Inactive"),
            ]:
                with self.subTest(key=key), patch.dict(item, {key: wrong}), \
                        self.assertRaisesRegex(SystemExit, "STOP:"):
                    self.run_check("Test", "--pipeline")
            output.assert_not_called()

    def test_async_pipeline_read_requires_success_before_using_result(self):
        self.pipeline_setup()
        op = str(uuid4())
        self.poll_url = f"https://api.fabric.microsoft.com/v1/operations/{op}"
        headers = f"INFO: 'x-ms-operation-id': '{op}'\nINFO: 'Retry-After': '7'"
        accepted = subprocess.CompletedProcess([], 0, b"", headers.encode())
        with patch("subprocess.run", return_value=accepted), patch("time.sleep") as wait, \
                patch("builtins.print") as output:
            self.status = "Failed"
            with self.assertRaisesRegex(SystemExit, "STOP: .*Failed"):
                self.run_check("Production", "--pipeline")
            output.assert_not_called()
            wait.assert_called_once_with(7)
            self.status = "Succeeded"
            self.run_check("Production", "--pipeline")
            output.assert_any_call("PASS: Publish Gold uses NB_Gold_Publish in Production.")

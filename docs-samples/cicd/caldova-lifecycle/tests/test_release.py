"""Exercise both transitions with simulated API responses, never credentials."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release as r


class IdentityTests(unittest.TestCase):
    @patch.dict("os.environ", {
        "GITHUB_ACTIONS": "true", "AZURE_TENANT_ID": "tenant", "AZURE_CLIENT_ID": "client",
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://example.invalid/oidc",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "test-only",
    }, clear=True)
    @patch("azure.identity.ClientAssertionCredential")
    @patch("requests.get")
    def test_github_can_renew_assertions(self, get, credential):
        get.return_value.status_code = 200
        get.return_value.json.side_effect = [{"value": "first"}, {"value": "second"}]
        r.runner_credential()
        assertion = credential.call_args.args[2]
        self.assertEqual((assertion(), assertion()), ("first", "second"))
        self.assertEqual(get.call_args.kwargs["params"]["audience"], "api://AzureADTokenExchange")

    @patch.dict("os.environ", {
        "TF_BUILD": "True", "AZURESUBSCRIPTION_TENANT_ID": "tenant",
        "AZURESUBSCRIPTION_CLIENT_ID": "client", "SYSTEM_ACCESSTOKEN": "test-only",
        "AZURESUBSCRIPTION_SERVICE_CONNECTION_ID": "connection",
    }, clear=True)
    @patch("azure.identity.AzurePipelinesCredential")
    def test_azure_uses_the_approved_service_connection(self, credential):
        r.runner_credential()
        self.assertEqual(credential.call_args.kwargs["service_connection_id"], "connection")


class Practice:
    def __init__(self):
        self.stages = [
            dict(id=name, workspaceId=name, order=i, displayName=name)
            for i, name in enumerate(("Dev", "Test", "Production"))
        ]
        self.items = {}
        for stage in self.stages:
            name = stage["id"]
            self.items[name] = {}
            for key in r.REQUIRED | {"Other.Notebook"}:
                display, kind = key.rsplit(".", 1)
                self.items[name][key] = dict(
                    itemId=f"{name}-{display}", itemDisplayName=display,
                    itemType=kind, lastDeploymentTime="baseline",
                )
        for src, dst in [("Dev", "Test"), ("Test", "Production")]:
            for key, item in self.items[src].items():
                other = self.items[dst][key]
                item["targetItemId"] = other["itemId"]
                other["sourceItemId"] = item["itemId"]
        self.deployments = []
        self.jobs = []
        self.head = "reviewed"
        self.remote = "reviewed"
        self.local_edit = False
        self.wrong_binding = False
        self.aged = None

    def pages(self, path):
        if path == "pipeline/stages":
            return reversed(self.stages)
        return [row.copy() for row in self.items[path.split("/")[2]].values()]

    def call(self, path, body=None, **kwargs):
        if path == "workspaces/Dev/git/status" and body is None:
            return dict(remoteCommitHash=self.remote, workspaceHead=self.head,
                        changes=[{"workspaceChange": "Modified"}] if self.local_edit else [])
        if path == "pipeline/deploy":
            self.deployments.append(body)
            if self.aged is None:
                self.aged = 1
            for row in self.items[body["targetStageId"]].values():
                if any(i["sourceItemId"] == row["sourceItemId"] for i in body["items"]):
                    row["lastDeploymentTime"] = "released"
            return {"status": "Succeeded"}
        if "/warehouses/" in path:
            return {"properties": {"connectionString": "example.datawarehouse.fabric.microsoft.com"}}
        raise AssertionError(path)

    def request(self, path, body=None, *, power_bi):
        stage = path.split("/")[1]
        if "/reports/" in path:
            data = {"datasetId": self.items[stage][r.MODEL]["itemId"]}
        elif path.endswith("/datasources"):
            warehouse = self.items["Dev" if self.wrong_binding else stage][r.WAREHOUSE]
            data = {"value": [{"connectionDetails": {
                "server": "example.datawarehouse.fabric.microsoft.com", "database": warehouse["itemId"],
            }}]}
        elif path.endswith("/executeQueries"):
            row = {"[Open]": 3 if stage == "Dev" else 2}
            if "[Ongoing 90+ Days]" in body["queries"][0]["query"]:
                row["[Aged]"] = self.aged
            data = {"results": [{"tables": [{"rows": [row]}]}]}
        else:
            raise AssertionError(path)
        return Mock(json=lambda: data)

    def job(self, workspace, item, kind, *, parameters=None):
        self.jobs.append((workspace, kind, parameters))
        return item


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.api = Practice()
        self.manifest = {"commit": "reviewed", "items": sorted(r.SELECTION)}

    def promote(self, receipt=None):
        return r.promote(self.api, "pipeline", ["Dev", "Test", "Production"],
                         self.manifest, receipt is not None, receipt)

    def test_baseline_check_does_not_deploy_or_sync(self):
        self.api.head = self.api.remote = "baseline"
        r.baseline_check(self.api, "pipeline", ["Dev", "Test", "Production"], "baseline")
        self.api.aged = 0
        with self.assertRaisesRegex(ValueError, "Expected model results"):
            r.baseline_check(self.api, "pipeline", ["Dev", "Test", "Production"], "baseline")
        self.api.remote = "newer"
        with self.assertRaisesRegex(ValueError, "Remote moved"):
            r.baseline_check(self.api, "pipeline", ["Dev", "Test", "Production"], "baseline")
        self.assertEqual(self.api.head, "baseline")
        self.assertEqual(self.api.deployments, [])
        self.assertEqual(self.api.jobs, [])

    def test_unsynced_dev_stops_release_without_writing_git(self):
        self.api.head = "baseline"
        with self.assertRaisesRegex(ValueError, "Update from Git"):
            self.promote()
        self.assertEqual(self.api.deployments, [])
        self.assertEqual(self.api.jobs, [])
        self.api.head = "reviewed"
        self.assertEqual(self.promote()["manifest"], self.manifest)

    def test_denied_git_status_cannot_promote(self):
        with patch.object(self.api, "call", side_effect=PermissionError("Git status denied")) as call:
            with self.assertRaisesRegex(PermissionError, "Git status denied"):
                self.promote()
        call.assert_called_once_with("workspaces/Dev/git/status", result=True)
        self.assertEqual(self.api.deployments, [])
        self.assertEqual(self.api.jobs, [])

    def test_dev_edit_during_deployment_stops_test_processing(self):
        call = self.api.call

        def edit_during_deploy(path, *args, **kwargs):
            result = call(path, *args, **kwargs)
            if path == "pipeline/deploy":
                self.api.local_edit = True
            return result

        with patch.object(self.api, "call", side_effect=edit_during_deploy):
            with self.assertRaisesRegex(ValueError, "Dev isn't clean"):
                self.promote()
        self.assertEqual(len(self.api.deployments), 1)
        self.assertEqual(self.api.jobs, [])

    def test_stale_target_evidence_does_not_start_jobs(self):
        self.api.items["Test"][r.REPORT]["lastDeploymentTime"] = "released"
        with self.assertRaisesRegex(ValueError, "fresh deployment"):
            self.promote()
        self.assertEqual(self.api.jobs, [])

    def test_newer_dev_commit_does_not_replace_tested_items(self):
        receipt = self.promote()
        self.api.remote = "newer"
        self.promote(receipt)
        self.assertEqual(len(self.api.deployments), 2)
        for stage, request in zip(("Dev", "Test"), self.api.deployments):
            self.assertEqual({i["sourceItemId"] for i in request["items"]}, {
                f"{stage}-{name}" for name in ("NB_Gold_Publish", "Caldova_Drug_Recall_Overview")
            })
        parameters = {"EXPECTED_STATE": {"type": "string", "value": "feature"}}
        self.assertEqual(self.api.jobs, [(s, kind, params) for s in ("Test", "Production")
                                         for kind, params in (("Pipeline", None),
                                                              ("RunNotebook", parameters))])

    def test_redeployment_invalidates_approval(self):
        receipt = self.promote()
        self.api.items["Test"][r.REPORT]["lastDeploymentTime"] = "replaced"
        with self.assertRaisesRegex(ValueError, "Test has changed"):
            self.promote(receipt)
        self.assertEqual(len(self.api.deployments), 1)

    def test_ambiguous_or_incomplete_scope_stops_before_deployment(self):
        for case in ("empty", "missing", "duplicate", "unpaired", "edited", "advanced"):
            with self.subTest(case=case):
                api = Practice()
                manifest = self.manifest.copy()
                if case == "empty":
                    manifest["items"] = []
                elif case == "missing":
                    del api.items["Test"][r.FLOW]
                elif case == "duplicate":
                    api.items["Dev"]["other"] = api.items["Dev"][r.MODEL]
                elif case == "unpaired":
                    del api.items["Test"][r.MODEL]["sourceItemId"]
                elif case == "edited":
                    api.local_edit = True
                else:
                    api.remote = "later"
                with self.assertRaises(ValueError):
                    r.promote(api, "pipeline", ["Dev", "Test", "Production"], manifest, False, None)
                self.assertEqual(api.deployments, [])

    def test_wrong_warehouse_prevents_processing(self):
        self.api.wrong_binding = True
        with self.assertRaisesRegex(ValueError, "Warehouse ID"):
            self.promote()
        self.assertEqual(self.api.jobs, [])

    def test_wrong_card_does_not_produce_receipt(self):
        self.api.aged = 0
        with self.assertRaisesRegex(ValueError, "Expected model results"):
            self.promote()

    def test_accepted_is_not_success(self):
        api = r.Client.__new__(r.Client)
        api.wait = Mock()
        accepted = Mock(status_code=202, headers={"x-ms-operation-id": str(uuid4())})
        api.request = Mock(side_effect=[accepted, Mock(json=lambda: {"status": "Running"}),
                                        Mock(json=lambda: {"status": "Failed"})])
        with self.assertRaisesRegex(ValueError, "Failed"):
            api.call("pipeline/deploy", {"items": [{"sourceItemId": "reviewed"}]})
        self.assertEqual(api.wait.call_count, 2)

    def test_job_polling_uses_instance_not_job_type(self):
        api = r.Client.__new__(r.Client)
        api.wait = Mock()
        job = str(uuid4())
        path = "workspaces/test/items/bootstrap/jobs/"
        api.request = Mock(side_effect=[
            Mock(headers={"Location": r.FABRIC + path + "instances/" + job}),
            Mock(json=lambda: {"status": "InProgress"}),
            Mock(json=lambda: {"status": "Completed"}),
        ])
        params = {"EXPECTED_STATE": {"type": "string", "value": "feature"}}
        self.assertEqual(api.job("test", "bootstrap", "RunNotebook", parameters=params), job)
        self.assertEqual(api.request.call_args_list[0].args[1],
                         {"executionData": {"parameters": params}})
        self.assertEqual([c.args[0] for c in api.request.call_args_list],
                         [path + "RunNotebook/instances"] + [path + "instances/" + job] * 2)

    def test_paginated_stage_items(self):
        api = r.Client.__new__(r.Client)
        path = "deploymentPipelines/example/stages/test/items"
        next_page = path + "?continuationToken=second"
        api.call = Mock(side_effect=[
            {"value": [1], "continuationToken": "second", "continuationUri": r.FABRIC + next_page},
            {"value": [2]},
        ])
        self.assertEqual(list(api.pages(path)), [1, 2])
        api.call.assert_called_with(next_page)

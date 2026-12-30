"""Exercise both transitions with simulated API responses, never credentials."""

from contextlib import chdir
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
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

    @patch("release.runner_credential")
    def test_git_status_error_reports_only_diagnostic_fields(self, credential):
        client = r.Client()
        response = Mock(status_code=400, headers={})
        request_id = str(uuid4())
        response.json.return_value = {"errorCode": "GitProviderError", "requestId": request_id,
                                      "message": "private details"}
        with patch.object(client.session, "request", return_value=response) as request:
            expected = f"HTTP 400 .*GitProviderError, requestId={request_id}"
            with self.assertRaisesRegex(RuntimeError, expected) as raised:
                r.verify_dev(client, "private-workspace", "reviewed")
            self.assertNotIn("private", str(raised.exception))
            request.assert_called_once()
            response.status_code = 403
            response.json.side_effect = ValueError("private details")
            response.headers["RequestId"] = request_id
            with self.assertRaisesRegex(PermissionError, f"HTTP 403 .*requestId={request_id}"):
                r.verify_dev(client, "private-workspace", "reviewed")
            response.headers["RequestId"] = "invalid\nprivate details"
            with self.assertRaisesRegex(PermissionError, "HTTP 403 .*no diagnostic code"):
                r.verify_dev(client, "private-workspace", "reviewed")

    @patch("release.runner_credential")
    def test_async_git_errors_keep_safe_context_through_result(self, credential):
        client = r.Client()
        client.wait = Mock()
        operation = str(uuid4())
        request_id = str(uuid4())
        accepted = Mock(status_code=202, headers={"x-ms-operation-id": operation})
        done = Mock(status_code=200, headers={})
        done.json.return_value = {"status": "Succeeded"}
        failure = Mock(status_code=200, headers={"x-ms-request-id": request_id})
        error = {"errorCode": "GitProviderError", "message": "private details"}
        failure.json.return_value = {"status": "Failed", "error": error}
        denied = Mock(status_code=403, headers={"RequestId": request_id})
        denied.json.return_value = error
        for responses, kind in (([accepted, failure], RuntimeError),
                                ([accepted, denied], PermissionError),
                                ([accepted, done, denied], PermissionError)):
            with patch.object(client.session, "request", side_effect=responses) as request:
                expected = f"Fabric Git status: .*GitProviderError, requestId={request_id}"
                with self.assertRaisesRegex(kind, expected) as raised:
                    r.verify_dev(client, "private-workspace", "reviewed")
                self.assertNotIn("private", str(raised.exception))
                self.assertNotIn(operation, str(raised.exception))
                self.assertEqual(request.call_count, len(responses))
                if done in responses:
                    self.assertEqual(request.call_args.args[1], r.FABRIC + f"operations/{operation}/result")


class GitSetupTests(unittest.TestCase):
    def setUp(self):
        self.connection = str(uuid4())
        repo = str(uuid4())
        self.env = {
            "TF_BUILD": "True", "BUILD_REASON": "Manual", "BUILD_SOURCEBRANCH": "refs/heads/dev",
            "BUILD_SOURCEVERSION": "reviewed", "CALDOVA_ENABLED": "false",
            "CALDOVA_GIT_CONNECTION_ID": self.connection, "BUILD_REPOSITORY_ID": repo,
            "BUILD_REPOSITORY_URI": "https://dev.azure.com/org/My%20project/_git/sample",
        }
        self.dev = {"gitConnectionState": "ConnectedAndInitialized", "gitProviderDetails": {
            "organizationName": "org", "projectName": "My project", "repositoryName": "sample",
            "gitProviderType": "AzureDevOps", "branchName": "dev", "directoryName": "/workspace",
        }}
        self.cloud = {
            "id": self.connection, "displayName": f"Caldova Git Reader {repo}",
            "connectivityType": "ShareableCloud", "credentialDetails": {"credentialType": "ServicePrincipal"},
            "connectionDetails": {"type": "AzureDevOpsSourceControl",
                                  "path": self.env["BUILD_REPOSITORY_URI"] + "/"},
        }
        self.bound = {"source": "ConfiguredConnection", "connectionId": self.connection}
        self.status = {"remoteCommitHash": "reviewed", "workspaceHead": "reviewed", "changes": []}
        self.api = Mock()

    def configure(self, *responses):
        self.api.call.side_effect = [self.dev, self.cloud, *responses]
        with patch.dict("os.environ", self.env, clear=True):
            r.configure_git(self.api, "Dev", "reviewed")

    def test_initial_selection_then_read_only_rerun(self):
        self.configure({"source": "None"}, self.bound, self.status)
        self.api.request.assert_called_once_with("workspaces/Dev/git/myGitCredentials", self.bound,
                                                 method="PATCH", git_operation="myGitCredentials")
        self.api.call.assert_called_with("workspaces/Dev/git/status", result=True)
        self.api.reset_mock()
        self.configure(self.bound, self.status)
        self.api.request.assert_not_called()
        self.api.job.assert_not_called()

    def test_legacy_build_url_still_requires_the_same_organization_and_repository(self):
        self.env["BUILD_REPOSITORY_URI"] = "https://org.visualstudio.com/DefaultCollection/My%20project/_git/sample"
        self.configure(self.bound, self.status)
        self.env["BUILD_REPOSITORY_URI"] = "https://other.visualstudio.com/My%20project/_git/sample"
        with self.assertRaisesRegex(ValueError, "Dev must already track"):
            self.configure({"source": "None"})
        self.api.request.assert_not_called()

    def test_fail_closed_before_write(self):
        for name, value in (("BUILD_REASON", "PullRequest"), ("BUILD_SOURCEBRANCH", "refs/heads/other"),
                            ("CALDOVA_ENABLED", "true"), ("BUILD_SOURCEVERSION", "newer")):
            with patch.dict(self.env, {name: value}), self.assertRaises(ValueError):
                self.configure()
        self.api.call.assert_not_called()
        for target, key, value in ((self.dev["gitProviderDetails"], "repositoryName", "other"),
                                   (self.cloud["credentialDetails"], "credentialType", "OAuth2"),
                                   (self.cloud["connectionDetails"], "path", "https://dev.azure.com/org/p/_git/other")):
            with patch.dict(target, {key: value}), self.assertRaises(ValueError):
                self.configure()
        with self.assertRaises(ValueError):
            self.configure(dict(self.bound, connectionId=str(uuid4())))
        self.api.request.assert_not_called()

    def test_readback_and_git_status_are_required(self):
        with self.assertRaisesRegex(ValueError, "expected Git connection"):
            self.configure({"source": "None"}, {"source": "None"})
        with self.assertRaises(PermissionError):
            self.configure(self.bound, PermissionError("Access denied"))
        with self.assertRaisesRegex(ValueError, "Remote moved"):
            self.configure(self.bound, dict(self.status, remoteCommitHash="newer"))


class SetupHistoryTests(unittest.TestCase):
    def test_only_setup_accepts_a_clean_ancestor_with_the_same_workspace(self):
        def git(*args):
            return subprocess.check_output(["git", *args], text=True).strip()

        def save(path, text):
            Path(path).write_text(text)
            git("add", path)
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",  # pii-allow: reserved test domain
                "commit", "--no-gpg-sign", "-qm", text)
            return git("rev-parse", "HEAD")

        with TemporaryDirectory() as root, chdir(root):
            git("init", "-q")
            Path("workspace").mkdir()
            original = save("workspace/notebook", "baseline")
            setup = save("pipeline.yml", "setup")
            api = Mock()
            status = dict(workspaceHead=original, remoteCommitHash=setup, changes=[])
            details = dict(branchName="dev", directoryName="/workspace")
            api.call.side_effect = lambda path, **kw: (
                status if path.endswith("/status") else {"gitProviderDetails": details})
            practice = Practice()
            practice.head, practice.remote = original, setup
            r.baseline_check(practice, "pipeline", ["Dev", "Test", "Production"], setup)
            self.assertEqual(practice.deployments, [])
            with self.assertRaisesRegex(ValueError, "Update from Git"):
                r.verify_dev(api, "Dev", setup)
            with patch.dict(status, changes=[{"workspaceChange": "Modified"}]), self.assertRaisesRegex(
                    ValueError, "isn't clean"):
                r.verify_dev(api, "Dev", setup, setup=True)
            with patch.dict(details, directoryName="/other"), self.assertRaisesRegex(ValueError, "tracks"):
                r.verify_dev(api, "Dev", setup, setup=True)
            with patch.dict(details, branchName="other"), self.assertRaisesRegex(ValueError, "tracks"):
                r.verify_dev(api, "Dev", setup, setup=True)
            with patch.dict(status, workspaceHead="f" * 40), self.assertRaisesRegex(ValueError, "identical"):
                r.verify_dev(api, "Dev", setup, setup=True)
            with patch.dict(status, workspaceHead=setup, remoteCommitHash=original), self.assertRaisesRegex(
                    ValueError, "identical"):
                r.verify_dev(api, "Dev", original, setup=True)
            status["remoteCommitHash"] = save("workspace/notebook", "changed")
            with self.assertRaisesRegex(ValueError, "identical"):
                r.verify_dev(api, "Dev", status["remoteCommitHash"], setup=True)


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
        self.git_credentials = {"source": "ConfiguredConnection", "connectionId": "practice"}
        self.wrong_binding = False
        self.aged = None

    def pages(self, path):
        if path == "pipeline/stages":
            return reversed(self.stages)
        return [row.copy() for row in self.items[path.split("/")[2]].values()]

    def call(self, path, body=None, **kwargs):
        if path == "workspaces/Dev/git/myGitCredentials" and body is None:
            return self.git_credentials
        if path == "workspaces/Dev/git/connection" and body is None:
            return {"gitProviderDetails": dict(branchName="dev", directoryName="/workspace")}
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
                row["[Aged]"] = (1 if stage == "Dev" else 0) if self.aged is None else self.aged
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

    def test_hosted_baseline_checks_runner_connection_before_status(self):
        for env in ({"TF_BUILD": "True"}, {"GITHUB_ACTIONS": "true"}):
            with patch.dict("os.environ", env, clear=True):
                for source in ("None", "Automatic", "ConfiguredConnection"):
                    self.api.git_credentials = {"source": source}
                    with patch.object(self.api, "call", wraps=self.api.call) as call:
                        with self.assertRaisesRegex(ValueError, "as the release app"):
                            r.baseline_check(self.api, "pipeline", ["Dev", "Test", "Production"], "reviewed")
                        call.assert_called_once_with("workspaces/Dev/git/myGitCredentials")
                self.api.git_credentials["connectionId"] = "practice"
                self.api.local_edit = True
                with self.assertRaisesRegex(ValueError, "isn't clean"):
                    r.baseline_check(self.api, "pipeline", ["Dev", "Test", "Production"], "reviewed")
        self.assertEqual(self.api.deployments, [])
        self.assertEqual(self.api.jobs, [])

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
        self.api.items["Test"][r.GOLD]["lastDeploymentTime"] = "released"
        with self.assertRaisesRegex(ValueError, "fresh deployment"):
            self.promote()
        self.assertEqual(self.api.jobs, [])

    def test_newer_dev_commit_does_not_replace_tested_items(self):
        receipt = self.promote()
        self.api.remote = "newer"
        self.promote(receipt)
        self.assertEqual(len(self.api.deployments), 2)
        for stage, request in zip(("Dev", "Test"), self.api.deployments):
            self.assertEqual(request["items"], [
                {"sourceItemId": f"{stage}-NB_Gold_Publish", "itemType": "Notebook"}
            ])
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

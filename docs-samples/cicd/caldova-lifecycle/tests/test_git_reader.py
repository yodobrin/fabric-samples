"""Exercise Git setup using dummy values, no sign-in or live calls."""

import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from azure.core.exceptions import ClientAuthenticationError


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.run = runpy.run_path(str(SCRIPTS / "git-reader.py"))["run"]
        self.repo_id = str(uuid4())
        self.reader = dict(name=f"Caldova Git Reader {self.repo_id}", url="https://dev.azure.com/org/p/_git/sample/",
                           client_id=str(uuid4()), application_id=str(uuid4()),
                           tenant_id=str(uuid4()), runner_object_id=str(uuid4()))
        self.connection = str(uuid4())
        self.generation = 1
        self.actions = {"fabric_connection.git": ["create"],
                        "fabric_connection_role_assignment.runner": ["create"]}
        self.app = dict(appId=self.reader["client_id"], displayName=self.reader["name"],
                        passwordCredentials=[])
        self.stdout = io.StringIO()
        self.enterContext(patch.dict("os.environ", {}, clear=True))
        connection = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (connection / ".terraform").mkdir()
        self.enterContext(patch.dict(self.run.__globals__, CONNECTION=connection))
        self.state = {
            "display_name": self.reader["name"],
            "credential_details": {"service_principal_credentials": {
                "client_id": self.reader["client_id"], "tenant_id": self.reader["tenant_id"],
                "client_secret_wo_version": 1,
            }},
        }
        credential = Mock()
        credential.return_value.get_token.return_value.token = "offline"
        self.client = MagicMock()
        self.token = self.client.return_value.__enter__.return_value.get_token
        self.token.return_value.token = "offline"
        self.enterContext(patch.dict(self.run.__globals__, AzureCliCredential=credential,
                                     ClientSecretCredential=self.client))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.enterContext(patch("sys.stdout", self.stdout))
        self.enterContext(patch("subprocess.check_output", side_effect=self.read))
        self.graph = Mock(status_code=200, json=lambda: self.app)
        self.repo = Mock(status_code=200, json=lambda: {"id": self.repo_id})
        self.get = self.enterContext(patch("requests.get", side_effect=lambda url, **kw:
                                     self.repo if url.startswith("https://dev.azure.com/") else self.graph))
        self.issue = self.enterContext(patch("requests.post"))
        self.issue.return_value = Mock(status_code=200, json=lambda: dict(
            keyId=str(uuid4()), secretText="dummy-only", endDateTime="2030-01-01T00:00:00Z"))
        self.command = self.enterContext(patch("subprocess.run", return_value=Mock(returncode=0)))
        self.confirm = self.enterContext(patch("builtins.input", return_value="create"))

    def read(self, args, **kwargs):
        if args == ["terraform", "show", "-json"]:
            return json.dumps({"values": {"root_module": {"resources": [
                {"address": "fabric_connection.git", "values": self.state}
            ]}}})
        if args[1] == "show":
            return json.dumps(dict(
                variables={"reader": {"value": self.reader}, "generation": {"value": self.generation}},
                resource_changes=[dict(address=k, change=dict(actions=v)) for k, v in self.actions.items()]))
        return json.dumps({"reader": self.reader, "connection_id": self.connection}[args[-1]])

    def test_only_terraform_apply_receives_secret_among_subprocesses(self):
        self.run("create")
        plan, apply = self.command.call_args_list
        self.assertNotIn("dummy-only", repr(plan))
        self.assertNotIn("dummy-only", repr(apply.args))
        self.assertEqual(apply.kwargs["env"]["TF_VAR_git_reader_secret"], "dummy-only")
        self.assertNotIn("dummy-only", self.stdout.getvalue())
        self.assertIn(self.connection, self.stdout.getvalue())
        self.assertTrue(self.issue.call_args.args[0].endswith(self.reader["application_id"] + "/addPassword"))

    def test_saved_plan_accepts_only_the_requested_generation_as_text(self):
        self.generation = "2"
        with self.assertRaisesRegex(SystemExit, "Unexpected plan"):
            self.run("create")
        self.issue.assert_not_called()
        self.generation = "1"
        self.run("create")
        self.issue.assert_called_once()

    def test_reader_waits_for_entra_and_repo_with_one_key(self):
        ready = Mock(token="offline")
        self.token.side_effect = [ClientAuthenticationError("AADSTS7000215"), ready, ready]
        self.get.side_effect = [self.graph, Mock(status_code=403), self.repo]
        self.run("create")
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(self.get.call_args.args[0], "https://dev.azure.com/org/p/_apis/git/repositories/sample")
        self.client.assert_called_once_with(self.reader["tenant_id"], self.reader["client_id"], "dummy-only")
        self.issue.assert_called_once()
        self.assertIn(self.connection, self.stdout.getvalue())

    def test_unconfirmed_repo_stops_before_fabric_apply(self):
        self.repo.status_code = 404
        with self.assertRaisesRegex(SystemExit, "HTTP 404.*No Fabric apply started"):
            self.run("create")
        self.issue.assert_called_once()
        self.command.assert_called_once()
        self.assertNotIn("dummy-only", self.stdout.getvalue())

    def test_recreated_repository_stops_before_fabric_apply(self):
        self.repo.json = lambda: {"id": str(uuid4())}
        with self.assertRaisesRegex(SystemExit, "Repository ID mismatch"):
            self.run("create")
        self.command.assert_called_once()

    def test_no_credential_for_cancelled_unexpected_or_repeated_plan(self):
        self.confirm.return_value = "cancel"
        with self.assertRaisesRegex(SystemExit, "Cancelled"):
            self.run("create")
        self.confirm.return_value = "create"
        self.app["passwordCredentials"] = [{"displayName": "Caldova Git reader v1"}]
        with self.assertRaisesRegex(SystemExit, "earlier attempt"):
            self.run("create")
        self.app["passwordCredentials"] = []
        self.actions["fabric_connection.git"] = ["delete", "create"]
        with self.assertRaisesRegex(SystemExit, "Unexpected plan"):
            self.run("create")
        self.issue.assert_not_called()

    def test_failed_rotation_does_not_remove_credentials_or_print_success(self):
        self.generation = 2
        self.actions = {"fabric_connection.git": ["update"]}
        self.confirm.return_value = "rotate"
        message = json.dumps({"type": "diagnostic", "@level": "error", "diagnostic": {
            "address": "fabric_connection.git", "detail": "HTTP 403: dummy-only"}}).encode()
        self.command.side_effect = [Mock(returncode=0), Mock(returncode=1, stdout=message)]
        with self.assertRaisesRegex(SystemExit, "Apply not confirmed at fabric_connection.git .*403") as error:
            self.run("rotate")
        self.assertNotIn("dummy-only", str(error.exception))
        self.issue.assert_called_once()
        self.assertEqual(self.issue.call_args.kwargs["json"]["passwordCredential"]["displayName"],
                         "Caldova Git reader v2")
        self.assertNotIn(self.connection, self.stdout.getvalue())

    def test_interrupted_rotation_requires_confirmation_and_fresh_label(self):
        self.actions = {"fabric_connection.git": ["update"]}
        self.app["passwordCredentials"] = [{"displayName": "Caldova Git reader v2"}]
        with self.assertRaisesRegex(SystemExit, "Cancelled"):
            self.run("rotate")
        self.issue.assert_not_called()
        self.generation = 3
        self.confirm.side_effect = ["recover", "rotate"]
        self.run("rotate")
        self.issue.assert_called_once()
        self.assertEqual(self.issue.call_args.kwargs["json"]["passwordCredential"]["displayName"],
                         "Caldova Git reader v3")

    def test_repair_only_creates_missing_grant_without_issuing_another_key(self):
        self.confirm.return_value = "repair"
        with self.assertRaisesRegex(SystemExit, "Unexpected plan"):
            self.run("repair")
        self.actions.pop("fabric_connection.git")
        self.run("repair")
        self.issue.assert_not_called()
        self.assertIn(self.connection, self.stdout.getvalue())

    def test_wrong_saved_app_stops_before_rotation_or_cleanup(self):
        self.state["credential_details"]["service_principal_credentials"]["client_id"] = str(uuid4())
        for action in ("repair", "rotate", "destroy"):
            with self.assertRaisesRegex(SystemExit, "doesn't belong"):
                self.run(action)
        self.issue.assert_not_called()
        self.command.assert_not_called()

    def test_destroy_does_not_issue_password(self):
        self.actions = {name: ["delete"] for name in self.actions}
        self.confirm.return_value = "destroy"
        self.run("destroy")
        self.issue.assert_not_called()
        self.assertIn("-destroy", self.command.call_args_list[0].args[0])

    def test_inputs_come_from_origin_and_fabric_outputs(self):
        prepare = runpy.run_path(str(SCRIPTS / "prepare-terraform.py"))["prepare_reader"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "git-reader").mkdir()
            read = Mock(side_effect=["", "feature/aged-recalls"])
            with patch.dict(prepare.__globals__, read=read), patch.object(Path, "is_file", return_value=True):
                with self.assertRaisesRegex(SystemExit, "from dev"):
                    prepare("../caldova-infra")
            read = Mock(side_effect=["", "dev", "https://dev.azure.com/org/My%20project/_git/sample",
                                     self.reader["tenant_id"], self.reader["runner_object_id"]])
            with patch.dict(prepare.__globals__, SOURCE=root, read=read), patch.object(Path, "is_file", return_value=True):
                prepare("../caldova-infra")
                values = json.loads((root / "git-reader/terraform.tfvars.json").read_text())
                self.assertEqual(values["project"], "My project")
                self.assertEqual(values["runner_object_id"], self.reader["runner_object_id"])
                read.side_effect = ["", "dev", self.reader["url"]]
                with self.assertRaisesRegex(SystemExit, "Existing"):
                    prepare("../caldova-infra")

"""Test `python scripts/release-settings.py` offline with simulated CLI outputs."""

import io
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch
from uuid import uuid4


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "release-settings.py"


class ReleaseSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tenant, self.client = str(uuid4()), str(uuid4())
        self.account = dict(user=dict(name="operator", type="user"), tenantId=self.tenant,
                            id=str(uuid4()), name='Practice "${name}" %{if}', state="Enabled")

    def command(self, cmd):
        if cmd[0] == "az.cmd":
            self.assertEqual(cmd[1:], ("account", "show", "-o", "json"))
            return json.dumps(self.account)
        self.assertEqual(cmd[:4], ("terraform", "-chdir=infra/terraform", "output", "-json"))
        return json.dumps({"runner_tenant_id": self.tenant, "runner_client_id": self.client}[cmd[4]])

    def run_script(self, output):
        with patch("sys.argv", [str(SCRIPT), "--from-terraform", "infra/terraform"]), \
                patch("sys.stdout", output), patch("shutil.which", return_value="az.cmd"), \
                patch("subprocess.check_output", side_effect=self.command):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_only_the_remaining_template_values_are_emitted(self):
        output = io.StringIO()
        self.run_script(output)
        self.assertNotIn("{", output.getvalue())
        pairs = [line.split(" = ", 1) for line in output.getvalue().splitlines()]
        self.assertEqual([(key, json.loads(value)) for key, value in pairs], [
            ("dev_operator", "operator"), ("runner_tenant_id", self.tenant),
            ("runner_client_id", self.client), ("subscription_id", self.account["id"]),
            ("subscription_name", self.account["name"]),
        ])

    def test_incomplete_or_wrong_account_never_prints_partial_settings(self):
        for change in [dict(tenantId=str(uuid4())), dict(id=self.tenant), dict(state="Disabled"),
                       dict(user=dict(type="servicePrincipal")), dict(name=" ")]:
            output = io.StringIO()
            with self.subTest(change=change), patch.dict(self.account, change), \
                    self.assertRaisesRegex(SystemExit, "STOP:"):
                self.run_script(output)
            self.assertEqual(output.getvalue(), "")
        self.client = None
        with self.assertRaisesRegex(SystemExit, "STOP: .*client ID"):
            self.run_script(io.StringIO())


class PipelineSettingsTests(unittest.TestCase):
    def setUp(self):
        self.workspaces = {stage: str(uuid4()) for stage in ("Dev", "Test", "Production", "Preview")}
        self.pipeline = str(uuid4())
        self.base, self.tip = "a" * 40, "b" * 40
        self.parents = f"{self.tip} {self.base}"
        self.stdout = io.StringIO()

    def command(self, cmd, **kwargs):
        if cmd[0] == "git":
            if cmd[1] == "ls-remote":
                return f"{self.tip}\trefs/heads/feature/aged-recalls\n{self.base}\trefs/heads/dev\n"
            self.assertEqual(cmd[1:], ["rev-list", "-1", "--parents", "refs/remotes/origin/feature/aged-recalls"])
            return self.parents
        self.assertEqual((cmd[0], *cmd[2:4]), ("terraform", "output", "-json"))
        if cmd[-1] == "pipeline_id":
            self.assertEqual(cmd[1], "-chdir=infra/terraform/azure-devops-ci")
            return "123"
        self.assertEqual(cmd[1], "-chdir=../caldova-infra")
        return json.dumps({"workspace_ids": self.workspaces, "deployment_pipeline_id": self.pipeline}[cmd[-1]])

    def run_script(self, mode, approver=""):
        with patch("sys.argv", [str(SCRIPT), mode]), patch("sys.stdout", self.stdout), \
                patch("sys.stderr", io.StringIO()), patch("builtins.input", return_value=approver), \
                patch.object(Path, "is_file", return_value=True), \
                patch("subprocess.check_output", side_effect=self.command):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_ui_values_use_the_fabric_pipeline_and_remote_base(self):
        self.run_script("--pipeline")
        self.assertEqual(dict(line.split("=", 1) for line in self.stdout.getvalue().splitlines()), {
            "CALDOVA_DEV_ID": self.workspaces["Dev"], "CALDOVA_TEST_ID": self.workspaces["Test"],
            "CALDOVA_PROD_ID": self.workspaces["Production"], "CALDOVA_PIPELINE_ID": self.pipeline,
            "CALDOVA_BASE": self.base, "CALDOVA_ENABLED": "false",
        })

    def test_release_block_uses_the_original_state_and_escapes_group_names(self):
        self.run_script("--release-block", r"[Practice]\Review ${group}")
        block = self.stdout.getvalue()
        self.assertIn(f'pipeline_id = "{self.pipeline}"', block)
        self.assertIn(r'  approvers = "[Practice]\\Review $\u007bgroup}"', block)
        self.assertTrue(block.endswith("  enabled = false\n}\n"))

    def test_invalid_settings_never_print_partial_values(self):
        with self.assertRaisesRegex(SystemExit, "Production approver"):
            self.run_script("--release-block", " , ")
        with patch.dict(self.workspaces, Test=self.workspaces["Dev"]), self.assertRaisesRegex(SystemExit, "distinct"):
            self.run_script("--pipeline")
        for self.parents in [f"{self.tip} {'c' * 40}", f"{'d' * 40} {self.base}", f"{self.tip} {self.base} {self.tip}"]:
            with self.assertRaisesRegex(SystemExit, "part 2"):
                self.run_script("--pipeline")
        self.assertEqual(self.stdout.getvalue(), "")

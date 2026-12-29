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

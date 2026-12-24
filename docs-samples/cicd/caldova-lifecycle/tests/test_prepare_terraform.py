"""Test local input preparation without Azure CLI, remote Git or Fabric access."""

import json
import runpy
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prepare-terraform.py"
ORIGIN = "https://example@dev.azure.com/example/Practice%20project/_git/Recall%20lab"  # Mock clone URL, pii-allow


class PrepareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.clone = Path(temp.name) / "private clone"
        self.clone.mkdir()
        (self.clone / "sample-manifest.json").touch()
        self.target = self.clone.parent / "caldova-infra"

    def prepare(self, branch="lab/start", remote_head="abc", origin=ORIGIN):
        outputs = ["", branch, "", origin, "abc", f"{remote_head}\trefs/heads/{branch}",
                   "00000000-0000-0000-0000-000000000000"]
        answers = ["Practice", "Blue", "", "My Preview", "Quality", ""]
        with chdir(self.clone), patch("subprocess.check_output", side_effect=outputs), \
                patch("builtins.input", side_effect=answers):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_existing_clone_uses_external_configuration(self):
        self.prepare()
        values = json.loads((self.target / "terraform.tfvars.json").read_text())
        self.assertEqual(values["dev_git"], dict(provider="AzureDevOps", organization="example",
                         project="Practice project", repository="Recall lab", branch="lab/start"))
        self.assertEqual(values["workspace_names"], dict(Dev="Blue Dev", Preview="My Preview",
                         Test="Quality", Production="Blue Production"))
        self.assertEqual(values["capacity_name"], "Practice")
        self.assertTrue((self.target / ".terraform.lock.hcl").is_file())
        self.assertTrue((self.target / "main.tf").is_file())
        self.assertEqual([p.name for p in self.clone.iterdir()], ["sample-manifest.json"])
        with self.assertRaisesRegex(SystemExit, "Existing setup"):
            self.prepare()

    def test_protected_branch_is_not_retargeted(self):
        self.prepare(branch="dev")
        values = json.loads((self.target / "terraform.tfvars.json").read_text())
        self.assertEqual(values["dev_git"]["branch"], "dev")

    def test_refuses_wrong_source_before_writing(self):
        for args in (dict(remote_head="other"), dict(branch="feature/change"),
                     dict(origin="https://dev.azure.com.example.org/org/proj/_git/name")):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.prepare(**args)
            self.assertFalse(self.target.exists())

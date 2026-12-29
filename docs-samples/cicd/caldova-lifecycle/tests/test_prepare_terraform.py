"""Test local input preparation without Azure CLI, remote Git or Fabric access."""

import json
import runpy
import shutil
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

    def prepare(self, branch="lab/start", remote_head="abc", origin=ORIGIN, preview="My Preview"):
        outputs = ["", branch, "", origin, "abc", f"{remote_head}\trefs/heads/{branch}",
                   "00000000-0000-0000-0000-000000000000"]
        answers = ["Practice", "Blue", "", preview, "Quality", ""]
        with chdir(self.clone), patch("sys.argv", [str(SCRIPT)]), \
                patch("shutil.which", return_value="az.cmd"), \
                patch("subprocess.check_output", side_effect=outputs), \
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

    def test_preview_must_match_the_source_action_guard(self):
        with self.assertRaisesRegex(SystemExit, "Preview"):
            self.prepare(preview="My sandbox")
        self.assertFalse(self.target.exists())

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


class PresentationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / "workspace"
        (self.workspace / "Caldova_Gold.Warehouse").mkdir(parents=True)
        (self.root / "sample-manifest.json").touch()
        shutil.copytree(SCRIPT.parents[1] / "templates", self.root / "templates")
        self.helper = runpy.run_path(str(SCRIPT.with_name("configure-presentation.py")))
        self.tenant = "00000000-0000-0000-0000-000000000001"  # Synthetic fixture, pii-allow
        self.dev = "00000000-0000-0000-0000-000000000002"
        self.item = dict(id="00000000-0000-0000-0000-000000000003", type="Warehouse",
                         workspaceId=self.dev, displayName="Caldova_Gold",
                         properties={"connectionString": "tcp:DEV.datawarehouse.fabric.microsoft.com,1433"})

    def configure(self, *responses, tenant=None, branch="lab/start"):
        outputs = [str(self.root), branch, "", json.dumps(self.tenant),
                   json.dumps({"Dev": self.dev, "Test": self.tenant}),
                   json.dumps(tenant or self.tenant), *map(json.dumps, responses)]
        with chdir(self.root), patch("shutil.which", return_value="az.cmd"), \
                patch("sys.argv", ["configure-presentation.py", "--from-terraform"]), \
                patch("subprocess.check_output", side_effect=outputs) as run:
            self.helper["main"]()
        return [call.args[0] for call in run.call_args_list]

    def test_external_helper_reads_dev_and_preserves_local_edits_on_retry(self):
        commands = self.configure(dict(matches=[], token="page+/="),
                                  dict(matches=[self.item]), self.item)
        self.assertEqual(commands[3], ("terraform", "-chdir=../caldova-infra",
                                       "output", "-json", "runner_tenant_id"))
        for command in commands[6:]:
            self.assertEqual(command[:4], ("az.cmd", "rest", "--method", "get"))
            self.assertIn(f"/workspaces/{self.dev}/warehouses", command[command.index("--url") + 1])
        self.assertTrue(any(arg.endswith("page%2B%2F%3D") for arg in commands[7]))
        self.assertEqual({p.name for p in self.workspace.iterdir()},
                         self.helper["PRESENTATION"] | {"Caldova_Gold.Warehouse"})
        model = self.workspace / self.helper["MODEL_EXPRESSION"]
        self.assertIn(f'Sql.Database("dev.datawarehouse.fabric.microsoft.com", "{self.item["id"]}")',
                      model.read_text())
        model.write_text("reader edit")
        with self.assertRaisesRegex(SystemExit, "Refusing to overwrite"):
            self.configure()
        self.assertEqual(model.read_text(), "reader edit")

    def test_refuses_ambiguous_or_incomplete_bindings_before_writing(self):
        one = dict(matches=[self.item])
        for responses, error in (
            ([dict(matches=[])], "found 0"),
            ([dict(matches=[self.item], token="next"), one], "found 2"),
            ([one, dict(self.item, workspaceId=self.tenant)], "don't match"),
            ([one, dict(self.item, id=self.tenant)], "don't match"),
            ([one, dict(self.item, properties=None)], "no SQL endpoint"),
            ([one, dict(self.item, properties={"connectionString": "invalid"})], "hostname"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(SystemExit, error):
                self.configure(*responses, branch="setup/presentation")
        with self.assertRaisesRegex(SystemExit, "different tenant"):
            self.configure(tenant=self.dev)
        with self.assertRaisesRegex(SystemExit, "private clone root"):
            self.configure(branch="preview/owner")
        self.assertEqual([p.name for p in self.workspace.iterdir()], ["Caldova_Gold.Warehouse"])

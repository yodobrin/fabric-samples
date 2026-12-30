"""Exercise hosted checkpoint lookup with simulated build history."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release_history as history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.args = ("parent", "anchor", "pipeline", ["dev", "test", "production"])
        self.artifact = {"name": history.marker(*self.args), "expired": False}

    def lookup(self, env, *rows):
        with patch.dict(os.environ, env, clear=True), patch("requests.get") as get:
            get.side_effect = [Mock(status_code=200, json=Mock(return_value=row)) for row in rows]
            return history.previous_run(*self.args)

    def test_github_requires_successful_parent_and_matching_unexpired_artifact(self):
        env = dict(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="example/practice", CALDOVA_HISTORY_TOKEN="mock")
        run = dict(id=7, conclusion="success", head_sha="parent")
        for change in [{"expired": True}, {"name": "tested"}, {}]:
            args = (env, {"workflow_runs": [run]}, {"artifacts": [{**self.artifact, **change}]})
            if change:
                with self.assertRaisesRegex(ValueError, "checkpoint"):
                    self.lookup(*args)
            else:
                self.assertEqual(self.lookup(*args), 7)
        for status in ("failure", "cancelled", None):
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                self.lookup(env, {"workflow_runs": [dict(run, conclusion=status)]})

    def test_azure_rejects_incomplete_parent_even_if_an_older_run_succeeded(self):
        env = dict(TF_BUILD="True", SYSTEM_COLLECTIONURI="https://dev.azure.com/example/",
                   SYSTEM_TEAMPROJECTID="project", SYSTEM_DEFINITIONID="3", CALDOVA_HISTORY_TOKEN="mock")
        run = dict(id=4, sourceVersion="parent", status="completed", result="succeeded")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.lookup(env, {"value": [dict(run, status="inProgress"), run]})
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.lookup(env, {"value": [dict(run, sourceVersion="other")]})
        self.assertEqual(self.lookup(env, {"value": [run]}, {"value": [self.artifact]}), 4)

    def test_setup_can_find_the_baseline_behind_an_unrelated_manual_run(self):
        self.args = ("anchor", "anchor", "pipeline", ["dev", "test", "production"])
        artifact = {"name": history.marker(*self.args), "expired": False}
        azure = dict(TF_BUILD="True", SYSTEM_COLLECTIONURI="https://dev.azure.com/example/",
                     SYSTEM_TEAMPROJECTID="project", SYSTEM_DEFINITIONID="3", CALDOVA_HISTORY_TOKEN="mock")
        run = dict(id=4, sourceVersion="anchor", status="completed", result="succeeded")
        self.assertEqual(self.lookup(azure, {"value": [dict(run, id=5), run]},
                                     {"value": []}, {"value": [artifact]}), 4)
        github = dict(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="example/practice", CALDOVA_HISTORY_TOKEN="mock")
        run = dict(id=7, conclusion="success", head_sha="anchor")
        self.assertEqual(self.lookup(github, {"workflow_runs": [dict(run, conclusion="failure", id=8), run]},
                                     {"artifacts": [artifact]}), 7)

"""Exercise the reader's Bash entry point without using the host toolchain."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-prerequisites.sh"


@unittest.skipUnless(os.name == "posix", "The Bash script uses POSIX tools")
class PrerequisiteTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.bin = Path(scratch.name)
        self.tool("git", "git version 2.30.0")
        self.tool("python3.11", "3.11.1")
        self.tool("java", 'openjdk version "17.0.1"')

    def tool(self, name, version):
        path = self.bin / name
        path.write_text(f"#!/bin/sh\necho '{version}'\n")
        path.chmod(0o755)

    def check(self, *args, **settings):
        return subprocess.run(
            ["bash", str(SCRIPT), *args], executable="/bin/bash",
            env={"PATH": str(self.bin), **settings}, capture_output=True, text=True,
        )

    def test_local_needs_no_cloud_tools(self):
        self.assertEqual(self.check().returncode, 0)
        result = self.check("--live")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Terraform", result.stderr)
        self.assertIn("Azure CLI", result.stderr)

    def test_azure_release_requires_a_production_approver(self):
        pipeline = yaml.safe_load((SCRIPT.parents[1] / "azure-pipelines.yml").read_text())
        checks = pipeline["stages"][0]["jobs"][0]["steps"]
        validate = next(step["bash"] for step in checks if "bash" in step)
        offline = 'pip() { :; }\npython() { echo "$@"; }\n' + validate
        env = {
            "PATH": str(self.bin), "BUILD_SOURCEBRANCH": "refs/heads/dev",
            "BUILD_REASON": "IndividualCI", "CALDOVA_ENABLED": "true", "CALDOVA_BASE": "base",
        }

        def run(**settings):
            return subprocess.run(
                ["/bin/bash", "-c", offline], env={**env, **settings},
                text=True, capture_output=True,
            )

        for settings in ({}, {"CALDOVA_APPROVERS": " , "}):
            result = run(**settings)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("CALDOVA_APPROVERS", result.stderr)
        self.assertIn("--release --base base", run(CALDOVA_APPROVERS="reviewers").stdout)
        self.assertEqual(run(CALDOVA_ENABLED="false").returncode, 0)
        self.assertEqual(run(BUILD_REASON="PullRequest").returncode, 0)

    def test_java_home_takes_precedence_and_reports_other_failures(self):
        self.tool("git", "git version 2.29.0")
        result = self.check(JAVA_HOME=str(self.bin / "missing"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("JAVA_HOME", result.stderr)
        self.assertIn("Git", result.stderr)
        self.assertNotIn("Machine checks passed", result.stdout)

    def test_rejects_other_java_versions(self):
        for version in ('openjdk version "21.0.2"', 'java version "1.8.0_392"'):
            with self.subTest(version=version):
                self.tool("java", version)
                result = self.check()
                self.assertEqual(result.returncode, 1)
                self.assertIn("Java 17", result.stderr)

    def test_live_terraform_range(self):
        self.tool("az", "2.85.0")
        for version, expected in [("1.10.9", 1), ("1.11.0", 0), ("1.14.3", 0), ("2.0.0", 1)]:
            with self.subTest(version=version):
                self.tool("terraform", f"Terraform v{version}\non linux_amd64")
                result = self.check("--live")
                self.assertEqual(result.returncode, expected, result.stderr)

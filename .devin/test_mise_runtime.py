"""Checks for the runtime mise stand-in that ships in the tool images."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("mise-runtime.sh")


class MiseRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        installs = root / "installs"
        for path in ("node/22.24.0/bin", "java/openjdk-21.0.2/bin", "npm-playwright-test/1.65.2/bin"):
            (installs / path).mkdir(parents=True)
        (installs / "node/22").symlink_to("22.24.0")
        (installs / "java/openjdk-21").symlink_to("openjdk-21.0.2")
        tool = installs / "node/22.24.0/bin/tool-on-path"
        tool.write_text("#!/bin/sh\necho \"$GREETING\"\n")
        tool.chmod(0o755)
        (root / "env.sh").write_text(
            f"installs={installs}\n"
            f"export PATH={installs}/node/22.24.0/bin:\"$PATH\"\n"
            "export GREETING=from-env\n"
        )
        self.env = dict(os.environ, DEVIN_TOOLS_ROOT=str(root))

    def tearDown(self):
        self.directory.cleanup()

    def run_mise(self, *args):
        return subprocess.run(["bash", str(SCRIPT), *args], env=self.env, text=True, capture_output=True)

    def test_installed_versions_run_with_the_tool_environment(self):
        result = self.run_mise("exec", "node@22", "java@openjdk-21", "npm:@playwright/test@1.65.2", "--", "tool-on-path")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "from-env")

    def test_missing_versions_never_run(self):
        for spec in ("node@20", "go@1.25", "java@openjdk-17"):
            result = self.run_mise("exec", spec, "--", "tool-on-path")
            self.assertEqual(result.returncode, 1, spec)
            self.assertIn("not installed", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_which_uses_tool_paths(self):
        result = self.run_mise("which", "tool-on-path")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip().endswith("node/22.24.0/bin/tool-on-path"))

    def test_install_is_refused(self):
        result = self.run_mise("install", "node@20")
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()

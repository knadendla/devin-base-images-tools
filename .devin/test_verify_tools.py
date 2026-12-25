"""Small boundary checks for the offline tool verifier; no downloads required."""

import contextlib
import io
from pathlib import Path
import subprocess
import tomllib
import unittest
from unittest.mock import patch

from verify_tools import verify


def installed(args, **kwargs):
    version = args[args.index("--") - 1].rsplit("-", 1)[-1].split("@")[-1]
    if args[-2:] == ["npm", "--version"]:
        version = "10.8.2"
    elif args[-3:] == ["corepack", "yarn", "--version"]:
        version = "4.11.0"
    return subprocess.CompletedProcess(args, 0, version)


class VerifyToolsTest(unittest.TestCase):
    def test_node_and_go_are_separate(self):
        root = Path(__file__).parent
        node = tomllib.loads((root / "node/mise.toml").read_text())["tools"]
        go = tomllib.loads((root / "go/mise.toml").read_text())["tools"]
        self.assertIn("node", node)
        self.assertNotIn("go", node)
        self.assertIn("go", go)
        self.assertNotIn("node", go)

    def run_verifier(self, command):
        with patch("verify_tools.subprocess.run", side_effect=command):
            with contextlib.redirect_stdout(io.StringIO()):
                for manifest in sorted(Path(__file__).parent.glob("*/mise.toml")):
                    verify(manifest)

    def test_all_versions_run_without_auto_install(self):
        requests = []

        def available(args, **kwargs):
            self.assertEqual(kwargs["env"]["MISE_AUTO_INSTALL"], "false")
            requests.append(args)
            return installed(args, **kwargs)

        self.run_verifier(available)
        self.assertIn("java@oracle-graalvm-21", [args[2] for args in requests])
        self.assertIn("python@3.13", [args[2] for args in requests])
        self.assertIn("go@1.25", [args[2] for args in requests])
        self.assertIn("awscli@2", [args[2] for args in requests])
        self.assertIn("terraform@1.14", [args[2] for args in requests])
        self.assertIn("helm@3.19", [args[2] for args in requests])
        self.assertIn(
            ["mise", "exec", "java@openjdk-21", "gradle@8.14.3", "--", "gradle", "--version"],
            requests,
        )
        for node_version in ("20", "22", "26"):
            self.assertIn(["mise", "exec", f"node@{node_version}", "--", "npm", "--version"], requests)
            self.assertIn(["mise", "exec", f"node@{node_version}", "--", "corepack", "yarn", "--version"], requests)

    def test_missing_npm_fails(self):
        def missing_npm(args, **kwargs):
            if args[-2:] == ["npm", "--version"]:
                raise subprocess.CalledProcessError(1, args)
            return installed(args, **kwargs)

        with self.assertRaises(subprocess.CalledProcessError):
            self.run_verifier(missing_npm)

    def test_wrong_yarn_fails(self):
        def wrong_yarn(args, **kwargs):
            if args[-3:] == ["corepack", "yarn", "--version"]:
                return subprocess.CompletedProcess(args, 0, "1.22.22")
            return installed(args, **kwargs)

        with self.assertRaisesRegex(RuntimeError, "Unexpected yarn version"):
            self.run_verifier(wrong_yarn)

    def test_missing_tool_fails(self):
        def missing(args, **kwargs):
            raise subprocess.CalledProcessError(1, args)

        with self.assertRaises(subprocess.CalledProcessError):
            self.run_verifier(missing)

    def test_wrong_version_fails(self):
        with self.assertRaises(RuntimeError):
            self.run_verifier(lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "version 99"))


if __name__ == "__main__":
    unittest.main()

"""Small boundary checks for the offline tool verifier; no downloads required."""

import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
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
    def test_global_blueprint_loads_all_images_and_stops_on_failure(self):
        template = Path(__file__).with_name("global.yaml").read_text()
        script = textwrap.dedent(template.split("initialize: |\n", 1)[1].split("\nknowledge:", 1)[0])
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            log = scratch / "docker.log"
            docker = scratch / "docker"
            docker.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$*" >> "$COMMAND_LOG"\n'
                'if [ "$1" = run ] && [ "$5" = "${FAIL_IMAGE:-}" ]; then exit 1; fi\n'
                '[ "$1 $2" != "image inspect" ]\n'
            )
            docker.chmod(0o755)
            override = "registry.example.test/tools/go:pinned"
            archive = str(scratch / "python-image.tar.gz")
            environment = {
                "PATH": str(scratch) + os.pathsep + os.defpath,
                "COMMAND_LOG": str(log),
                "DEVIN_GO_IMAGE": override,
                "FILE_PYTHON_IMAGE_TAR_GZ": archive,
            }
            subprocess.run(["bash", "-euc", script], cwd=scratch, env=environment, check=True)
            calls = log.read_text().splitlines()
            runs = [call for call in calls if call.startswith("run ")]
            self.assertEqual(len(runs), 7)
            for group, call in zip(("java", "python", "node", "go", "dotnet", "platform", "testing"), runs):
                tag = "playwright-1.65.2-noble" if group == "testing" else "ubi9-2026-12-25"
                image = override if group == "go" else f"ghcr.io/knadendla/devin-base-images-tools/{group}:{tag}"
                options = "--rm --network none --init --shm-size=1g" if group == "testing" else "--rm --network none"
                self.assertEqual(call, f"run {options} {image} python3.12 /opt/devin-tools/verify_tools.py /opt/devin-tools/{group}/mise.toml")
            self.assertIn("load --input " + archive, calls)
            self.assertIn("pull " + override, calls)

            log.write_text("")
            environment["FAIL_IMAGE"] = "ghcr.io/knadendla/devin-base-images-tools/python:ubi9-2026-12-25"
            result = subprocess.run(["bash", "-euc", script], cwd=scratch, env=environment)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(sum(call.startswith("run ") for call in log.read_text().splitlines()), 2)

    def test_node_and_go_are_separate(self):
        root = Path(__file__).parent
        node = tomllib.loads((root / "node/mise.toml").read_text())["tools"]
        go = tomllib.loads((root / "go/mise.toml").read_text())["tools"]
        self.assertIn("node", node)
        self.assertNotIn("go", node)
        self.assertIn("go", go)
        self.assertNotIn("node", go)

    def test_playwright_package_matches_the_browser_image(self):
        root = Path(__file__).parent
        tools = tomllib.loads((root / "testing/mise.toml").read_text())["tools"]
        version = tools["npm:@playwright/test"]
        self.assertIn(
            f"FROM mcr.microsoft.com/playwright:v{version}-noble AS testing",
            (root.parent / "Dockerfile").read_text(),
        )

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
        self.assertIn("npm:@playwright/test@1.65.2", [args[2] for args in requests])
        self.assertIn(
            ["mise", "exec", "--", "node", str(Path(__file__).with_name("testing") / "smoke.cjs")],
            requests,
        )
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

    def test_browser_failure_fails_verification(self):
        def failed_browser(args, **kwargs):
            if args[-1].endswith("smoke.cjs"):
                raise subprocess.CalledProcessError(1, args)
            return installed(args, **kwargs)

        with self.assertRaises(subprocess.CalledProcessError):
            self.run_verifier(failed_browser)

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

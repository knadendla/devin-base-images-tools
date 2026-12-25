"""Checks for verify-tools.sh and the global template; no downloads required."""

import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import tomllib
import unittest

HERE = Path(__file__).parent
VERIFIER = HERE / "verify-tools.sh"
GROUPS = ("java", "python", "node", "go", "dotnet", "platform", "testing")

# Stands in for mise: logs each call and prints the version the call asked for.
FAKE_MISE = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$MISE_LOG"
if [ -n "${FAIL_MATCH:-}" ] && [[ "$*" == *"$FAIL_MATCH"* ]]; then exit 1; fi
shift
spec=""
if [ "$1" != -- ]; then spec=$1; shift; fi
shift
case "$*" in
  "npm --version") echo 10.8.2 ;;
  "corepack yarn --version") echo "${YARN_VERSION:-4.11.0}" ;;
  *smoke.cjs) echo "ok: chromium browser" ;;
  *) version=${spec##*@}; echo "${TOOL_OUTPUT:-tool version ${version##*-}}" ;;
esac
"""


class VerifyToolsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.scratch = Path(directory.name)
        mise = self.scratch / "mise"
        mise.write_text(FAKE_MISE)
        mise.chmod(0o755)
        self.log = self.scratch / "mise.log"
        self.env = dict(os.environ, PATH=f"{self.scratch}{os.pathsep}{os.environ['PATH']}",
                        MISE_LOG=str(self.log))

    def verify(self, manifest, **env):
        return subprocess.run(["bash", str(VERIFIER), str(manifest)], env={**self.env, **env},
                              text=True, capture_output=True)

    def verify_all(self, **env):
        return [self.verify(HERE / group / "mise.toml", **env) for group in GROUPS]

    def calls(self):
        return self.log.read_text().splitlines()

    def test_every_image_passes_and_never_installs(self):
        for result in self.verify_all():
            self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        for expected in (
            "exec java@openjdk-21 -- java -version",
            "exec java@openjdk-21 -- javac -version",
            "exec maven@3.9.1 -- mvn --version",
            "exec node@22 -- node --version",
            "exec node@22 -- npm --version",
            "exec node@22 -- corepack yarn --version",
            "exec npm:corepack@0.34.7 -- corepack --version",
            "exec go@1.25 -- go version",
            "exec npm:@playwright/test@1.65.2 -- playwright --version",
            "exec jq@1.8.1 -- jq --version",
            "exec python@3.13 -- python --version",
            "exec dotnet@11.0.101 -- dotnet --version",
            "exec awscli@2 -- aws --version",
            "exec terraform@1.14 -- terraform version",
            "exec helm@3.19 -- helm version --short",
            "exec kubectl@1.34 -- kubectl version --client=true --output=json",
            f"exec -- node {HERE / 'testing' / 'smoke.cjs'}",
        ):
            self.assertIn(expected, calls)
        self.assertFalse([call for call in calls if call.split()[0] != "exec"])

    def test_each_manifest_pins_one_version_per_tool(self):
        for group in GROUPS:
            tools = tomllib.loads((HERE / group / "mise.toml").read_text())["tools"]
            for tool, version in tools.items():
                self.assertIsInstance(version, str, f"{group}: {tool}")

    def test_version_lists_are_rejected(self):
        manifest = self.scratch / "node" / "mise.toml"
        manifest.parent.mkdir()
        manifest.write_text('[tools]\nnode = ["22", "20"]\n')
        result = self.verify(manifest)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("one quoted version per tool", result.stderr)

    def test_unknown_tool_fails(self):
        manifest = self.scratch / "other" / "mise.toml"
        manifest.parent.mkdir()
        manifest.write_text('[tools]\nrust = "1.80"\n')
        self.assertIn("no check defined for rust", self.verify(manifest).stderr)

    def test_failures_fail_verification(self):
        cases = {
            "missing tool": {"FAIL_MATCH": "go version"},
            "missing npm": {"FAIL_MATCH": "npm --version"},
            "failed browser": {"FAIL_MATCH": "smoke.cjs"},
            "wrong yarn": {"YARN_VERSION": "1.22.22"},
            "wrong version": {"TOOL_OUTPUT": "version 99"},
        }
        for name, env in cases.items():
            with self.subTest(name):
                results = self.verify_all(**env)
                self.assertTrue(any(result.returncode != 0 for result in results), name)

    def test_node_and_go_are_separate(self):
        node = tomllib.loads((HERE / "node/mise.toml").read_text())["tools"]
        go = tomllib.loads((HERE / "go/mise.toml").read_text())["tools"]
        self.assertIn("node", node)
        self.assertNotIn("go", node)
        self.assertIn("go", go)
        self.assertNotIn("node", go)

    def test_playwright_package_matches_the_image_tag(self):
        version = tomllib.loads((HERE / "testing/mise.toml").read_text())["tools"]["npm:@playwright/test"]
        self.assertIn(f'"${{IMAGE_PREFIX}}/testing:playwright-{version}-noble"',
                      (HERE.parent / "docker-bake.hcl").read_text())

    def test_global_blueprint_loads_all_images_and_stops_on_failure(self):
        template = (HERE / "global.yaml").read_text()
        script = textwrap.dedent(template.split("initialize: |\n", 1)[1].split("\nknowledge:", 1)[0])
        log = self.scratch / "docker.log"
        docker = self.scratch / "docker"
        docker.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" >> "$COMMAND_LOG"\n'
            'if [ "$1" = run ] && [ "$5" = "${FAIL_IMAGE:-}" ]; then exit 1; fi\n'
            '[ "$1 $2" != "image inspect" ]\n'
        )
        docker.chmod(0o755)
        override = "registry.example.test/tools/go:pinned"
        archive = str(self.scratch / "node-image.tar.gz")
        environment = {"PATH": str(self.scratch) + os.pathsep + os.defpath, "COMMAND_LOG": str(log),
                       "DEVIN_GO_IMAGE": override, "FILE_NODE_IMAGE_TAR_GZ": archive}
        subprocess.run(["bash", "-euc", script], cwd=self.scratch, env=environment, check=True)
        calls = log.read_text().splitlines()
        runs = [call for call in calls if call.startswith("run ")]
        self.assertEqual(len(runs), len(GROUPS))
        for group, call in zip(GROUPS, runs):
            tag = "playwright-1.65.2-noble" if group == "testing" else "noble-2026-12-25"
            image = override if group == "go" else f"ghcr.io/knadendla/devin-base-images-tools/{group}:{tag}"
            options = "--rm --network none --init --shm-size=1g" if group == "testing" else "--rm --network none"
            self.assertEqual(call, f"run {options} {image} bash /opt/devin-tools/verify-tools.sh /opt/devin-tools/{group}/mise.toml")
        self.assertIn("load --input " + archive, calls)
        self.assertIn("pull " + override, calls)

        log.write_text("")
        environment["FAIL_IMAGE"] = "ghcr.io/knadendla/devin-base-images-tools/python:noble-2026-12-25"
        result = subprocess.run(["bash", "-euc", script], cwd=self.scratch, env=environment)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sum(call.startswith("run ") for call in log.read_text().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()

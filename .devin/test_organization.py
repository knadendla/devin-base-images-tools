"""Exercise the shared runner without Docker or downloads."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest


class OrganizationTest(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name).resolve()
        self.repo = self.root / "repo with spaces"
        (self.repo / "src/cart").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        home = self.root / "home"
        home.mkdir()
        self.log = self.root / "calls.jsonl"
        docker = self.root / "docker"
        docker.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "with open(os.environ['COMMAND_LOG'], 'a') as log:\n"
            "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "sys.exit(int(os.environ.get('DOCKER_EXIT', '0')))\n"
        )
        docker.chmod(0o755)
        stat = self.root / "stat"
        stat.write_text("#!/bin/sh\nprintf '987\\n'\n")
        stat.chmod(0o755)
        self.env = dict(os.environ, HOME=str(home),
                        PATH=str(self.root) + os.pathsep + os.defpath,
                        COMMAND_LOG=str(self.log), ENVRC=str(self.root / "envrc"))
        template = Path(__file__).with_name("organization.yaml").read_text()
        initialize = textwrap.dedent(template.split("initialize: |\n", 1)[1].split("\nmaintenance:", 1)[0])
        subprocess.run(["bash", "-euc", initialize], env=self.env, check=True)
        self.runner = home / ".local/bin/developer-tools"
        self.log.write_text("")

    def run_tool(self, *args):
        return subprocess.run(["bash", str(self.runner), *args], cwd=self.repo,
                              env=self.env, capture_output=True, text=True)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_versions_paths_and_arguments_are_preserved(self):
        image = "registry.example.test/java@sha256:approved"
        self.env["DEVIN_JAVA_IMAGE"] = image
        result = self.run_tool("java", "src/cart", "java@openjdk-21", "maven@3.9.1",
                               "--", "mvn", "test", "-Dlabel=with spaces")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.calls()[0]
        self.assertEqual(args[args.index(image) + 1:], [
            "mise", "exec", "java@openjdk-21", "maven@3.9.1", "--", "bash", "-euc",
            'cd -- "$1"; shift; exec "$@"', "run-tool", str(self.repo / "src/cart"),
            "mvn", "test", "-Dlabel=with spaces"])
        self.assertIn(f"type=bind,source={self.repo},target={self.repo}", args)
        self.assertIn("/opt/devin-tools/java", args)
        self.assertIn("MISE_GLOBAL_CONFIG_FILE=/opt/devin-tools/java/mise.toml", args)
        self.assertIn("MISE_AUTO_INSTALL=false", args)
        self.assertIn("never", args)
        self.assertNotIn("/var/run/docker.sock:/var/run/docker.sock", args)

    def test_browser_defaults_and_docker_integration(self):
        result = self.run_tool("testing", ".", "--", "playwright", "--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.calls()[0]
        self.assertIn("ghcr.io/knadendla/devin-base-images-tools/testing:playwright-1.65.2-noble", args)
        self.assertIn("MISE_DATA_DIR=/home/pwuser/.local/share/mise", args)
        self.assertIn("--shm-size=1g", args)
        result = self.run_tool("--docker", "go", ".", "go@1.25", "--", "go", "test", "./...")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.calls()[1]
        self.assertIn("/var/run/docker.sock:/var/run/docker.sock", args)
        self.assertEqual(args[args.index("--group-add") + 1], "987")
        self.assertEqual(args[args.index("--network") + 1], "host")

    def test_invalid_input_never_starts_a_container(self):
        for args in [("unknown", ".", "--", "true"), ("java", "..", "--", "true"),
                     ("node", ".", "node@22", "missing-separator")]:
            with self.subTest(args=args):
                self.assertNotEqual(self.run_tool(*args).returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_container_failure_is_propagated(self):
        self.env["DOCKER_EXIT"] = "7"
        self.assertEqual(self.run_tool("node", ".", "node@22", "--", "yarn", "build").returncode, 7)


if __name__ == "__main__":
    unittest.main()

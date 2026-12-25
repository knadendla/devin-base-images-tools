#!/usr/bin/env python3
"""Run every requested tool without allowing mise to install missing versions."""

import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib


def verify(manifest):
    commands = {
        "java": ["java", "-version"],
        "node": ["node", "--version"],
        "python": ["python", "--version"],
        "go": ["go", "version"],
        "maven": ["mvn", "--version"],
        "gradle": ["gradle", "--version"],
        "dotnet": ["dotnet", "--version"],
        "npm:corepack": ["corepack", "--version"],
        "npm:@playwright/test": ["playwright", "--version"],
        "awscli": ["aws", "--version"],
        "terraform": ["terraform", "version"],
        "helm": ["helm", "version", "--short"],
        "kubectl": ["kubectl", "version", "--client=true", "--output=json"],
        "jq": ["jq", "--version"],
    }
    environment = dict(
        os.environ,
        MISE_AUTO_INSTALL="false",
        MISE_GLOBAL_CONFIG_FILE=str(manifest.resolve()),
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
    )
    tools = tomllib.loads(manifest.read_text())["tools"]
    for tool, versions in tools.items():
        for version in versions if isinstance(versions, list) else [versions]:
            selected = [f"{tool}@{version}"]
            if tool == "gradle":
                selected.insert(0, "java@openjdk-21")
            result = subprocess.run(
                ["mise", "exec", *selected, "--", *commands[tool]],
                env=environment,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=True,
            )
            requested = str(version).rsplit("-", 1)[-1]
            if not re.search(r"(?<!\d)" + re.escape(requested) + r"(?!\d)", result.stdout):
                raise RuntimeError(f"{tool}@{version}: unexpected output: {result.stdout}")
            print(f"ok: {tool}@{version}", flush=True)
            if tool == "node":
                for package, command in (
                    ("npm", ["npm", "--version"]),
                    ("yarn", ["corepack", "yarn", "--version"]),
                ):
                    package_version = subprocess.run(
                        ["mise", "exec", f"node@{version}", "--", *command],
                        env=environment,
                        text=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        check=True,
                    ).stdout.strip()
                    expected = r"\d+\.\d+\.\d+" if package == "npm" else r"4\.11\.0"
                    if not re.fullmatch(expected, package_version):
                        raise RuntimeError(f"Unexpected {package} version for Node {version}: {package_version}")
                    print(f"ok: {package}@{package_version} on node@{version}", flush=True)
            if tool == "java":
                subprocess.run(
                    ["mise", "exec", f"java@{version}", "--", "javac", "-version"],
                    env=environment,
                    check=True,
                )
                if version.startswith("oracle-graalvm-"):
                    subprocess.run(
                        ["mise", "exec", f"java@{version}", "--", "native-image", "--version"],
                        env=environment,
                        check=True,
                    )

    if manifest.parent.name == "testing":
        subprocess.run(
            ["mise", "exec", "--", "node", str(manifest.with_name("smoke.cjs").resolve())],
            env=environment,
            check=True,
        )

if __name__ == "__main__":
    verify(Path(sys.argv[1]))

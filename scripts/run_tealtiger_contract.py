"""Exercise the installed TealTiger MCP entry point against a reviewed tool list."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "tealtiger-mcp"
MERGE = "80d4ae8ebdb3da3634a55b19080bdef220ffcc2b"
SOURCE = (
    f"tealtiger-mcp @ git+https://github.com/agentguard-ai/tealtiger.git@{MERGE}"
    "#subdirectory=packages/tealtiger-mcp"
)


def install(env: Path, package: str) -> Path:
    subprocess.run(["uv", "venv", "--no-project", "--python", "3.11", env], check=True)
    scripts = env / ("Scripts" if os.name == "nt" else "bin")
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--strict",
            "--python",
            env,
            "--constraints",
            EXAMPLE / "constraints.txt",
            package,
        ],
        check=True,
    )
    return scripts / ("tealtiger-mcp.exe" if os.name == "nt" else "tealtiger-mcp")


def check(server: Path, output: Path, *, missing: list[str]) -> None:
    env = os.environ.copy()
    env.pop("TEALTIGER_MCP_POLICY_FILE", None)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "mcp_statecheck.cli",
            "check",
            "--expect-tools",
            EXAMPLE / "tools.json",
            "--timeout",
            "120",
            "--output",
            output,
            "--stdio",
            "--",
            server,
        ],
        env=env,
        timeout=180,
    )
    expected = 1 if missing else 0
    if result.returncode != expected:
        raise SystemExit(
            f"{output.name}: expected exit {expected}, got {result.returncode}"
        )

    run = json.loads(output.read_bytes())
    if any(a["method"] == "tools/call" for a in run["canonical_actions"]):
        raise SystemExit(f"{output.name}: unexpected tool invocation")
    if missing:
        failure = run["failure"]
        if failure["kind"] != "contract.tool_names" or failure["evidence"] != {
            "missing": missing,
            "unexpected": [],
            "duplicates": [],
        }:
            raise SystemExit(f"{output.name}: unexpected failure evidence")
    elif run["generation"]["outcome"] != "passed":
        raise SystemExit(f"{output.name}: the check did not pass")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("artifacts/tmp/tealtiger"))
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        current = install(Path(tmp) / "merge", SOURCE)
        first, second = output / "merge.json", output / "repeat.json"
        check(current, first, missing=[])
        check(current, second, missing=[])
        subprocess.run(
            [sys.executable, "-m", "mcp_statecheck.cli", "compare", first, second],
            check=True,
        )
        previous = install(Path(tmp) / "previous", "tealtiger-mcp==1.1.0")
        check(
            previous,
            output / "pypi-1.1.0.json",
            missing=["evaluate_action", "policy_status"],
        )
    print(
        "TealTiger matched twice. The 1.1.0 wheel lacked exactly the two expected tools."
    )


if __name__ == "__main__":
    main()

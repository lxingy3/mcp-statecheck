"""Check client-specific catalog diffs across two published Playwright MCP builds."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from .run_m4_acceptance import AcceptanceError, _atomic_write, _run
    from .run_m5_external_canary import _isolated_environment
else:
    from run_m4_acceptance import AcceptanceError, _atomic_write, _run
    from run_m5_external_canary import _isolated_environment

PACKAGES = (
    Path(__file__).resolve().parents[1] / "benchmarks" / "external" / "playwright-mcp"
)
CHECKER = [sys.executable, "-m", "mcp_statecheck.cli"]
PROTOCOL = "2025-11-25"

DEFAULT_CHANGES = {
    "browser_evaluate": {
        "added": ["/inputSchema/properties/format"],
        "changed": [],
        "removed": [],
    },
    "browser_take_screenshot": {
        "added": ["/inputSchema/properties/omitBackground"],
        "changed": [],
        "removed": [],
    },
}
ROUTE_CHANGES = {
    "browser_route": {
        "added": [
            "/inputSchema/properties/abort",
            "/inputSchema/properties/allowOrigin",
            "/inputSchema/properties/bodyFile",
            "/inputSchema/properties/resourceType",
            "/inputSchema/properties/upstream",
        ],
        "changed": ["/inputSchema/properties/headers/description"],
        "removed": [],
    }
}


def _summarize(title: str, details: dict) -> None:
    lines = [f"#### {title}", ""]
    for name, changes in details.items():
        for kind, paths in changes.items():
            lines.extend(f"- `{name}` {kind} `{path}`" for path in paths)
    print(title)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as handle:
            print("\n".join(lines), file=handle, end="\n\n")


def verify(work: Path, output: Path) -> None:
    environment = _isolated_environment(work)
    npm = shutil.which("npm")
    node = shutil.which("node")
    if not npm or not node:
        raise AcceptanceError("Node.js and npm are required")
    for manifest in ("package.json", "package-lock.json"):
        shutil.copy2(PACKAGES / manifest, work / manifest)
    _run(
        [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
        cwd=work,
        environment=environment,
        timeout=180,
        label="install Playwright MCP releases",
    )

    for profile, flags in (("default", []), ("network", ["--caps=network"])):
        for side in ("baseline", "candidate"):
            server = work / "node_modules" / side / "cli.js"
            snapshot = output / f"{profile}-{side}.json"
            _run(
                [
                    *CHECKER,
                    "check",
                    "--protocol-version",
                    PROTOCOL,
                    "--timeout",
                    "10",
                    "--output",
                    snapshot,
                    "--stdio",
                    "--",
                    node,
                    server,
                    "--isolated",
                    *flags,
                ],
                cwd=work,
                environment=environment,
                timeout=45,
                label=f"capture {profile} {side}",
            )

    def compare(label: str, profile: str, expected: dict, *tools: str) -> None:
        command = [
            *CHECKER,
            "compare",
            output / f"{profile}-baseline.json",
            output / f"{profile}-candidate.json",
            "--details",
        ]
        for tool in tools:
            command.extend(["--tool", tool])
        result = _run(
            command,
            cwd=work,
            environment=environment,
            timeout=30,
            label=label,
            expected=(1,) if expected else (0,),
        )
        diff = json.loads(result.stdout)
        _atomic_write(output / f"{label}.json", diff)
        reference = {
            "schema_version": 1,
            "protocol_version": PROTOCOL,
            "transport": "stdio",
            "added": [],
            "removed": [],
            "changed": {name: ["inputSchema"] for name in expected},
            "details": expected,
            "tools_capability_changed": False,
            "status": "changed" if expected else "match",
        }
        if tools:
            reference["selected_tools"] = sorted(tools)
        if diff != reference:
            raise AcceptanceError(f"unexpected {label} diff: {result.stdout}")
        _summarize(
            f"{label}: {diff['status']} (exit {result.returncode})", diff["details"]
        )

    compare("default", "default", DEFAULT_CHANGES)
    compare("network", "network", DEFAULT_CHANGES | ROUTE_CHANGES)
    compare("navigation-client", "network", {}, "browser_navigate", "browser_snapshot")
    compare("routing-client", "network", ROUTE_CHANGES, "browser_route")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=Path("artifacts/tmp/playwright-upgrade")
    )
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="playwright-upgrade-") as directory:
            verify(Path(directory), output)
    except (AcceptanceError, OSError, ValueError) as exc:
        print(f"Playwright upgrade check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

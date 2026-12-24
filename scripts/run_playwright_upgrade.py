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


def _summarize(title: str, diff: dict) -> None:
    lines = [f"#### {title}", ""]
    for kind in ("added", "removed"):
        lines.extend(f"- {kind} tool `{tool}`" for tool in diff.get(kind, ()))
    for name, changes in diff.get("details", {}).items():
        for kind, paths in changes.items():
            lines.extend(f"- `{name}` {kind} `{path}`" for path in paths)
    print(title)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as handle:
            print("\n".join(lines), file=handle, end="\n\n")


def verify(work: Path, output: Path, *, history: bool = False) -> None:
    packages = PACKAGES / "history" if history else PACKAGES
    environment = _isolated_environment(work)
    npm = shutil.which("npm")
    node = shutil.which("node")
    if not npm or not node:
        raise AcceptanceError("Node.js and npm are required")
    for manifest in ("package.json", "package-lock.json"):
        shutil.copy2(packages / manifest, work / manifest)
    _run(
        [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
        cwd=work,
        environment=environment,
        timeout=180,
        label="install Playwright MCP releases",
    )

    contract = PACKAGES / "network-tools.json"
    names = [] if history else sorted(json.loads(contract.read_bytes()))

    def capture(label: str, package: str, *, network: bool = False) -> Path:
        server = work / "node_modules" / package / "cli.js"
        check_names = network and not history
        snapshot = output / f"{label}.json"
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
                *(["--expect-tools", contract] if check_names else []),
                "--stdio",
                "--",
                node,
                server,
                "--isolated",
                *(["--caps=network"] if network else []),
            ],
            cwd=work,
            environment=environment,
            timeout=45,
            label=f"capture {label}",
        )
        report = json.loads(snapshot.read_bytes())
        if any(a["method"] == "tools/call" for a in report["canonical_actions"]):
            raise AcceptanceError(f"{label} invoked a tool")
        if check_names and report["generation"].get("expected_tools") != names:
            raise AcceptanceError(f"{label} did not check the network tool list")
        return snapshot

    def compare(
        label: str,
        before: Path,
        after: Path,
        details: dict,
        *tools: str,
        added: list[str] | None = None,
        removed: list[str] | None = None,
    ) -> None:
        expected_exit = 1 if added or removed or details else 0
        command = [*CHECKER, "compare", before, after, "--details"]
        for tool in tools:
            command.extend(["--tool", tool])
        result = _run(
            command,
            cwd=work,
            environment=environment,
            timeout=30,
            label=label,
            expected=(0, 1),
        )
        diff = json.loads(result.stdout)
        _atomic_write(output / f"{label}.json", diff)
        reference = {
            "schema_version": 1,
            "protocol_version": PROTOCOL,
            "transport": "stdio",
            "added": added or [],
            "removed": removed or [],
            "changed": {name: ["inputSchema"] for name in details},
            "details": details,
            "tools_capability_changed": False,
            "status": "changed" if expected_exit else "match",
        }
        if tools:
            reference["selected_tools"] = sorted(tools)
        if diff != reference or result.returncode != expected_exit:
            raise AcceptanceError(
                f"unexpected {label} diff (exit {result.returncode}): {result.stdout}"
            )
        _summarize(f"{label}: {diff['status']} (exit {result.returncode})", diff)

    if history:
        changes = json.loads((packages / "changes.json").read_bytes())
        previous = None
        for patch in range(79, 89):
            package = f"release-{patch}"
            first = capture(f"{patch}-first", package, network=True)
            second = capture(f"{patch}-second", package, network=True)
            compare(f"{patch}-repeat", first, second, {})
            if previous is not None:
                label = f"{patch - 1}-to-{patch}"
                compare(label, previous, first, **changes[label])
            previous = first
        return

    compare(
        "default",
        capture("default-baseline", "baseline"),
        capture("default-candidate", "candidate"),
        DEFAULT_CHANGES,
    )
    before = capture("network-baseline", "baseline", network=True)
    repeat = capture("network-repeat", "baseline", network=True)
    compare("same-version", before, repeat, {})
    after = capture("network-candidate", "candidate", network=True)
    _summarize(f"All three network captures matched {len(names)} tool names", {})
    compare("network", before, after, DEFAULT_CHANGES | ROUTE_CHANGES)
    compare(
        "navigation-client", before, after, {}, "browser_navigate", "browser_snapshot"
    )
    compare("routing-client", before, after, ROUTE_CHANGES, "browser_route")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history",
        action="store_true",
        help="check restarts and adjacent upgrades across Playwright MCP 0.0.79 through 0.0.88",
    )
    parser.add_argument(
        "--output", type=Path, default=Path("artifacts/tmp/playwright-upgrade")
    )
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="playwright-upgrade-") as directory:
            verify(Path(directory), output, history=args.history)
    except (AcceptanceError, OSError, ValueError) as exc:
        print(f"Playwright upgrade check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

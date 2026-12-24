# Which tool bindings changed?

This check compares the published Playwright MCP packages 0.0.86 and
0.0.87. A client that uses navigation and snapshots can skip a schema
review on this upgrade. A client that uses routing has new options to
review. Both decisions come from the same pair of saved network catalogs.

## Reproduce the upgrade

Run from the repository root using Node.js 24.14.1, npm and uv. The script
installs the locked npm packages in a temporary directory and runs the CLI
from this checkout. Each capture starts a fresh stdio process, negotiates
MCP 2025-11-25 and reads the catalog without launching a browser or calling
tools.

```sh
uv run --locked python scripts/run_playwright_upgrade.py --output artifacts/tmp/upgrade
```

The script checks the exit codes and complete JSON diffs. It writes four
snapshots and four comparison reports. The same files are available as
`playwright-upgrade-Linux` and `playwright-upgrade-Windows` in CI.

| Report | Tool selection | Expected result |
| --- | --- | --- |
| `default.json` | All default tools | New `browser_evaluate.format` and `browser_take_screenshot.omitBackground` |
| `network.json` | All tools with `--caps=network` | The two default changes plus `browser_route` |
| `navigation-client.json` | `browser_navigate`, `browser_snapshot` | Match, exit 0 |
| `routing-client.json` | `browser_route` | Five new properties and a revised description for `headers`, exit 1 |

## Review a client's tool set offline

The first command should pass. The second should exit 1, the signal for
CI to request review. Both commands use the network profile on each side.

```sh
uv run --locked mcp-statecheck compare artifacts/tmp/upgrade/network-baseline.json artifacts/tmp/upgrade/network-candidate.json --tool browser_navigate --tool browser_snapshot --details
uv run --locked mcp-statecheck compare artifacts/tmp/upgrade/network-baseline.json artifacts/tmp/upgrade/network-candidate.json --tool browser_route --details
```

`details` groups added, removed and changed paths by tool. Each path is a
[JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901) relative to the tool
definition. For example, `/inputSchema/properties/resourceType` identifies a
new parameter. Adding or removing a subtree reports its root once. Array
edits report the array's path. The existing `added` and `removed` lists
identify whole tools.

Use the same capability flags, transport, protocol and authorization on
each side of an upgrade. A changed path indicates a structural difference.
Review the snapshots and the [server release notes](https://github.com/microsoft/playwright-mcp/releases/tag/v0.0.87)
to decide whether a client's behavior needs to change.

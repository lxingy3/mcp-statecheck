# Playwright MCP upgrade check

[0.0.86](https://github.com/microsoft/playwright-mcp/releases/tag/v0.0.86) and
[0.0.87](https://github.com/microsoft/playwright-mcp/releases/tag/v0.0.87)
both advertise the [same 29 tools](network-tools.json) with `--caps=network`.
A client that only navigates and takes snapshots sees no schema changes.
A client that builds requests for `browser_route` has five new input
properties to review.

For a wider sample, see the [ten-release comparison](history/). It
includes ten same-version controls and nine adjacent upgrades.

## Run the check

Use a checkout of this repository with uv, Python 3.12, Node.js 24.14.1 and
npm. The selection and exact-name flags are available on `main` and were
introduced after mcp-statecheck 0.2.0.

```sh
uv run --locked python scripts/run_playwright_upgrade.py --output artifacts/tmp/playwright-contract
```

The [script](../../../scripts/run_playwright_upgrade.py) installs both
published packages from the [npm lockfile](package-lock.json) in a
temporary directory. Each capture starts a fresh stdio process, negotiates
MCP 2025-11-25 and lists tools. It never calls a tool or opens a browser.

Three network captures use `check --expect-tools` with the same reviewed
list. The first two start 0.0.86 independently. Comparing those captures
checks that restarting the server leaves its catalog unchanged. The third
starts 0.0.87. Two more captures exercise the default capabilities.

## Read the results

The output directory holds five captures and five comparison reports.
The script checks each exit code and the complete diff. It exits 0 only
when all five comparisons produce the expected results.

| Report | Catalogs compared | Expected CLI result |
| --- | --- | --- |
| `same-version.json` | Two fresh 0.0.86 network captures | Match, exit 0 |
| `default.json` | 0.0.86 to 0.0.87, default capabilities | Two changed input schemas, exit 1 |
| `network.json` | Same upgrade with network enabled | Three changed input schemas, exit 1 |
| `navigation-client.json` | Network captures, navigation and snapshot only | Match, exit 0 |
| `routing-client.json` | Network captures, routing only | One changed input schema, exit 1 |

The default profile gains `browser_evaluate.format` and
`browser_take_screenshot.omitBackground`. The network profile adds one
more affected tool. Here is the `details.browser_route` value from
`routing-client.json`.

```json
{
  "added": [
    "/inputSchema/properties/abort",
    "/inputSchema/properties/allowOrigin",
    "/inputSchema/properties/bodyFile",
    "/inputSchema/properties/resourceType",
    "/inputSchema/properties/upstream"
  ],
  "changed": ["/inputSchema/properties/headers/description"],
  "removed": []
}
```

Each [JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901) starts at the
tool definition. The last path means the description on the `headers`
property changed. An added property or a description edit alone does
not establish that an existing request will fail.

## Review a client offline

After the first run, both commands read the saved network captures. No
server or npm install is needed. The first command exits 0.

```sh
uv run --locked mcp-statecheck compare artifacts/tmp/playwright-contract/network-baseline.json artifacts/tmp/playwright-contract/network-candidate.json --tool browser_navigate --tool browser_snapshot --details
```

This command exits 1. It reports the six paths above.

```sh
uv run --locked mcp-statecheck compare artifacts/tmp/playwright-contract/network-baseline.json artifacts/tmp/playwright-contract/network-candidate.json --tool browser_route --details
```

## Use this pattern in CI

Keep a reviewed list of expected names for each capability profile. Capture
both builds with the same protocol, transport, permissions and server flags.
Pass each tool the client uses to `compare` with a separate `--tool` flag.
Treat exit 1 as a request to inspect the diff. Exit 2 means the inputs
could not be compared, for example because a capture is incomplete.

[This project's CI](../../../.github/workflows/ci.yml) runs the example on
Ubuntu and Windows. Download `playwright-upgrade-Linux` or
`playwright-upgrade-Windows` from the workflow run to inspect the JSON
without installing either server.

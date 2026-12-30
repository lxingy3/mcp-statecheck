# mcp-statecheck

Stateful differential testing for Model Context Protocol implementations.

[![CI](https://github.com/lxingy3/mcp-statecheck/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lxingy3/mcp-statecheck/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/mcp-statecheck.svg)](https://pypi.org/project/mcp-statecheck/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/LICENSE)

Many MCP failures only appear across a sequence: initialize, overlap requests,
cancel one, reconnect an SSE stream, or recover from an expired session.
`mcp-statecheck` models these interactions as canonical actions and records the
wire behavior as deterministic, redacted traces.

> [!NOTE]
> Version 0.2.0 adds modern quick checks and offline comparison of tool
> catalogs. See the [release notes](docs/releases/v0.2.0.md) for the upgrade
> details.

## Quickstart

From a fresh checkout with [uv](https://docs.astral.sh/uv/) installed:

```console
git clone https://github.com/lxingy3/mcp-statecheck.git
cd mcp-statecheck
uv sync --locked
uv run mcp-statecheck check --output artifacts/quickstart.json --junit artifacts/quickstart.xml --sarif artifacts/quickstart.sarif --html artifacts/quickstart.html --stdio -- uv run python -m mcp_statecheck._controlled_peer --stdio --mode sdk-smoke
Check passed: wrote artifacts/quickstart.json
```

The released CLI can also be installed without a checkout:

```console
uv tool install mcp-statecheck==0.2.0
mcp-statecheck --version
mcp-statecheck 0.2.0
```

The same quick profile can target only a server you explicitly name:

```console
mcp-statecheck check --stdio -- python server.py
mcp-statecheck check --url http://127.0.0.1:3000/mcp
mcp-statecheck check --header-env Authorization=MCP_TOKEN --url https://example.test/mcp
```

`--header-env HEADER=ENVIRONMENT_VARIABLE` reads the complete header value
from the environment. The value is never placed in CLI arguments and is
redacted before traces or reports are stored. The bounded quick profile
initializes one session, sends `ping`, probes `tools/list` without calling any
tool, verifies response shapes, and confirms transport cleanup.

### Check a modern server

Select the revision explicitly for an MCP `2026-07-28` server:

```console
uv run mcp-statecheck check --protocol-version 2026-07-28 --url http://127.0.0.1:3000/mcp --output current.json --html current.html
```

The same option works with `--stdio -- COMMAND`. The check uses
`server/discover` to verify the revision and lists tools if the server
advertises them. The default still selects the legacy `2025-11-25` sequence.
Both checks follow `tools/list` cursors on the same connection without
invoking tools. The page limit defaults to 100 and can be set with
`--max-tool-pages`. Reaching the limit before the last page exits 2.

### Check the tools a client expects

An installed server can start normally and still omit a tool. Keep a reviewed
list such as `["echo", "status", "version"]` in `tools.json` and run this from
a source checkout with the unreleased `--expect-tools` option.

```console
uv run --locked mcp-statecheck check --expect-tools tools.json --stdio -- python server.py
```

The list must be a non-empty UTF-8 JSON array of distinct, non-blank strings.
Each name must appear exactly once across all pages. Order is irrelevant and
case matters. The same check works with `--url`. A mismatch exits 1 and lists
missing, unexpected, or repeated names. Invalid input and an exhausted page
budget exit 2. The check never calls the tools.

The [TealTiger example](examples/tealtiger-mcp/) runs two server builds
against one list and verifies the exact difference in CI.

### Compare two versions of a server

Run `check` against the old and new server builds with the same authorization
scope, protocol revision, and transport. Save the JSON artifacts as
`baseline.json` and `current.json`, then run:

```console
uv run mcp-statecheck compare baseline.json current.json
```

`compare` reads the two files locally. It prints a JSON object with added and
removed tool names, changed input or output schema fields, and whether the
server's tools capability appeared or disappeared. The command exits 0 for a
match, 1 for a change, and 2 if it cannot compare the inputs. It accepts
successful checks with the same negotiated revision and transport. A
paginated catalog must contain each page in order through the end of the
cursor chain. Rerun checks whose saved reports stop before the last page.

From a source checkout, use `--tool` for each tool a client depends on and
`--details` to see the exact paths that changed. These options are new since
0.2.0.

```console
uv run --locked mcp-statecheck compare baseline.json current.json --tool browser_navigate --tool browser_snapshot --details
```

The command checks both complete catalogs first. A selected tool appearing
or disappearing exits 1. A name absent from both catalogs exits 2, which
catches typos and disabled capabilities. Changes to unselected tools leave
the result alone. Changes to the server's tools capability always count.

The comparison ignores tool descriptions, tool order, and JSON object key
order. It compares schema structure as saved in the redacted artifacts. For
example, rearranging an enum array can register as a change even if both
schemas accept the same inputs.

### Playwright MCP upgrade example

Playwright MCP 0.0.86 and 0.0.87 expose the same **29 tool names** with
`--caps=network`. Three input schemas change. Which ones affect your client?

| Tools compared | Result |
| --- | --- |
| All 29 after restarting 0.0.86 | Match |
| All 29 after upgrading to 0.0.87 | Changes to `browser_evaluate`, `browser_take_screenshot` and `browser_route` |
| `browser_navigate` and `browser_snapshot` after upgrading | Match |
| `browser_route` after upgrading | Five new input properties and an updated description for `headers` |

Run the example from a checkout with uv, Node.js 24.14.1 and npm.

```sh
uv run --locked python scripts/run_playwright_upgrade.py --output artifacts/tmp/playwright-contract
```

The script checks both published packages against a reviewed list, then
compares their schemas without opening a browser. The
[walkthrough](benchmarks/external/playwright-mcp/) shows the exact paths
and how to repeat a client-specific comparison offline.

Across [ten consecutive Playwright MCP releases](benchmarks/external/playwright-mcp/history/),
four of nine upgrades kept every tool name but changed input schemas.
Three added parameters. One changed only a description.

For a CI job that uses the published CLI instead of this checkout, see the
[standalone Playwright example](examples/playwright-mcp-ci/). It pins
`mcp-statecheck==0.2.0` and compares Playwright MCP 0.0.82 with 0.0.83.

## What works today

| Area | Current implementation |
| --- | --- |
| Protocol state | Lifecycle, capability negotiation, pending requests, cancellation, streams, and logical sessions |
| Request identity | Internal action IDs remain separate from MCP request IDs, including duplicate concurrent IDs |
| stdio | JSON Lines subprocess transport with deadlines, bounded stderr, and child cleanup |
| Streamable HTTP | Session headers, JSON and SSE responses, reconnect cursors, status handling, and cleanup |
| Traces | Versioned JSON, deterministic writes, recursive secret redaction, and stable session aliases |
| Installable CLI | Explicit-target checks for legacy and modern servers, offline tool catalog comparison, allowlisted replay, reports, and locked SDK matrices |
| Reports | Deterministic JSON, JUnit XML, SARIF 2.1.0, and a script-free single-file HTML trace explorer |
| Automation | A JSON-argv composite Action plus the full SDK matrix and clean-package acceptance on Ubuntu nightly and macOS weekly |
| M1 controlled peers | Five original controlled scenarios exercised over real stdio or localhost HTTP connections |
| M2 controlled corpus | Five seeded RuleBasedStateMachine failures with stable signatures, shrinking, saved-trace reload, and 10-run replay |
| M3 real SDK clients | Four isolated Python and TypeScript SDK runners across two released protocol revisions and both transports, with 16/16 cells checked against saved traces |
| M5 application servers | Release-bound, allowlisted recipes drive pinned Filesystem and Git reference servers through verified state transitions and reproduce one normalized trace across ten fresh processes |
| M6.1 modern SDK clients | A separate four-cell `2026-07-28` profile covers Python `mcp 2.1.1` and TypeScript client `2.0.0` over stdio and Streamable HTTP |
| M6.2 Tasks wire profile | Three generated controlled defects across both transports, with independent state checks, minimized traces, 10-run replay, and ten conforming baselines |
| M6.3 subscription wire profile | Three controlled delivery defects across both transports, with per-subscription acknowledgement and filter checks, minimized traces, 10-run replay, and eight conforming baselines |
| M6.4 subscription lifecycle | Controlled stdio cancellation, HTTP SSE closure, abrupt disconnect and re-subscription on both transports, plus a ten-run late-delivery fault |
| M6.5 SDK subscriptions | Pinned Python and TypeScript clients exercise their native `listen` APIs over both transports, checking delivery and graceful completion in four cells |
| M6.6 SDK subscription lifecycle | Eight native-client cells cover cancellation, abrupt drops, explicit re-subscription, and tool-list refetch across both transports |
| M6.7 concurrent SDK subscriptions | Eight cells keep two native subscriptions open and check that cancelling either one preserves the other's delivery |

```mermaid
flowchart LR
    A["Canonical actions"] --> B["State reducer"]
    A --> C["stdio or Streamable HTTP"]
    C --> D["Controlled MCP peer"]
    D --> E["Wire observations"]
    B --> F["Versioned trace"]
    E --> F
    F --> G["Hypothesis shrink<br/>(five M2 controlled failures)"]
    G --> H["Saved-trace reload<br/>and 10-run replay"]
    F --> I["JSON · JUnit · SARIF · offline HTML"]
```

The checked-in [M1 acceptance report](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m1/acceptance.json) records the
pinned Python runtime, exact passing test count, and all five M1 fixture checks
within a 180-second hard deadline. CI runs the locked project on Ubuntu and
Windows.

## Reproduce the M1 baseline

Install [uv](https://docs.astral.sh/uv/), then run:

```console
uv sync --locked
uv run python scripts/run_m1_acceptance.py
uv build
```

The acceptance command runs the full test suite and writes one wire trace per
controlled fixture to `artifacts/m1/`.

## Controlled defect corpus

| Fixture | Transport | Observation preserved by M1 |
| --- | --- | --- |
| `http-error-as-timeout` | Streamable HTTP | An HTTP 503 remains distinct from a timeout |
| `duplicate-concurrent-request-id` | stdio | Two pending calls retain separate logical identities despite sharing one MCP request ID |
| `second-sse-resume-token-loss` | Streamable HTTP | Each reconnect sends the newest event ID |
| `request-before-initialized` | stdio | A request issued before initialization completes remains visible in the trace |
| `late-response-after-cancellation` | stdio | A cancelled result is cross-correlated with the later call |

For example, the HTTP error fixture records the protocol result and cleanup
state separately:

```json
{
  "fixture_id": "http-error-as-timeout",
  "transport": "streamable-http",
  "normalized_events": [
    {
      "kind": "http_error",
      "status": 503
    }
  ],
  "cleanup": {
    "client_closed": true,
    "listener_closed": true
  }
}
```

M1 preserves the observations required for detection. M2 now closes that loop
for all five controlled defects:

```console
$ uv run python scripts/run_m2_slice.py --fixture http-error-as-timeout
M2 slice passed: minimized and replayed 10 times; wrote artifacts/m2/http-error-as-timeout.json
$ uv run python scripts/run_m2_slice.py
M2 slice passed: minimized and replayed 10 times; wrote artifacts/m2/request-before-initialized.json
$ uv run python scripts/run_m2_slice.py --fixture duplicate-concurrent-request-id
M2 slice passed: minimized and replayed 10 times; wrote artifacts/m2/duplicate-concurrent-request-id.json
$ uv run python scripts/run_m2_slice.py --fixture late-response-after-cancellation
M2 slice passed: minimized and replayed 10 times; wrote artifacts/m2/late-response-after-cancellation.json
$ uv run python scripts/run_m2_slice.py --fixture second-sse-resume-token-loss
M2 slice passed: minimized and replayed 10 times; wrote artifacts/m2/second-sse-resume-token-loss.json
```

Hypothesis reduces the generated sequence to `initialize` followed by
`tools/list` for the lifecycle case, and to two overlapping `tools/call`
requests sharing one ID for the request-identity case. The cancellation case
uses fixture canaries to detect a full response cross-swap after `call-a` is
cancelled and `call-b` is pending. That oracle is enabled only for this
controlled fixture, and it verifies the cancellation request ID and both sides
of the swap without assuming a response order. A late response alone is not
classified as a failure. Each saved trace is loaded from disk and replayed
against ten fresh peers; every run produces the expected stable signature.

The HTTP slice proves that a real 503 reached the transport before a controlled
client adapter misclassifies it as a timeout. The SSE slice keeps the expected
latest cursor in the canonical action while the controlled adapter omits it on
the second reconnect, after the required initialized notification; the peer
captures the actual cursor, session, and protocol headers. Each HTTP candidate
and replay uses a fresh localhost peer, verifies client and listener cleanup,
and verifies session deletion when a session was established.

The installed replay command accepts package-controlled target recipes. This
M2 example uses the versioned `controlled-fixture` recipe:

```console
$ mcp-statecheck replay artifacts/m2/request-before-initialized.json
Replay reproduced mcp-statecheck:v1:62237ccbaf578ac57aedd89b1b34c81c01913f6541dc3d3d414fbc180fd25dc2 in 10/10 attempts
```

Reproducing the protocol or differential failure exits `1`. Invalid artifacts,
unknown recipe versions or fixture IDs, startup failures, and cleanup failures
exit `2`. The recipe schema has exactly three fields: `version`, `kind`, and
`fixture_id`. It cannot store or execute a command, URL, environment variable,
or working directory.

## Reproduce M3

The client matrix covers four pinned SDK runners, both released protocol
revisions in the benchmark, and both stdio and Streamable HTTP. It requires
`uv` and Node.js 24.14.1; the command installs the exact isolated Python and
npm dependencies:

| Runner | SDK | 2025-06-18 | 2025-11-25 |
| --- | --- | --- | --- |
| `python-v1` | `mcp 1.28.1` | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/python-v1-2025-06-18.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/python-v1-2025-06-18.json) | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/python-v1-2025-11-25.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/python-v1-2025-11-25.json) |
| `python-v2` | `mcp 2.0.0` | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/python-v2-2025-06-18.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/python-v2-2025-06-18.json) | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/python-v2-2025-11-25.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/python-v2-2025-11-25.json) |
| `typescript-v1` | `@modelcontextprotocol/sdk 1.30.0` | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/typescript-v1-2025-06-18.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/typescript-v1-2025-06-18.json) | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/typescript-v1-2025-11-25.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/typescript-v1-2025-11-25.json) |
| `typescript-v2` | `@modelcontextprotocol/client 2.0.0` | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/typescript-v2-2025-06-18.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/typescript-v2-2025-06-18.json) | [stdio](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/stdio/typescript-v2-2025-11-25.json) / [HTTP](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m3/streamable-http/typescript-v2-2025-11-25.json) |

```console
$ uv run python scripts/run_m3_client_matrix.py --check --output artifacts/m3
Matrix passed: 16/16 locked SDK transport cells match artifacts
```

The installed command uses the bundled canonical benchmark by default:

```console
$ mcp-statecheck matrix --output artifacts/matrix
Matrix passed: wrote 16 locked SDK transport traces
```

Each runner performs initialization, ping, tool discovery, and one `echo` tool
call against a controlled peer. For each protocol revision, all four runners
produce the same normalized events. The HTTP traces additionally prove
post-initialize session and protocol header preservation, valid content
negotiation, session deletion, and listener cleanup. The check also forces one
Python and one TypeScript SDK call per transport to hit the outer timeout and
verifies cleanup.

## Modern stateless matrix

MCP `2026-07-28` is a separate protocol era, not another version cell in the
legacy matrix. The M6.1 profile pins Python `mcp 2.1.1` and TypeScript
`@modelcontextprotocol/client 2.0.0`, then runs both clients over stdio and
Streamable HTTP.

```console
$ uv run mcp-statecheck matrix --profile modern --check --output artifacts/m6/matrix
Matrix passed: 4/4 locked SDK transport cells match artifacts
```

Each cell sends `server/discover`, `tools/list`, and one `echo` tool call. The
oracle checks namespaced per-request metadata; the required HTTP protocol,
method, and tool-name routing headers; the absence of protocol sessions and
standalone GET streams; and normalized differential equality. Four additional
hang probes force each SDK and transport through the outer deadline and prove
adapter, child-process, and listener cleanup. Three complete runs must remain
byte-identical before the checked evidence is accepted.

The default legacy profile and its 16 saved traces remain unchanged. This is a
bounded valid-client profile: Tasks, subscriptions, modern cancellation
sequences, custom `x-mcp-header` parameters, arbitrary targets, and the `deep`
profile remain outside this slice.

## Tasks state-machine profile

The `tasks` command exercises the `io.modelcontextprotocol/tasks` extension
against package-controlled peers. It generates action sequences with Hypothesis,
shrinks a detected defect, and reloads the saved artifact for ten fresh replays.
Both stdio and Streamable HTTP use task handles returned by the server.

```console
$ uv run mcp-statecheck tasks --fixture task-result-shape --transport streamable-http --output artifacts/tasks-failure.json --html artifacts/tasks-failure.html
Tasks fixture reproduced: tasks.invalid_result; 2 actions; replay 10/10; wrote artifacts/tasks-failure.json
```

The command exits with code `1` when it reproduces the selected defect, following
the same failure convention as `check` and `replay`. It accepts no external target.
The version 2 replay recipe selects a known packaged fixture, never an executable
command embedded in an artifact.

| Controlled defect | Minimum requests | Observable failure |
| --- | ---: | --- |
| `task-terminal-regression` | 3 | A completed task returns to working with no expiry |
| `task-input-key-reuse` | 4 | An input key is reused for a different request |
| `task-result-shape` | 2 | A completed task omits its final result |

Acceptance also checks five conforming scenarios on both transports: completion,
input/update, delayed cancellation, protocol failure, and a completed tool error.
Cancellation acknowledgements do not imply an immediate state change; the oracle
allows the eventual-consistency behavior specified by the extension.

```console
uv run python scripts/run_m6_tasks_acceptance.py --check
```

This profile uses wire clients. The pinned TypeScript client rejects parts of the
modern Tasks API, while Python requires a custom client extension; those API
probes are documented in the [Tasks research note](docs/research/2026-09-04-tasks-profile.md).
The Tasks profile does not claim a Tasks SDK matrix, concurrent
poll ordering, or arbitrary-server `deep` testing.

## Subscription delivery profile

The `subscriptions` command checks MCP `2026-07-28` subscription delivery on
controlled stdio or Streamable HTTP peers. It validates the acknowledgement as
the first notification for each subscription ID, permits only notifications
within the acknowledged filter, and checks the graceful close response.

```console
$ uv run mcp-statecheck subscriptions --fixture wrong-subscription-id --transport streamable-http --output artifacts/subscriptions-failure.json
Subscriptions fixture reproduced: subscriptions.unknown_id; 1 action; replay 10/10; wrote artifacts/subscriptions-failure.json
$ uv run python -m mcp_statecheck.subscription_campaign --check
M6.3 subscriptions passed: 6 generated and 8 healthy cells across 2 byte-identical runs
```

The three fixtures deliver before acknowledgement, use an unknown subscription
ID, or send an unrequested notification. Each shrinks to one request and
replays ten times from a saved, allowlisted recipe. Conforming cases cover
tools, resource updates, an empty filter, and two independent subscriptions on
both transports. This wire profile does not claim SDK-native subscriptions,
cancellation, arbitrary servers, or a general `deep` profile. See the
[subscription profile notes](docs/research/2026-09-27-subscriptions-profile.md).

The separate M6.4 lifecycle gate exercises cancellation and recovery on open
subscriptions. It checks that a stdio cancellation targets the original
request, HTTP cancellation closes the SSE connection, and an abrupt stream end
without a completion response is classified separately from a graceful close.
Both transports then re-subscribe with a new request ID. A controlled stdio
fault delivers after cancellation and reproduces ten times.

```console
uv run python -m mcp_statecheck.subscription_lifecycle --check
```

The [M6.4 acceptance report](artifacts/m6-subscription-lifecycle/acceptance.json)
contains five wire cells from two byte-identical runs. This gate uses
package-controlled peers; it does not claim SDK-native or arbitrary-server
subscription lifecycle conformance.

M6.5 calls the native `listen` APIs of the pinned Python `mcp 2.1.1` and
TypeScript `@modelcontextprotocol/client 2.0.0` clients. Each client requests a
tool-list change, receives it, and observes a graceful server completion over
stdio and Streamable HTTP.

```console
uv run python -m mcp_statecheck.sdk_subscription_acceptance --check
```

The [M6.5 acceptance report](artifacts/m6-sdk-subscriptions/acceptance.json)
contains four cells from two byte-identical runs. It validates SDK client
behavior against package-controlled peers; SDK-native cancellation, abrupt
disconnect recovery, and arbitrary servers remain outside this gate.

M6.6 extends those pinned clients with native cancellation and abrupt-drop
recovery. Cancellation opens a replacement subscription on the same client.
After a drop, the adapter creates a new client and explicitly subscribes again;
both paths receive a fresh event and refetch the tool list.

```console
uv run python -m mcp_statecheck.sdk_subscription_acceptance --lifecycle --check
```

The [M6.6 acceptance report](artifacts/m6-sdk-subscription-lifecycle/acceptance.json)
contains eight cells from two byte-identical runs. The controlled stdio peer
requires a cancellation matching the actual subscription ID; the HTTP peer
requires closure of the first SSE stream before accepting its replacement.
Python reports `SubscriptionLost` on a drop, while TypeScript resolves
`closed` to `"remote"`. This gate covers explicit client recovery against
controlled peers, not automatic retry, event replay, or arbitrary servers.

M6.7 opens a tool-list subscription and a resource subscription on the same
client. Both receive an event while open. After either subscription is
cancelled, the other receives another event and completes gracefully.

```console
uv run python -m mcp_statecheck.sdk_subscription_acceptance --concurrent --check
```

The [M6.7 acceptance report](artifacts/m6-sdk-concurrent-subscriptions/acceptance.json)
contains eight cells: two pinned SDKs, two transports, and both cancellation
orders. Two runs must match exactly. Controlled `tools/list` requests trigger
delivery, and the second delivery waits for the peer to observe the specific
cancellation. The gate checks honored filters, resource URIs, distinct IDs,
delivery before and after cancellation, and each subscription's termination.
It covers two subscriptions with different filters; load, overlapping filters,
and arbitrary cancellation races remain separate work.

## Reports and CI integration

Saved traces are the single JSON source of truth. Reports validate schema v1,
redact again at the output boundary, and never contact a network:

```console
$ mcp-statecheck report artifacts/m2/request-before-initialized.json --json report.json --junit report.xml --sarif report.sarif --html report.html
Report wrote 4 files: report.json, report.xml, report.sarif, report.html
```

Because that artifact contains a detected failure, the command writes every
requested report and exits `1`. Malformed input, an I/O/configuration problem,
or a saved infrastructure error exits `2`; a passing artifact exits `0`.

The repository-local composite Action accepts a JSON array rather than a shell
command string:

```yaml
- uses: lxingy3/mcp-statecheck@v0.2.0
  env:
    MCP_TOKEN: ${{ secrets.MCP_TOKEN }}
  with:
    arguments: >-
      ["check", "--url", "https://example.test/mcp",
      "--header-env", "Authorization=MCP_TOKEN",
      "--output", "artifacts/statecheck.json",
      "--junit", "artifacts/statecheck.xml"]
```

The clean-package acceptance command builds both distributions, installs them
outside the source tree, and verifies their import origins. It exercises the
wheel's actual console script against real stdio and localhost Streamable HTTP
peers, replays all five controlled failures ten times from an untrusted working
directory, parses all four outputs for each transport, proves HTTP session
deletion and listener/process cleanup, probes the sdist-installed matrix assets,
runs the wheel-installed 16-cell legacy and four-cell modern SDK matrices from
an empty directory, compares every trace with the checked-in goldens, verifies
both profiles' package resources remain byte-identical, and checks that a
runtime authorization secret does not reach artifacts or process output:

```console
uv run python scripts/run_m4_acceptance.py
```

### Test a packaged server

The [packaging examples](examples/packaged-servers/) run Context7, draw.io,
Exa, MCP Atlassian and n8n-mcp through their distributed entry points. They
cover a Windows command shim, desktop bundle parity, tool selection and
dependencies that disappear outside a development checkout. Each example
runs without service credentials or tool calls.

## External server canary

M5 starts with one deliberately narrow external canary. The repository pins
`@modelcontextprotocol/server-everything` and its full npm dependency graph,
installs it with lifecycle scripts disabled, then runs the existing
`2025-11-25` stdio quick check against ten fresh direct Node processes:

```console
uv run python scripts/run_m5_external_canary.py --check
```

The ten complete artifacts must be byte-identical, each protocol exchange must
pass `initialize`, `ping`, and `tools/list`, and each direct server process must
exit with status `0` and be reaped. The external process receives an isolated
home, temporary directory, npm cache, and a minimal environment that excludes
host credentials. CI repeats the same locked check on Ubuntu and Windows.

The Everything server is an external protocol canary, not a real-world
application server. Passing this slice establishes the external-target
acceptance path.

### Application-state acceptance

The next M5 slice pins two official reference servers and their complete
dependency graphs:

```console
uv run python scripts/run_m5_filesystem_acceptance.py --check
uv run python scripts/run_m5_git_acceptance.py --check
```

[`@modelcontextprotocol/server-filesystem@2026.7.10`](https://www.npmjs.com/package/%40modelcontextprotocol%2Fserver-filesystem/v/2026.7.10)
reports its allowed directory, writes and edits one file, reads and lists the
result, rejects write/edit/list operations against a sibling sentinel, and
then serves the edited file again.
[`mcp-server-git==2026.8.18`](https://pypi.org/project/mcp-server-git/2026.8.18/)
observes an untracked file, stages its exact path, reports the staged diff,
creates a deterministic commit, reads the two-entry history, observes the
clean worktree, creates a branch, and rejects a sibling-repository mutation.
The Git server always starts with an explicit `--repository` boundary.
Host-side checks verify exact file bytes, directory contents, commit metadata,
tree contents, history length, worktree state, and Git refs instead of trusting
tool response text alone.

Each benchmark includes a strict three-field recipe manifest. Version `2` uses
the `application-state` kind and an immutable recipe ID that binds the target
name, release, transport, and fixed scenario. Extra fields, duplicate keys,
non-finite numbers, unknown IDs, and target-version mismatches are rejected
before external tool discovery. A recipe cannot supply executable commands,
argument arrays, URLs, environments, paths, selectable package coordinates, or
tool calls; the runner maps the allowlisted ID to package-owned actions and
fresh temporary paths. Recipe metadata is recorded in the trace; the acceptance
report also records the manifest SHA-256.

Each target runs in ten fresh direct processes with an isolated home, cache,
temporary directory, and credential-free environment. All ten normalized
traces must be byte-identical; every process must exit with status `0` and be
reaped. Pull-request CI repeats both locked checks on Ubuntu and Windows, and
the [scheduled workflow](.github/workflows/nightly.yml) runs the full suite on
Ubuntu every night and on macOS every Sunday. Choose either platform under
**Run workflow** to repeat the suite before a release.

These checks validate the configured server allowlist and repository boundary
for the tested sibling mutations. They do not provide an operating-system
sandbox: the pinned reference-server code still runs with the current user's
host permissions. Arbitrary targets, HTTP transports, symlink/ACL attacks, and
destructive Git history operations remain outside this slice.

The Git executable is supplied by the host rather than the Python lock. Its
version is recorded in the acceptance report. The runner validates dirty and
clean state semantically, stores stable markers instead of Git's changeable
long-status prose, and retains the staged diff and log as upgrade-review
evidence.

Application recipes belong to these checkout-only acceptance runners. They are
not accepted by the installed `mcp-statecheck replay` command and are not a
general external-target replay interface. The installed command remains limited
to version `1` `controlled-fixture` recipes and package-owned peers.

## Project boundaries

The official
[MCP conformance framework](https://github.com/modelcontextprotocol/conformance)
remains the source for fixed specification scenarios. `mcp-statecheck` is
being built for generated stateful sequences, normalized cross-implementation
comparison, shrinking, and deterministic replay. It complements conformance
rather than replacing it.

Schema lockfiles, API compatibility checks, and protocols other than MCP are
outside the v0.1 scope.

The v0.1 model and legacy matrix target MCP `2025-06-18` and `2025-11-25`.
M6.1 adds `2026-07-28` through a separate stateless action profile because that
revision removes protocol-level sessions, the initialize handshake, and SSE
resumption. It is not treated as a version-string-only legacy matrix cell.

The installed CLI exposes the bounded `check`, `replay`, `report`, and `matrix`
commands.
The matrix copies only its allowlisted adapter and runner inputs into a
temporary workspace before preparing isolated SDK environments; it never
installs into package resources. Replay accepts only the five package-controlled
fixture recipes and starts only the package-owned peer; artifacts cannot select
an arbitrary executable or network target. The `deep` profile is deferred until
generated sequences can target user-selected servers without weakening these
execution boundaries.

## Roadmap

| Milestone | Status | Scope |
| --- | --- | --- |
| M0 | Complete | Reproducible Python 3.12 environment, lockfile, design baseline, and cross-platform CI |
| M1 | Complete | Canonical model, wire transports, trace recorder, and controlled peers |
| M2 | Complete (5/5 fixtures) | Hypothesis state machine, invariants, differential oracle, signatures, shrinking, and replay |
| M3 | Complete | 16/16 real SDK client cells across stdio and Streamable HTTP, with exact differential traces and cleanup probes |
| M4 | Complete | Quick-check CLI, controlled replay, reports, Action, clean-package acceptance, documentation, and the v0.1 gate |
| M5 | In progress (M5.3 complete) | Pinned external canary plus versioned Filesystem/Git application-state recipes; upstream feedback requires a reproducible finding |
| M6 | In progress (M6.7 complete) | Modern SDK baseline, generated Tasks, controlled subscription delivery/lifecycle, and native SDK delivery/cancellation/recovery/concurrency; SDK-native Tasks and arbitrary-server deep coverage remain planned |
| 0.2.0 | Complete | Modern quick checks, catalog pagination and comparison, and package validation before publishing |

The exact v0.1 benchmark, limitations, and acceptance evidence are recorded in
the [v0.1.0 release notes](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/docs/releases/v0.1.0.md).

## Documentation

- [Design baseline](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/docs/design.md)
- [MCP landscape snapshot](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/docs/research/2026-07-15-landscape.md)
- [M1 acceptance report](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m1/acceptance.json)
- [M2 HTTP classification failure](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m2/http-error-as-timeout.json)
- [M2 lifecycle failure](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m2/request-before-initialized.json)
- [M2 duplicate request ID failure](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m2/duplicate-concurrent-request-id.json)
- [M2 cancellation correlation failure](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m2/late-response-after-cancellation.json)
- [M2 SSE resume failure](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m2/second-sse-resume-token-loss.json)
- [M3 real SDK client traces](https://github.com/lxingy3/mcp-statecheck/tree/v0.1.0/artifacts/m3)
- [M3 benchmark pins](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/benchmarks/mcp-v2.toml)
- [M4 v0.1 clean-package acceptance](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/artifacts/m4/acceptance.json)
- [M5 external canary trace](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m5/server-everything-2026.7.4-stdio.json)
- [M5 external canary acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m5/acceptance.json)
- [M5 Filesystem acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m5/filesystem/acceptance.json)
- [M5 Filesystem trace](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m5/filesystem/filesystem-2026.7.10-stdio.json)
- [M5 Filesystem recipe](https://github.com/lxingy3/mcp-statecheck/blob/main/benchmarks/external/server-filesystem/recipe.json)
- [M5 Git acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m5/git/acceptance.json)
- [M5 Git trace](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m5/git/git-2026.8.18-stdio.json)
- [M5 Git recipe](https://github.com/lxingy3/mcp-statecheck/blob/main/benchmarks/external/server-git/recipe.json)
- [M6.1 modern profile notes](https://github.com/lxingy3/mcp-statecheck/blob/main/docs/research/2026-08-27-modern-profile.md)
- [M6.1 clean-package acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m4/acceptance.json)
- [M6.1 acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6/acceptance.json)
- [M6.1 real SDK client traces](https://github.com/lxingy3/mcp-statecheck/tree/main/artifacts/m6/matrix)
- [M6.1 benchmark pins](https://github.com/lxingy3/mcp-statecheck/blob/main/benchmarks/mcp-modern.toml)
- [M6.2 Tasks acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6-tasks/acceptance.json)
- [Tasks extension and SDK compatibility notes](https://github.com/lxingy3/mcp-statecheck/blob/main/docs/research/2026-09-04-tasks-profile.md)
- [M6.3 subscription acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6-subscriptions/acceptance.json)
- [Subscription profile notes](https://github.com/lxingy3/mcp-statecheck/blob/main/docs/research/2026-09-27-subscriptions-profile.md)
- [M6.4 subscription lifecycle acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6-subscription-lifecycle/acceptance.json)
- [M6.5 SDK subscription acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6-sdk-subscriptions/acceptance.json)
- [M6.6 SDK subscription lifecycle acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6-sdk-subscription-lifecycle/acceptance.json)
- [M6.7 concurrent SDK subscription acceptance](https://github.com/lxingy3/mcp-statecheck/blob/main/artifacts/m6-sdk-concurrent-subscriptions/acceptance.json)
- [v0.1.0 release notes](https://github.com/lxingy3/mcp-statecheck/blob/v0.1.0/docs/releases/v0.1.0.md)

## License

Apache-2.0.

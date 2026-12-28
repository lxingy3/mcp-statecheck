# Design baseline

## Scope

`mcp-statecheck` generates protocol interaction sequences, executes them
against isolated MCP implementations, normalizes observations, compares
behavior, and reduces failures to deterministic traces.

Version 0.1 supports MCP `2025-06-18` and `2025-11-25`. It covers stdio and
Streamable HTTP, including initialization, capability negotiation, concurrent
requests, cancellation, sessions, SSE resumption, and transport errors. M6.1
adds the stateless `2026-07-28` revision through a separate action profile.
M6.2 adds a separate Tasks extension wire profile against controlled peers;
M6.3 adds controlled subscription delivery checks. M6.4 adds a controlled
cancellation and reconnect lifecycle gate. M6.5 checks native subscription
delivery and graceful completion in pinned Python and TypeScript SDK clients.
M6.6 adds native cancellation and explicit recovery after abrupt drops.
M6.7 checks cancellation isolation between two concurrent native subscriptions.
SDK-native Tasks and other agent protocols remain outside scope.

The official MCP conformance framework remains the source for fixed
specification scenarios. This project focuses on stateful generation,
cross-implementation comparison, and reduction. Schema lockfiles and API
compatibility checks are also outside scope.

## Architecture

The core uses five boundaries:

1. A canonical model represents actions, lifecycle state, logical sessions,
   streams, and pending requests. Its internal action IDs never reuse an MCP
   request ID as an identity key.
2. Wire and SDK adapters run in isolated subprocesses. The core and adapters
   exchange versioned JSON Lines envelopes. IPC command IDs are independent
   of MCP request IDs.
3. Transports own wire mechanics only. Stdio owns subprocess pipes and cleanup.
   Streamable HTTP owns HTTP status, session headers, SSE parsing, and cursors.
4. The recorder redacts data before persistence and writes versioned traces.
5. Invariants, differential comparison, shrinking, and replay consume the
   canonical trace without depending on an SDK's public object model.

Lifecycle and transport behavior are keyed by protocol revision. Session state
is not a universal property of the model because future protocol revisions may
change or remove it.

## Error and cleanup rules

HTTP status and timeout are separate observations. A response with status 401,
403, 404, or 5xx is never normalized as a timeout. A session-bound 404 clears
the wire session and emits a session-expired observation; a later initialize is
an explicit canonical action, not a hidden retry.

SSE cursors are tracked per logical stream. Resumption uses GET and
`Last-Event-ID`, including every subsequent disconnect.

Every asynchronous operation has a deadline. Cleanup closes response streams
and clients, closes subprocess input, waits for clean exit, then terminates and
kills only the direct child if needed. Test servers bind to dynamic localhost
ports and prove that their listener closed.

Recorder redaction covers authorization and cookie headers, common secret
field names, explicitly referenced environment values, and values from
secret-like environment keys. It does not blanket-redact every environment
value.

## Milestone boundaries

- M0: repository, Python 3.12 lockfile, design baseline, and Linux/Windows test
  workflow.
- M1: canonical reducer, JSONL envelope, stdio and Streamable HTTP wire
  transports, trace recorder, and five controlled fixtures.
- M2: Hypothesis state machine, normative invariants, differential oracle,
  failure signatures, shrinking, and ten-run deterministic replay.
- M3: isolated Python and TypeScript v1/v2 runners and the real matrix.
- M4: CLI, JUnit/SARIF/HTML output, GitHub Action, user documentation, and the
  v0.1 release gate.
- M5: pinned external-server canaries and release-bound application recipes.
- M6.1: a separate modern stateless SDK matrix for MCP `2026-07-28`.
- M6.2: generated Tasks wire sequences, an independent oracle, and minimized
  controlled failures over stdio and Streamable HTTP.

M1 fixtures preserve the observations needed for later detection. They do not
claim the final fixture gate, which requires M2 shrinking and replay.

The local M1 check is:

```console
uv run python scripts/run_m1_acceptance.py
```

It runs the full M1 suite, including all five peers, under an outer hard
deadline. It writes deterministic traces plus `artifacts/m1/acceptance.json`.
A passing M1 report confirms wire behavior, recording, redaction, and cleanup
only.

## M2 implementation status

M2 is complete across all five controlled fixtures. Each slice:

- a seeded Hypothesis `RuleBasedStateMachine` generates canonical actions and
  executes each failing candidate against a real stdio or localhost HTTP peer;
- the failure signature excludes internal action IDs and wire request IDs;
- the minimized trace is saved, loaded back from disk, and replayed against ten
  fresh peers with one signature and verified cleanup.

`request-before-initialized` shrinks to `initialize` followed by `tools/list`.
`duplicate-concurrent-request-id` shrinks to the four outbound actions defined
by the fixture plus one explicit initialize-response barrier used to preserve
wire order. Its invariant classifies the requestor's ID reuse; reversed,
ambiguous responses remain observations and are not attributed to the server.

`late-response-after-cancellation` shrinks to five outbound actions plus three
explicit response barriers. The [MCP cancellation specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)
allows cancellation and response delivery to race, so a late response alone is
not a failure. Instead, the controlled peer waits until a later call is pending
and cross-swaps per-request fixture canaries. The differential oracle requires
an explicit fixture scope, a cancellation ID matching the source request, and
the full reciprocal swap before classifying the result as a response-correlation
failure. It does not assume an order for the two concurrent responses. The
canaries are controlled-fixture evidence, not a general semantic invariant for
arbitrary MCP servers; the corresponding normative rule is that each
[response carries the ID of its request](https://modelcontextprotocol.io/specification/2025-11-25/basic/index#responses).

`http-error-as-timeout` first observes a real HTTP 503 through the correct
transport path, then applies a controlled client-adapter fault that reports the
same observation as a timeout. The differential oracle requires both the
source status and the faulty classification, so a normal 503 or a real timeout
does not fail.

`second-sse-resume-token-loss` preserves the latest cursor in the canonical
action while the controlled client adapter drops it only on the second
reconnect. A successful initialize and the required initialized notification
precede the stream actions. The peer records the actual `Last-Event-ID` headers
as `[null, "cursor-1", null]`, plus the session and protocol headers. The
[resumability guidance](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports#resumability-and-redelivery)
uses a SHOULD requirement, so this remains a fixture-scoped differential
compatibility failure rather than a universal conformance claim.

The five versioned failures are checked in under `artifacts/m2/`. This closes
the controlled-fixture M2 gate.

## M3 implementation status

M3 covers the full client transport matrix. It runs four pinned SDK clients
against controlled stdio and localhost Streamable HTTP peers:

- Python `mcp` 1.28.1 and 2.0.0 under Python 3.12.13;
- TypeScript `@modelcontextprotocol/sdk` 1.30.0 and
  `@modelcontextprotocol/client` 2.0.0 under Node.js 24.14.1.

Each runner executes the same valid client sequence against MCP 2025-06-18 and
2025-11-25: initialize, send the initialized notification, ping, list tools,
call the `echo` tool, and close. The controlled peer records the method order,
requested version, negotiated version, and clean exit. The HTTP peer also
checks media negotiation, session and protocol headers after initialization,
the closing DELETE, and listener shutdown. All four runners produce the same
normalized events for each protocol revision and transport.

The Python and TypeScript versions each have separate committed dependency
lockfiles and environments. The adapter boundary remains the schema v1 JSON
Lines envelope used elsewhere in the project. Every saved cell records SDK
client shutdown plus adapter and peer or listener cleanup. The matrix also
forces one runner from each language and transport to hang inside a real SDK
call, applies the outer hard timeout, and verifies cleanup.

The checked-in traces are under `artifacts/m3/{stdio,streamable-http}/`. This
command recreates all 16 cells in a temporary directory and compares them byte
for byte with the saved artifacts:

```console
uv run python scripts/run_m3_client_matrix.py --check --output artifacts/m3
```

The result is 16/16 client transport cells. This closes M3.

## M4 implementation status

Version 0.1 exposes four installed commands:

- `check` runs one bounded session smoke profile over an explicitly
  named stdio command or Streamable HTTP URL. It initializes, sends the
  initialized notification, pings, probes tool discovery, validates normalized
  response shapes, writes schema v1 evidence, and confirms cleanup.
- `report` validates and redacts an existing schema v1 artifact before
  projecting it to canonical JSON, JUnit XML, SARIF 2.1.0, or a script-free
  single-file HTML trace explorer.
- `matrix` runs either the locked 16-cell legacy benchmark or the separate
  four-cell modern stateless benchmark. An explicit config selects its own
  declared action profile; bundled profiles and config paths are mutually
  exclusive.
- `replay` loads a schema v1 failure artifact and repeats its minimized
  reproducer ten times against a package-owned controlled peer.

The commands use the same `0`/`1`/`2` contract: no detected issue, protocol or
differential failure, and configuration or infrastructure error. A successful
failure replay therefore exits `1`. Report outputs are written before a saved
failure returns `1`. Source and output path collisions are rejected so report
generation cannot overwrite the only JSON evidence. A saved infrastructure
error becomes a JUnit error, a failed SARIF invocation, an explicit HTML
status, and report exit `2`.

The wire executor records valid server notifications while awaiting a client
response. It answers server-initiated `ping` requests and returns JSON-RPC
method-not-found for other unadvertised server requests instead of deadlocking
the target session.

HTTP secrets are referenced as `HEADER=ENVIRONMENT_VARIABLE`. Only the
environment variable name appears in arguments; the resolved value goes
directly to the HTTP transport and both recorder/report redaction boundaries.
The target URL and stdio argv are not persisted.

The replay recipe is a strict object containing only `version`, `kind`, and
`fixture_id`. Version 1 accepts the `controlled-fixture` kind and the five
package-defined fixture IDs. It cross-checks the artifact protocol, transport,
adapter, and fixture metadata before starting anything. Stdio replay always
uses the installed package under Python isolated mode; HTTP replay always uses
the package-owned peer on a dynamic localhost port. Commands, URLs,
environments, and working directories cannot be encoded in a recipe.

M5 application acceptance uses a separate recipe contract in checkout-only
runners. Version 2 accepts the `application-state` kind and a strict
`recipe_id`; the two IDs bind the pinned target release, stdio transport, and
fixed Filesystem or Git scenario. The manifest contains exactly `version`,
`kind`, and `recipe_id`. It cannot supply executable commands, argument arrays,
URLs, environments, paths, selectable package coordinates, or tool calls.
Duplicate JSON keys, non-finite values, unknown IDs, and target-release
mismatches are rejected before runtime discovery or process creation. Runner
code maps each ID to a fixed action plan and derives every writable path from a
fresh temporary root.
The recipe and its SHA-256 are recorded as acceptance provenance.

These passing application traces are not failure reproducers. The installed
`replay` command therefore continues to accept only version 1
`controlled-fixture` recipes and does not dispatch M5 application recipes. The
M5 checks validate the configured server boundary for specific sibling
operations; process isolation and temporary directories do not constitute an
operating-system sandbox.

The Git package and Python dependency graph are locked, but the Git executable
is host-provided and its version is recorded. The runner checks worktree state
with porcelain v1 and normalizes the server's changeable long-status prose to
semantic dirty/clean markers before trace comparison. Staged diffs, commit
objects, and log output remain visible evidence that must be reviewed when the
host Git version changes.

SARIF results carry the stable failure signature but do not invent source
locations for protocol traces. They are suitable as deterministic artifacts;
repository annotations remain out of scope until the CLI has an explicit,
validated source mapping.

The root composite Action accepts a JSON string array, validates `list[str]`,
and calls the same CLI without shell interpolation. Pull request CI covers
Ubuntu and Windows, including isolated wheel/sdist imports, installed-console
stdio and localhost Streamable HTTP checks, four report formats per transport,
independent HTTP session/listener/process cleanup evidence, and the local
Action. The same clean-package gate runs nightly on Ubuntu and weekly on
macOS. Its installed matrix execution replaces a duplicate source-tree
matrix run.

The controlled peer, matrix orchestrator, adapters, manifests, lockfiles, and
canonical benchmark are package-owned. Matrix preparation copies only the
allowlisted adapter and runner inputs into a temporary workspace before
`uv sync` or `npm ci`; clean-package acceptance probes the sdist assets and
hashes package resources before and after execution to prove they remain
unchanged.

## M6.1 implementation status

MCP `2026-07-28` removes the initialize handshake, protocol-level sessions,
and standalone Streamable HTTP GET streams. Extending the M3 version dimension
would therefore run the wrong canonical sequence. M6.1 defines an independent
`modern-stateless` profile with five actions: connect, discover, list tools,
call the controlled `echo` tool, and close.

The profile pins Python `mcp 2.1.1` under Python 3.12.13 and TypeScript
`@modelcontextprotocol/client 2.0.0` under Node.js 24.14.1. Both runners execute
over stdio and Streamable HTTP. The peer verifies one `server/discover`,
`tools/list`, and `tools/call` sequence; complete namespaced request metadata;
and, on HTTP, protocol, method, and tool-name routing headers. It rejects any
session creation, closing DELETE, or standalone GET stream.

Each SDK and transport also runs a hanging tool call under the outer deadline.
Acceptance requires the adapter and stdio peer to be reaped or the HTTP
listener to close. The four saved traces must be byte-identical across three
fresh matrix runs, and clean-package acceptance reruns them from the built
wheel while probing the sdist-owned inputs. Tasks, subscriptions, modern
cancellation, arbitrary targets, and generated `deep` sequences are not part of
M6.1.

The `deep` profile is deliberately absent from v0.1. Package-controlled replay
closes the deterministic fixture gate without treating the M2 fault-injection
state machines as a safe substitute for generated testing of an arbitrary
server.

## M6.2 Tasks profile

The Tasks extension is versioned independently from the core protocol. M6.2
uses its `2026-07-28` specification and keeps the M6.1 valid-SDK matrix separate.
`tasks.py` evaluates observed task states without importing the controlled peer
or reading its fault mode. It tracks task identity, state transitions, input-key
meaning, result shapes, capabilities, and acknowledgement semantics.

Task management requests reuse canonical `REQUEST` actions. Their
`target_action_id` identifies an earlier `tools/call`; `task_execution.py` binds
`params.taskId` from that call's actual successful task result immediately before
sending. Plans are validated before transport startup. Execution is sequential,
with separately bounded startup, a plan deadline, and transport cleanup after
the plan's cancellation scope has unwound. The profile does not dispatch inputs
to real users or models: all elicitation responses belong to a controlled fixture.

The Hypothesis state machine generates polling, input responses, and unrelated
tool-list requests. Each candidate runs on a fresh peer. Three mutations cover
terminal regression, changed input-key meaning, and missing completion results.
Shrunk traces are reloaded through the public replay entry point and must retain
one signature across ten executions. Recipe version 2 binds the fixture, modern
protocol, wire adapter, supported transports, capabilities, and controlled tool
parameters; version 1 retains its existing 2025 fixture contract.

`artifacts/m6-tasks` contains six failure traces and one acceptance summary. Two
fresh campaigns must produce byte-identical artifacts. Normalized observations
must agree across transports. Ten conforming scenario/transport runs check for
false positives, including cooperative cancellation and eventually consistent
updates. Wheel and sdist installations replay all six artifacts from an unrelated
working directory containing a deliberately untrusted package name.

The oracle validates task-specific state and envelope fields, not every nested
tool-content or elicitation schema. It does not claim coverage of subscriptions,
concurrent observations, arbitrary targets, or every Tasks implementation. The
research note records the currently pinned SDK API limits.

## M6.3 subscription delivery profile

Modern `subscriptions/listen` requests use canonical `REQUEST` actions and the
existing stdio and Streamable HTTP executors. The controlled peer sends a
finite sequence of acknowledgements, filtered notifications, and a graceful
completion. The independent oracle checks each subscription ID separately:
acknowledgement precedes its deliveries, delivered methods and resource URIs
fit the acknowledged filter, and the closing response matches the request ID.

Three fault modes alter delivery order, subscription ID, or filter compliance.
Hypothesis shrinks each to one request. The version 2 allowlisted recipe and
public replay path repeat every failure ten times against fresh peers.
`artifacts/m6-subscriptions` contains six traces and one acceptance report from
two byte-identical campaigns, plus eight conforming baseline checks. The wire
profile does not cover SDK-native subscription APIs, cancellation, unbounded
streams, or arbitrary servers.

## M6.4 subscription lifecycle gate

The M6.3 oracle can validate an acknowledged, still-open prefix without
requiring a graceful completion. The lifecycle gate then sends
`notifications/cancelled` for the original stdio request or closes an open HTTP
SSE response. Both paths re-subscribe using a new ID. An independent check
detects a controlled stdio peer that delivers under the cancelled ID. Separate
stdio and HTTP peers end their first stream without a completion response;
the gate records that as an abrupt disconnect and verifies a fresh
subscription. The saved acceptance report contains five cells, two identical
runs, and ten identical replays of the late-delivery fault. It does not cover
real SDK subscription APIs or arbitrary servers.

## M6.5 SDK subscription gate

The pinned Python `mcp 2.1.1` and TypeScript `@modelcontextprotocol/client 2.0.0`
clients each call their public `listen` API over stdio and Streamable HTTP.
Package-controlled peers acknowledge a tool-list-change filter, send one
matching notification, and complete the request. The SDK adapters verify the
honored filter, delivered event, modern protocol version, graceful termination,
and client cleanup. The acceptance report contains four cells from two
byte-identical runs. This is client interoperability evidence for delivery and
graceful close, not SDK-native cancellation, reconnect, or arbitrary-server
conformance.

## M6.6 SDK subscription lifecycle gate

The existing SDK adapters also exercise two lifecycle scenarios per transport.
For cancellation, Python exits its `listen` context and TypeScript calls
`McpSubscription.close()`. Each opens a replacement subscription on the same
client and refetches `tools/list`. The stdio peer requires cancellation of the
actual first listen ID, preserving its JSON type. The HTTP peer waits for the
first SSE socket to close before acknowledging a replacement.

For an abrupt drop, the peer sends an acknowledgment and one event without a
completion response. Python must raise `SubscriptionLost`; TypeScript must
resolve `closed` to `"remote"`. The adapter closes that client, opens a new
one, explicitly re-subscribes, receives an event, observes graceful completion,
and refetches the tool list. The stdio replacement starts a fresh conforming
peer; HTTP reconnects to the same listener. SDK-generated IDs are opaque to
the peer, and a new HTTP client may reuse an earlier ID.

Eight cells produce identical reports across two runs and from clean wheel
and sdist installations. The original M6.5 report remains unchanged. These
checks do not cover automatic retry, replay of missed events, concurrent
subscriptions, SDK servers, or arbitrary-target conformance.

## M6.7 concurrent SDK subscription gate

One pinned client opens two subscriptions: tool-list changes and updates to a
controlled resource URI. Both stay open after acknowledgment. The first
`tools/list` request triggers one event per stream; stdio deliberately emits
them in reverse subscription order, while HTTP uses independent SSE responses.
After the adapter cancels either subscription through the native API, another
`tools/list` request triggers a second event and graceful completion only for
the survivor. The peer waits until both that request and the cancellation have
arrived, so the test does not depend on cancellation callback scheduling.

Python consumes the two native subscription iterators separately and checks
that the cancelled iterator ends. TypeScript exposes change notifications
through shared handlers: its adapter records IDs at the public transport send
boundary, checks notification metadata against those IDs, and observes each
native handle's `closed` outcome. SDK request generation, delivery, and
cancellation remain intact. Both adapters check the honored filters, resource
URI, events on each side of cancellation, and an ordinary tool-list response.

A small stateful peer drives both transports. Negative tests reject malformed
filters, duplicate IDs, excess subscriptions, and cancellation of both streams;
integer and string IDs remain distinct. The eight-cell report must repeat
identically and is regenerated from clean wheel and sdist installations. This
profile is bounded to two subscriptions with different filters. It does not
cover overlapping filters, load, all cancellation races, or arbitrary servers.

## v0.1 release gate

The source repository may be public during development. No v0.1 GitHub Release
or PyPI publication happens until all of these are true:

- stdio and Streamable HTTP work against real servers;
- generation, shrinking, and replay work;
- all five seeded defects shrink to their expected actions and replay ten times
  with one signature;
- the pinned Python and TypeScript v1/v2 client matrix has real results over
  stdio and Streamable HTTP;
- the quickstart works in a clean environment;
- wheel and sdist builds pass;
- the installed CLI and composite Action pass on Linux and Windows;
- the scheduled macOS full matrix passes;
- secret scanning passes;
- JSON, JUnit, SARIF, and offline HTML reports pass tests;
- no known P0 or P1 defect remains.

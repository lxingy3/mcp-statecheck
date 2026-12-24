# Changelog

## Unreleased

- `compare --tool NAME` limits catalog review to the selected tools. Repeat
  the flag for multiple names. Add `--details` to report JSON Pointer paths
  for changes inside input and output schemas.
- Added `check --expect-tools FILE` to verify an exact list of tool names
  over stdio or Streamable HTTP. Mismatches appear in the CLI, JSON, JUnit,
  SARIF, and HTML reports.
- Added a [Playwright MCP upgrade check](benchmarks/external/playwright-mcp/)
  that verifies the same 29 names across two releases, repeats the baseline
  and reports schema changes for each client.

## 0.2.0 - 2026-11-27

- Added `check --protocol-version 2026-07-28` over stdio and Streamable HTTP.
  Modern checks discover the server and list tools only when advertised.
- Follow `tools/list` cursors in legacy and modern checks. Store page boundaries
  with local cursor aliases so offline comparisons can verify completeness.
- Added offline `compare` for successful checks. It reports tools added or
  removed, input and output schema changes, and changes to tool availability.
- Added clean wheel and sdist coverage for modern checks and catalog
  comparison. The release workflow can build and validate packages without
  publishing them.
- Added eight concurrent native SDK subscription cells covering two distinct
  filters, both cancellation orders, and continued delivery to the surviving
  subscription, including CI and clean wheel/sdist acceptance.
- Added eight pinned SDK subscription lifecycle cells for native cancellation,
  abrupt-drop detection, explicit re-subscription, and tool-list refetch, with
  clean wheel/sdist acceptance and CI coverage.
- Added a four-cell, pinned Python and TypeScript SDK subscription acceptance
  gate across stdio and Streamable HTTP, with real `listen` APIs and graceful
  completion checks.
- Added controlled subscription cancellation and abrupt-disconnect recovery
  checks over stdio and Streamable HTTP, including a repeatable late-delivery
  fault and clean wheel/sdist acceptance.
- Added a controlled MCP `2026-07-28` subscription delivery profile with
  per-request acknowledgement, filter, and close checks over stdio and HTTP.
- Added three generated subscription defects, deterministic ten-run replay,
  eight conforming baselines, and cross-platform checked acceptance evidence.
- Added a generated Tasks extension profile with dynamic server-handle binding,
  independent state and result checks, and controlled stdio/HTTP peers.
- Added three Tasks defects with Hypothesis shrinking, version 2 controlled
  replay recipes, ten-run replay evidence, and JSON/JUnit/SARIF/HTML output.
- Added conforming Tasks cases for input updates, delayed cancellation,
  completion, JSON-RPC errors, and tool errors; modern HTTP task routing uses
  the task ID in `Mcp-Name`.
- Added cross-platform Tasks acceptance and clean-wheel/sdist replay coverage.
- Fixed transient Windows report-replacement failures during controlled stdio
  cleanup probes with bounded retries that preserve atomic snapshots.
- Added a separate MCP `2026-07-28` stateless matrix with pinned Python
  `mcp 2.1.1` and TypeScript `@modelcontextprotocol/client 2.0.0` clients over
  stdio and Streamable HTTP.
- Added discovery, namespaced per-request metadata, HTTP routing-header and
  session-free transport checks, four parent-owned hard-timeout cleanup probes
  with adapter diagnostics, and three-run deterministic acceptance for the
  modern profile.
- Added a locked external MCP server canary with ten byte-identical stdio runs,
  direct process cleanup evidence, isolated runtime state, and Ubuntu/Windows
  CI coverage.
- Added pinned Filesystem and Git application-server acceptance with real
  state mutations, tested sibling-mutation rejection, ten-run deterministic
  evidence, isolated credentials, and Linux/Windows/macOS automation.
- Added strict, release-bound application recipe manifests that cannot encode
  executable inputs and are validated before external tool discovery.
- Extended Filesystem acceptance through write, edit, read, list, and three
  sibling-boundary checks, with exact host-side byte and directory oracles.
- Extended Git acceptance through status, add, staged diff, deterministic
  commit, log, clean-state, branch, and sibling-repository checks.

## 0.1.0 - 2026-07-30

First public release.

- Added stateful MCP modeling for lifecycle, requests, cancellation, sessions,
  streams, and transport failures.
- Added real stdio and Streamable HTTP execution with hard timeouts and cleanup.
- Added five seeded Hypothesis state machines with shrinking, stable failure
  signatures, and ten-run deterministic replay.
- Added a 16-cell Python/TypeScript SDK, protocol, and transport matrix.
- Added the `check`, `replay`, `matrix`, and `report` commands.
- Added deterministic JSON, JUnit XML, SARIF 2.1.0, and offline HTML reports.
- Added clean wheel/sdist acceptance, a composite GitHub Action, cross-platform
  CI, and secret scanning.

See the [v0.1.0 release notes](docs/releases/v0.1.0.md) for the benchmark
snapshot and limitations.

# Ten Playwright MCP releases

Can an upgrade change the inputs a client sees while keeping every tool
name? Four of the nine upgrades in this sample did. Three added parameters.
The fourth changed only the description of an existing parameter.

## Reproduce the sample

From the repository root, run the following command with uv, Node.js
24.14.1 and npm. The script installs the [ten pinned packages](package.json)
with `npm ci` in a temporary directory. It does not install browsers or
invoke tools.

```sh
uv run --locked python scripts/run_playwright_upgrade.py --history --output artifacts/tmp/playwright-history
```

These are consecutive published versions from 0.0.79 through 0.0.88.
Each starts twice in a fresh stdio process with `--isolated --caps=network`
and protocol revision 2025-11-25. The two captures of each version matched
in all ten comparisons. Each upgrade below compares the first capture
on each side.

## What changed

| Upgrade | Tools before → after | Name changes | Changes to inputs of shared tools |
| --- | --- | --- | --- |
| 0.0.79 → 0.0.80 | 28 → 28 | None | None |
| 0.0.80 → 0.0.81 | 28 → 30 | Added two WebMCP tools | Seven `filename` descriptions |
| 0.0.81 → 0.0.82 | 30 → 29 | Removed both WebMCP tools and added `browser_emulate_media` | None |
| 0.0.82 → 0.0.83 | 29 → 29 | None | Added `browser_find.filename` and revised the description of `browser_wait_for.time` |
| 0.0.83 → 0.0.84 | 29 → 29 | None | Added `browser_find.maxResults`, `browser_network_requests.all` and `browser_tabs.isolatedContext`. Revised the description of `browser_wait_for.time` |
| 0.0.84 → 0.0.85 | 29 → 29 | None | None |
| 0.0.85 → 0.0.86 | 29 → 29 | None | None |
| [0.0.86 → 0.0.87](../) | 29 → 29 | None | Seven new properties across three tools and a revised description of `browser_route.headers` |
| 0.0.87 → 0.0.88 | 29 → 29 | None | Only the description of `browser_network_requests.all` |

A check of the exact names would flag two upgrades. Comparing names and
schemas flags six. These results describe one capability profile on one
server. They measure changes to advertised definitions. They say nothing
about whether a particular request would fail.

## Inspect the evidence

The run writes 20 captures, 10 restart comparisons and 9 upgrade comparisons.
For example, compare `87-first.json` with `88-first.json` or read
`87-to-88.json`. Its only changed path is
`/inputSchema/properties/all/description`.

The [expected changes](changes.json) list additions, removals and JSON
Pointers for every pair. The script checks the complete JSON result and
the exit code for every comparison. A restart mismatch, incomplete
capture or unexpected diff fails the run. The Linux job in
[CI](../../../../.github/workflows/ci.yml) saves the reports in the
`playwright-history` artifact.

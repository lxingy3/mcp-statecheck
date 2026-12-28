# Test an installed TealTiger server

[TealTiger #618](https://github.com/agentguard-ai/tealtiger/pull/618) added
a check of the installed `tealtiger-mcp` command. Its
[workflow](https://github.com/agentguard-ai/tealtiger/blob/80d4ae8ebdb3da3634a55b19080bdef220ffcc2b/.github/workflows/test.yml#L223-L234)
uses mcp-statecheck v0.2.0 to capture the stdio exchange and a
[Python helper](https://github.com/agentguard-ai/tealtiger/blob/80d4ae8ebdb3da3634a55b19080bdef220ffcc2b/packages/tealtiger-mcp/tests/tool_contract.py)
to check the names. The [merge run](https://github.com/agentguard-ai/tealtiger/actions/runs/49072806264/job/150950056740)
verified all 14 tools.

This example checks the same [14 names](tools.json) directly with
`check --expect-tools`. Use this source branch for the example. The new
option is not in v0.2.0.

## Reproduce the CI check

From the repository root, with Git, uv, and network access, run

```sh
uv run --locked --no-dev python scripts/run_tealtiger_contract.py
```

The script installs two server builds in separate temporary Python 3.11
environments with [shared dependency constraints](constraints.txt). It
starts each server over stdio with no policy file and only lists tools.
The client uses the repository's Python 3.12 environment.

| Server | Expected result | Saved trace |
| --- | --- | --- |
| [Merge commit 80d4ae8](https://github.com/agentguard-ai/tealtiger/tree/80d4ae8ebdb3da3634a55b19080bdef220ffcc2b/packages/tealtiger-mcp) | All 14 names match | `merge.json` |
| Same commit, new process | All 14 match again and offline schema comparison exits 0 | `repeat.json` |
| [PyPI 1.1.0](https://pypi.org/project/tealtiger-mcp/1.1.0/) | Only `evaluate_action` and `policy_status` are missing | `pypi-1.1.0.json` |

The older wheel predates those two tools. Its expected failure checks that
the gate catches an incomplete installation. The script requires exit 1,
failure kind `contract.tool_names`, and the exact difference. A timeout,
protocol error, or any other mismatch fails the job.

Traces go to `artifacts/tmp/tealtiger/` by default. Pass `--output DIR` to
choose another directory. To inspect the older wheel's result offline, run

```sh
uv run --locked mcp-statecheck report artifacts/tmp/tealtiger/pypi-1.1.0.json --html artifacts/tmp/tealtiger/older.html
```

The report command writes the file and preserves the trace's exit code of 1.

## Use the check in your own repository

Commit a reviewed JSON array of tool names. Install your server in CI so
its entry point is on `PATH`, then run the check against that command.
For example, with TealTiger installed and this checkout as the working directory,

```sh
uv run --locked mcp-statecheck check --expect-tools examples/tealtiger-mcp/tools.json --timeout 120 --stdio -- tealtiger-mcp
```

Review list changes alongside the server changes. Generating the expected
list from the running server in the same job would hide missing tools.

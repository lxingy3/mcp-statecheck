# Does the installed server still work?

A Python wheel can import cleanly and still fail before a client receives its
first message. In Graphify 0.9.29, changing the MCP SDK from 1.29.0 to 2.0.0
broke an import at startup. The client saw stdout close. Running the installed
command directly showed the missing `AnyUrl` import.

The [workflow](../../.github/workflows/installed-servers.yml) checks eight
servers with the published mcp-statecheck 0.2.0 client. It starts each server
over stdio, reads the tool catalog, and checks process exit. It never calls
a tool. Each server runs on a temporary Linux runner.

## Reproduce the Graphify failure

Use Bash, [uv](https://docs.astral.sh/uv/), and an empty directory. The SDK
belongs in the server environment. Keep the client on Python 3.12.

```bash
set -eu
echo '{"directed":false,"multigraph":false,"graph":{},"nodes":[{"id":"a","label":"a"}],"links":[]}' > graph.json
for sdk in 1.29.0 2.0.0; do
  uv venv --python 3.12 "sdk$sdk"
  uv pip install --python "sdk$sdk/bin/python" "graphifyy[mcp]==0.9.29" "mcp==$sdk"
  status=0
  uvx --python 3.12 mcp-statecheck@0.2.0 check --timeout 30 --output "old-$sdk.json" \
    --stdio -- "sdk$sdk/bin/graphify-mcp" --graph graph.json || status=$?
  echo "SDK $sdk exited with check status $status"
done
```

[The historical run](https://github.com/lxingy3/mcp-statecheck/actions/runs/50984328790/job/157399629274)
returned 10 tools with SDK 1.29.0 (exit 0). SDK 2.0.0 stopped before
initialization (exit 2). To see the underlying exception, run
`sdk2.0.0/bin/graphify-mcp --graph graph.json </dev/null`.

[Graphify 2229fd5](https://github.com/Graphify-Labs/graphify/tree/2229fd5871a460d383406b889fe3ba1f7108a418)
has separate registration paths for the two SDKs. The workflow installs
one wheel twice, checks for `query_graph`, then compares the results.
[Both installs](https://github.com/lxingy3/mcp-statecheck/actions/runs/50984328790/job/157399629189)
exposed the same 13 tools with SDKs 1.30.0 and 2.4.0.

## Choose the assertion

The [reference run](https://github.com/lxingy3/mcp-statecheck/actions/runs/50984328790)
includes three deliberate failures. Those jobs verify the specific failure
before passing. The workflow pins source commits and client versions. Some
server dependencies use the project's allowed ranges to exercise a fresh
install, so the resolved versions can change.

| Server | What the check catches |
| --- | --- |
| Browser Use | On a clean install, `--mcp` and `--cli-mcp` must both expose `browser_exec` and agree on the catalog. The [upstream Linux job](https://github.com/browser-use/browser-use/actions/runs/50983291851/job/157396386650) ran both commands. |
| agent-browser | The global npm install must follow cursors without duplicate names. Version 0.45.1 returned 64, 64, and 33 tools. A [source build](https://github.com/lxingy3/mcp-statecheck/actions/runs/50983038616/job/157395453138) added two picture-in-picture tools. |
| MCP for Unity | A process can list all 49 tools and [still outlive the client's one-second shutdown grace period](https://github.com/lxingy3/mcp-statecheck/actions/runs/50983508552/job/157396973885). This job uses the [proposed timer fix](https://github.com/CoplayDev/unity-mcp/pull/1550). |
| FreeCAD MCP | Discover `list_documents` without a GUI on either SDK. Both returned 23 tools. Schema titles differed, so an exact comparison would flag every tool. |
| DuckDuckGo MCP | Start the wheel's console script outside the checkout and look for `search` and `fetch_content` without sending a query. |
| PAL | The uncapped install exits during import on SDK 2.4.0. [PR 482](https://github.com/BeehiveInnovations/pal-mcp-server/pull/482) resolves 1.30.0 and lists 18 tools. |
| MiniMax | Set `PYTHONUNBUFFERED=1` to expose the startup banner on stdout. The client reports `transport.stdio_invalid_message`. The [PR 109 head](https://github.com/MiniMax-AI/MiniMax-MCP/pull/109) returns a valid first frame. |

## Compare saved results

Actions retains these reports for 14 days. With GitHub CLI access to the
run, download them and compare the two successful Graphify traces.

```bash
gh run download 50984328790 --repo lxingy3/mcp-statecheck --dir reports
cd reports/graphify-sdk-comparison
uvx --python 3.12 mcp-statecheck@0.2.0 compare sdk1.json sdk2.json
```

A difference returns exit 1. Inspect the changed fields before treating a
difference as a breaking change. A startup failure produces an incomplete
trace, so diagnose the failed check before comparing catalogs.

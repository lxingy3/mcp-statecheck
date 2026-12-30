# Checking what an MCP package actually ships

A server can pass its unit tests and still fail when a client starts the installed
command. These [four jobs](../../.github/workflows/packaged-servers.yml) build
pinned upstream commits and use the published `mcp-statecheck@0.2.0` client.
They exercise stdio startup and tool discovery. No tool is called.

To try one failure in a browser, open the [Atlassian notebook](atlassian.ipynb)
in Colab and choose **Runtime → Run all** on CPU. It installs the published
0.24.5 and 0.24.6 wheels with the same dependency and checks both sides of
the fix. The workflow below also builds a wheel from source.

## What to look for

| Package | Check | Result in [run 50971697589](https://github.com/lxingy3/mcp-statecheck/actions/runs/50971697589) |
| --- | --- | --- |
| [Context7](https://github.com/upstash/context7/tree/40454194c400cbd1b67711362ba0e756ce74aae4) | Extract the desktop bundle outside the workspace. Compare its manifest entry point with the npm build from the same source. | [Both builds](https://github.com/lxingy3/mcp-statecheck/actions/runs/50971697589/job/157358391696) listed `resolve-library-id` and `query-docs` with matching schemas. |
| [draw.io](https://github.com/jgraph/drawio-mcp/tree/49a92fbb879509072b206e686fdd7102d0a2563e) | Install the npm tarball on Windows, including postinstall, then launch the generated `.cmd` file. | [The installed command](https://github.com/lxingy3/mcp-statecheck/actions/runs/50971697589/job/157358391992) advertised nine tools, including `open_drawio_xml`. |
| [Exa](https://github.com/exa-labs/exa-mcp-server/tree/54f2e2d196b21b4cfc6d6464aed220cdb7b16752) | Run the packed binary with and without `ENABLED_TOOLS=web_search_advanced_exa`. | [The comparison](https://github.com/lxingy3/mcp-statecheck/actions/runs/50971697589/job/157358392046) found the advanced tool in place of `web_search_exa` and `web_fetch_exa`. |
| [MCP Atlassian](https://github.com/sooperset/mcp-atlassian/tree/5828ae3da63644a42a8fb619aec197e8842b10e3) | Install a wheel without the project lockfile. Separately reproduce [#1987](https://github.com/sooperset/mcp-atlassian/issues/1987) with 0.24.5 and `markdown-to-confluence==0.6.7`. | [The fresh install](https://github.com/lxingy3/mcp-statecheck/actions/runs/50971697589/job/157358392020) listed `jira_get_issue`. The old server exited before discovery. A separate import check confirmed the missing `markdown_to_html` symbol. |

## Reproduce the checks

Copy [packaged-servers.yml](../../.github/workflows/packaged-servers.yml) into
`.github/workflows/` on the default branch of a test repository with GitHub
Actions enabled. Select **Actions → Packaged MCP servers → Run workflow**.
The file is self-contained. It checks out the upstream projects directly and
needs no service credentials. The jobs install and run third-party code, so use
disposable runners. Fresh dependency resolution can change the results over time.

To compare the saved reports locally, download and extract the `context7-checks`
and `exa-checks` artifacts into the same directory. Run these commands there
with [uv](https://docs.astral.sh/uv/) installed.

```sh
uvx --python 3.12 mcp-statecheck@0.2.0 compare npm.json mcpb.json
uvx --python 3.12 mcp-statecheck@0.2.0 compare defaults.json exa.json
```

Expect exit code 0 for Context7 and 1 for Exa. The second command deliberately
compares two different configurations. The Atlassian job checks for exit code 2
from `check` on the old wheel and verifies the import failure independently.
A failed startup cannot provide a catalog for `compare`.

## Why both npm install layouts matter

The default npm layout can hide a missing direct dependency. In
[n8n-mcp#1232](https://github.com/czlonkowski/n8n-mcp/issues/1232), the published
server imports Zod, but the runtime manifest leaves it out. The
[script](n8n-install.sh) checks the integrity of the published 2.108.0 tarball
and makes a second copy with the single manifest edit from
[PR #1238](https://github.com/czlonkowski/n8n-mcp/pull/1238). It starts the
installed CLI in four fresh directories.

| npm layout | Original tarball | With `zod` pinned to 3.25.76 |
| --- | --- | --- |
| `linked` | Missing module on startup, exit 2 | Seven tools |
| `hoisted` | Seven tools with Zod 4.6.7 | Seven tools |

In [this run](https://github.com/lxingy3/mcp-statecheck/actions/runs/50976453646/job/157373987687),
all three successful catalogs matched. A discovery check alone cannot detect
a handler that behaves differently with the wrong dependency version. Keep the
version assertion as well as the isolated install.

Run the [n8n-mcp install layouts workflow](../../.github/workflows/n8n-install.yml)
with the script in the same checkout, or use a disposable Linux environment
with Node 24.22.1, npm, Bash, jq, tar, OpenSSL and uv.

```sh
bash examples/packaged-servers/n8n-install.sh
```

The script prints its temporary directory and leaves four JSON reports there.
The cloud job keeps those reports for 14 days. Transitive dependencies can
change when you repeat the experiment. No n8n instance is needed.

These runs took place in this repository. Each upstream project decides whether
to include the corresponding check in its CI.

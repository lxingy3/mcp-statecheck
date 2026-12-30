#!/usr/bin/env bash
# Reproduce n8n-mcp#1232 with the npm package and the manifest edit from #1238.
set -euo pipefail

out=$(mktemp -d)
echo "Reports: $out"
cd "$out"
export npm_config_audit=false npm_config_fund=false
npm pack n8n-mcp@2.108.0 --ignore-scripts --silent
original="$out/n8n-mcp-2.108.0.tgz"
digest=$(openssl dgst -sha512 -binary "$original" | openssl base64 -A)
test "$digest" = 'PfhYtev7eQLBG+xGhhJoxMvgaaBaeEvp5ReUwxWnxowabxVj4a48xW4SEyNmSoyD5bSrCxHqhSvrXhdlc609Eg=='
tar xzf "$original"
node <<'JS'
const fs = require("node:fs");
const manifest = require("./package/package.json");
if (manifest.dependencies.zod) throw Error("Expected the original manifest to omit zod");
manifest.dependencies.zod = "3.25.76";
fs.writeFileSync("package/package.json", JSON.stringify(manifest, null, 2) + "\n");
JS
tar czf pinned.tgz package

client=(uvx --python 3.12 mcp-statecheck@0.2.0)
probe() (
  local layout=$1 variant=$2 tarball=$3 status=0
  local label="$layout-$variant"
  mkdir "$label"
  cd "$label"
  printf '{"private":true}\n' > package.json
  npm install --ignore-scripts --install-strategy="$layout" "$tarball"
  # Resolve the package from the server's own directory, including npm's linked layout.
  node <<'JS'
const {createRequire} = require("node:module");
const fs = require("node:fs");
const resolveFromServer = createRequire(fs.realpathSync("node_modules/n8n-mcp/package.json"));
try {
  console.log("Zod visible to n8n-mcp:", resolveFromServer("zod/package.json").version);
} catch (e) {
  if (e.code !== "MODULE_NOT_FOUND") throw e;
  console.log("Zod is missing from the server's dependency tree");
}
JS
  "${client[@]}" check --timeout 40 --output "$out/$label.json" --stdio -- \
    env -i PATH="$PATH" HOME="$PWD" N8N_MCP_TELEMETRY_DISABLED=true MCP_MODE=stdio \
    node_modules/.bin/n8n-mcp || status=$?
  echo "$label: exit $status"
  if [[ $label == linked-original ]]; then
    test "$status" = 2
    jq -e '.generation.outcome == "infrastructure_error"' "$out/$label.json"
    if env -i PATH="$PATH" HOME="$PWD" N8N_MCP_TELEMETRY_DISABLED=true \
        node -e 'require("./node_modules/n8n-mcp/dist/services/n8n-validation.js")' > diagnostic.log 2>&1; then
      echo 'Could not reproduce the original import failure' >&2
      exit 1
    fi
    grep -F "Cannot find module 'zod'" diagnostic.log
  else
    test "$status" = 0
    jq -e '[.normalized_events[].payload.tools[]?.name] | sort | . as $names |
      if index("tools_documentation") != null and index("search_nodes") != null then $names
      else error("Missing offline documentation tools") end' "$out/$label.json"
  fi
)

probe linked original "$original"
probe linked pinned "$out/pinned.tgz"
probe hoisted original "$original"
probe hoisted pinned "$out/pinned.tgz"
"${client[@]}" compare linked-pinned.json hoisted-pinned.json
"${client[@]}" compare hoisted-original.json hoisted-pinned.json

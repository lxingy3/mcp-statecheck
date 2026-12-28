from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET

import pytest

from mcp_statecheck import cli
from mcp_statecheck._controlled_peer import ControlledHTTPPeer, PeerState

MODERN = "2026-07-28"


def check_args(tmp_path, names):
    expected = tmp_path / "tools.json"
    expected.write_text(json.dumps(names), encoding="utf-8")
    return [
        "check",
        "--expect-tools",
        str(expected),
        "--output",
        str(tmp_path / "run.json"),
    ]


def read_run(tmp_path):
    return json.loads((tmp_path / "run.json").read_bytes())


def test_action_accepts_a_reordered_list_across_stdio_pages(tmp_path, monkeypatch):
    args = [
        *check_args(tmp_path, ["version", "echo", "status"]),
        "--stdio",
        "--",
        sys.executable,
        "-m",
        "mcp_statecheck._controlled_peer",
        "--stdio",
        "--mode",
        "sdk-paged",
    ]
    monkeypatch.setenv("MCP_STATECHECK_ARGUMENTS", json.dumps(args))
    assert cli.action_main() == 0
    run = read_run(tmp_path)
    assert run["generation"]["expected_tools"] == ["echo", "status", "version"]
    methods = [action["method"] for action in run["canonical_actions"]]
    assert methods.count("tools/list") == 3
    assert "tools/call" not in methods
    path = str(tmp_path / "run.json")
    assert cli.main(["compare", path, path]) == 0


def test_difference_uses_the_last_page_and_survives_offline_reporting(
    tmp_path, capsys, monkeypatch
):
    secret = 'private-"value'
    monkeypatch.setenv("EXAMPLE_API_KEY", secret)
    args = check_args(tmp_path, ["echo", "Version", "status", secret, "<new>\nname"])
    with ControlledHTTPPeer("sdk-modern-paged", protocol_version=MODERN) as peer:
        assert cli.main([*args, "--protocol", MODERN, "--url", peer.url]) == 1
        assert peer.state.post_methods == ["server/discover", *["tools/list"] * 3]
    error = capsys.readouterr().err
    assert 'unexpected ["version"]' in error
    assert r"<new>\nname" in error
    assert "private-" not in error
    run = read_run(tmp_path)
    failure = run["failure"]
    assert failure["kind"] == "contract.tool_names"
    assert failure["trigger_action_id"] == "tools-list-page-3"
    assert failure["evidence"] == {
        "missing": ["<new>\nname", "Version", "[REDACTED]"],
        "unexpected": ["version"],
        "duplicates": [],
    }
    assert (
        failure["minimized_reproducer"][-1]["target_action_id"] == "tools-list-page-3"
    )
    monkeypatch.delenv("EXAMPLE_API_KEY")
    junit = tmp_path / "run.xml"
    sarif = tmp_path / "run.sarif"
    html = tmp_path / "run.html"
    assert (
        cli.main(
            [
                "report",
                str(tmp_path / "run.json"),
                "--junit",
                str(junit),
                "--sarif",
                str(sarif),
                "--html",
                str(html),
            ]
        )
        == 1
    )
    assert "missing" in ET.parse(junit).find(".//failure").get("message")
    result = json.loads(sarif.read_bytes())["runs"][0]["results"][0]
    assert 'unexpected ["version"]' in result["message"]["text"]
    page = html.read_text(encoding="utf-8")
    assert "&lt;new&gt;" in page and "<new>" not in page
    for path in [tmp_path / "run.json", junit, sarif, html]:
        assert b"private-" not in path.read_bytes()


@pytest.mark.parametrize("variant", ["duplicate", "no-tools", "invalid", "partial"])
def test_contract_respects_discovery_and_protocol_errors(
    tmp_path, monkeypatch, variant
):
    respond = PeerState.handle_stdio

    def handle(self, message):
        replies = respond(self, message)
        if message["method"] == "server/discover" and variant == "no-tools":
            replies[0]["result"]["capabilities"] = {}
        if message["method"] == "tools/list":
            tools = replies[0]["result"]["tools"]
            if variant == "duplicate":
                tools.append(tools[0])
            if variant == "invalid":
                tools[0].pop("inputSchema")
        return replies

    monkeypatch.setattr(PeerState, "handle_stdio", handle)
    args = check_args(tmp_path, ["echo"])
    mode = "sdk-modern-paged" if variant == "partial" else "sdk-modern-smoke"
    with ControlledHTTPPeer(mode, protocol_version=MODERN) as peer:
        args += ["--protocol", MODERN, "--url", peer.url, "--max-tool-pages", "1"]
        assert cli.main(args) == (2 if variant == "partial" else 1)
        if variant == "no-tools":
            assert peer.state.post_methods == ["server/discover"]
    run = read_run(tmp_path)
    if variant == "partial":
        assert run["generation"]["outcome"] == "infrastructure_error"
        assert "failure" not in run
    elif variant == "invalid":
        assert run["failure"]["kind"] == "protocol.invalid_tools_list_result"
    elif variant == "duplicate":
        assert run["failure"]["evidence"]["duplicates"] == ["echo"]
    else:
        assert run["failure"]["trigger_action_id"] == "discover"
        assert run["failure"]["evidence"]["missing"] == ["echo"]


@pytest.mark.parametrize(
    "data",
    [
        None,
        b"not JSON",
        b"\xff",
        b"{}",
        b"[]",
        b"[1]",
        b'[" "]',
        b'["a","a"]',
        rb'["\ud800"]',
    ],
)
def test_invalid_contract_fails_before_starting(tmp_path, monkeypatch, data):
    def unexpected(*args, **kwargs):
        pytest.fail("the server should not start")

    monkeypatch.setattr(cli, "_execute_check", unexpected)
    source = tmp_path / "tools.json"
    if data is not None:
        source.write_bytes(data)
    output = tmp_path / "run.json"
    with pytest.raises(SystemExit) as exc:
        cli.main(
            [
                "check",
                "--expect-tools",
                str(source),
                "--output",
                str(output),
                "--stdio",
                "--",
                "server",
            ]
        )
    assert exc.value.code == 2
    assert not output.exists()


@pytest.mark.parametrize("option", ["--output", "--junit", "--sarif", "--html"])
def test_output_cannot_overwrite_the_contract(tmp_path, option):
    args = check_args(tmp_path, ["echo"])
    source = tmp_path / "tools.json"
    destination = tmp_path / "alias"
    destination.hardlink_to(source)
    with pytest.raises(SystemExit) as exc:
        cli.main([*args, option, str(destination), "--stdio", "--", "server"])
    assert exc.value.code == 2
    assert json.loads(source.read_bytes()) == ["echo"]
    assert not (tmp_path / "run.json").exists()


@pytest.mark.parametrize("protocol", ["2025-11-25", MODERN])
def test_matching_names_can_hide_a_last_page_schema_change(
    tmp_path, capsys, monkeypatch, protocol
):
    args = check_args(tmp_path, ["version", "status", "echo"])
    mode = "sdk-modern-paged" if protocol == MODERN else "sdk-paged"
    respond = PeerState.handle_stdio

    def handle(self, message):
        replies = respond(self, message)
        if message["method"] == "tools/list":
            for tool in replies[0]["result"]["tools"]:
                if tool["name"] == "version":
                    tool["inputSchema"]["properties"] = {
                        "path/name~id": {"type": field_type}
                    }
        return replies

    monkeypatch.setattr(PeerState, "handle_stdio", handle)
    paths = []
    for field_type in ("string", "integer"):
        with ControlledHTTPPeer(mode, protocol_version=protocol) as peer:
            assert (
                cli.main([*args, "--protocol-version", protocol, "--url", peer.url])
                == 0
            )
            assert peer.state.post_methods.count("tools/list") == 3
            assert "tools/call" not in peer.state.post_methods
        path = tmp_path / f"{field_type}.json"
        (tmp_path / "run.json").rename(path)
        paths.append(str(path))

    capsys.readouterr()
    assert cli.main(["compare", *paths, "--tool", "status", "--details"]) == 0
    assert json.loads(capsys.readouterr().out)["details"] == {}
    assert cli.main(["compare", *paths, "--tool", "version", "--details"]) == 1
    diff = json.loads(capsys.readouterr().out)
    assert diff["changed"] == {"version": ["inputSchema"]}
    assert diff["details"]["version"]["changed"] == [
        "/inputSchema/properties/path~1name~0id/type"
    ]

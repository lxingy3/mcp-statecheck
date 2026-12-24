"""Command-line entry point for checking MCP servers and rendering reports."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from math import isfinite
from pathlib import Path
from urllib.parse import urlsplit

import anyio
import httpx

from . import __version__
from .catalog import (
    DEFAULT_TOOL_PAGE_LIMIT,
    ToolPages,
    compare_catalogs,
    is_tool_page,
    read_expected_tools,
    tool_name_diff,
    tool_page_id,
    tool_page_responses,
)
from .execution import (
    ExecutionProtocolError,
    ExecutionResult,
    execute_http,
    execute_stdio,
)
from .invariants import Failure, failure_signature
from .model import (
    MODERN_PROTOCOL_VERSIONS,
    PROTOCOL_VERSIONS,
    Action,
    ActionKind,
    JsonValue,
)
from .reports import (
    ReportError,
    artifact_status,
    load_artifact,
    tool_contract_message,
    validate_output_paths,
    write_reports,
)
from .trace import TraceRecorder, redact
from .transports import (
    HTTPProtocolError,
    HTTPTimeout,
    HTTPTransportError,
    StdioError,
    StdioProtocolError,
    StdioTimeout,
)

DEFAULT_PROTOCOL_VERSION = PROTOCOL_VERSIONS[-1]
DEFAULT_ARTIFACT = Path("artifacts/run.json")
DEFAULT_MATRIX_OUTPUT = Path("artifacts/matrix")
DEFAULT_MODERN_MATRIX_OUTPUT = Path("artifacts/m6/matrix")
_HEADER_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_HEADER_VALUE = re.compile(r"^[\t\x20-\x7e]+$")


def _positive_float(value: str) -> float:
    number = float(value)
    if not isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and positive")
    return number


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-statecheck",
        description="Protocol smoke checks and offline reports for MCP implementations.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    check = subparsers.add_parser(
        "check",
        help="run the quick protocol smoke check against one explicit server",
    )
    target = check.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--stdio",
        action="store_true",
        help="start the server command following a required -- delimiter",
    )
    target.add_argument("--url", help="explicit Streamable HTTP endpoint")
    check.add_argument(
        "--header-env",
        action="append",
        default=[],
        metavar="HEADER=ENV",
        help="read an HTTP header value from an environment variable",
    )
    check.add_argument(
        "--protocol-version",
        "--protocol",
        choices=(*PROTOCOL_VERSIONS, *MODERN_PROTOCOL_VERSIONS),
        default=DEFAULT_PROTOCOL_VERSION,
    )
    check.add_argument("--timeout", type=_positive_float, default=5.0)
    check.add_argument(
        "--max-tool-pages",
        type=_positive_int,
        default=DEFAULT_TOOL_PAGE_LIMIT,
        help="maximum pages to read from tools/list (default: %(default)s)",
    )
    check.add_argument(
        "--expect-tools",
        type=Path,
        metavar="FILE",
        help="require exactly the tool names in a JSON array, each listed once",
    )
    check.add_argument("--output", type=Path, default=DEFAULT_ARTIFACT)
    _add_report_outputs(check)
    check.add_argument("server_command", nargs=argparse.REMAINDER)

    report = subparsers.add_parser(
        "report",
        help="render one saved artifact without network access",
    )
    report.add_argument("artifact", type=Path)
    report.add_argument("--json", type=Path, metavar="PATH")
    _add_report_outputs(report)

    compare = subparsers.add_parser(
        "compare", help="compare tool schemas from two successful checks offline"
    )
    compare.add_argument("baseline", type=Path)
    compare.add_argument("current", type=Path)
    compare.add_argument(
        "--tool",
        action="append",
        default=[],
        metavar="NAME",
        help="limit the comparison to an exact tool name (repeatable)",
    )
    compare.add_argument(
        "--details",
        action="store_true",
        help="include JSON Pointer paths for changes within tool schemas",
    )

    matrix = subparsers.add_parser(
        "matrix",
        help="run the locked Python and TypeScript SDK transport matrix",
    )
    matrix.add_argument("config", nargs="?", type=Path)
    matrix.add_argument(
        "--profile",
        choices=("legacy", "modern"),
        help="select a bundled legacy-session or modern-stateless benchmark",
    )
    matrix.add_argument("--output", type=Path)
    matrix.add_argument(
        "--check",
        action="store_true",
        help="compare generated traces with the explicit output directory",
    )

    replay = subparsers.add_parser(
        "replay",
        help="replay one allowlisted package-controlled failure artifact",
    )
    replay.add_argument("artifact", type=Path)
    replay.add_argument("--timeout", type=_positive_float, default=5.0)

    tasks = subparsers.add_parser(
        "tasks",
        help="generate, shrink, and replay a controlled Tasks extension defect",
    )
    tasks.add_argument(
        "--fixture",
        choices=(
            "task-terminal-regression",
            "task-input-key-reuse",
            "task-result-shape",
        ),
        default="task-terminal-regression",
    )
    tasks.add_argument(
        "--transport", choices=("stdio", "streamable-http"), default="stdio"
    )
    tasks.add_argument("--seed", type=int, default=20260904)
    tasks.add_argument("--timeout", type=_positive_float, default=5.0)
    tasks.add_argument(
        "--output", type=Path, default=Path("artifacts/tasks-failure.json")
    )
    _add_report_outputs(tasks)

    subscriptions = subparsers.add_parser(
        "subscriptions",
        help="generate, shrink, and replay a controlled subscription delivery defect",
    )
    subscriptions.add_argument(
        "--fixture",
        choices=(
            "notification-before-ack",
            "wrong-subscription-id",
            "unsolicited-notification",
        ),
        default="notification-before-ack",
    )
    subscriptions.add_argument(
        "--transport", choices=("stdio", "streamable-http"), default="stdio"
    )
    subscriptions.add_argument("--seed", type=int, default=20260927)
    subscriptions.add_argument("--timeout", type=_positive_float, default=5.0)
    subscriptions.add_argument(
        "--output", type=Path, default=Path("artifacts/subscriptions-failure.json")
    )
    _add_report_outputs(subscriptions)
    return parser


def _add_report_outputs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--junit", type=Path, metavar="PATH")
    parser.add_argument("--sarif", type=Path, metavar="PATH")
    parser.add_argument("--html", type=Path, metavar="PATH")


def _smoke_actions(protocol_version: str) -> tuple[Action, ...]:
    if protocol_version in MODERN_PROTOCOL_VERSIONS:
        return (
            Action(
                "discover",
                ActionKind.DISCOVER,
                mcp_request_id=1,
                protocol_version=protocol_version,
            ),
            Action(
                "discover-response", ActionKind.RESPONSE, target_action_id="discover"
            ),
            Action(
                "tools-list",
                ActionKind.REQUEST,
                mcp_request_id=2,
                method="tools/list",
                protocol_version=protocol_version,
            ),
            Action(
                "tools-list-response",
                ActionKind.RESPONSE,
                target_action_id="tools-list",
            ),
        )
    return (
        Action(
            "initialize",
            ActionKind.INITIALIZE,
            mcp_request_id=1,
            protocol_version=protocol_version,
            capabilities={},
        ),
        Action(
            "initialize-response",
            ActionKind.RESPONSE,
            target_action_id="initialize",
        ),
        Action("initialized", ActionKind.INITIALIZED),
        Action(
            "ping",
            ActionKind.REQUEST,
            mcp_request_id=2,
            method="ping",
            payload={},
        ),
        Action(
            "ping-response",
            ActionKind.RESPONSE,
            target_action_id="ping",
        ),
        Action(
            "tools-list",
            ActionKind.REQUEST,
            mcp_request_id=3,
            method="tools/list",
            payload={},
        ),
        Action(
            "tools-list-response",
            ActionKind.RESPONSE,
            target_action_id="tools-list",
        ),
    )


def _header_values(
    assignments: Sequence[str],
) -> tuple[dict[str, str], tuple[str, ...]]:
    headers: dict[str, str] = {}
    seen: set[str] = set()
    secrets: list[str] = []
    for assignment in assignments:
        if "=" not in assignment:
            raise ValueError("header environment reference must be HEADER=ENV")
        name, variable = assignment.split("=", 1)
        if not _HEADER_NAME.fullmatch(name) or not variable:
            raise ValueError("header environment reference must be HEADER=ENV")
        folded = name.casefold()
        if folded in seen:
            raise ValueError(f"duplicate HTTP header: {name}")
        value = os.environ.get(variable)
        if value is None or not value:
            raise ValueError(f"environment variable is missing or empty: {variable}")
        if not _HEADER_VALUE.fullmatch(value):
            raise ValueError(f"environment variable is not a valid header: {variable}")
        seen.add(folded)
        headers[name] = value
        secrets.append(value)
    return headers, tuple(secrets)


def _validated_target(
    args: argparse.Namespace,
) -> tuple[str, tuple[str, ...] | str, dict[str, str], tuple[str, ...]]:
    command = tuple(args.server_command)
    if args.stdio:
        if args.header_env:
            raise ValueError("--header-env is only valid with --url")
        if not command or command[0] != "--" or len(command) == 1:
            raise ValueError("--stdio requires -- followed by a server command")
        return "stdio", command[1:], {}, ()

    if command:
        raise ValueError("--url does not accept a server command")
    invalid_url = "--url must be an HTTP(S) endpoint without credentials or a fragment"
    try:
        parsed = urlsplit(args.url)
        http_url = httpx.URL(args.url)
        _ = parsed.port
    except (ValueError, httpx.InvalidURL) as exc:
        raise ValueError(invalid_url) from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or not parsed.hostname
        or not http_url.host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise ValueError(invalid_url)
    headers, secrets = _header_values(args.header_env)
    return "streamable-http", args.url, headers, secrets


async def _execute_check(
    actions: list[Action],
    transport: str,
    target: tuple[str, ...] | str,
    headers: Mapping[str, str],
    timeout: float,
    protocol_version: str,
    max_tool_pages: int,
) -> ExecutionResult:
    modern = protocol_version in MODERN_PROTOCOL_VERSIONS
    pages = ToolPages(modern, allow_single_page_duplicates=True)

    def follow_response(response: Mapping[str, JsonValue]) -> tuple[Action, ...] | None:
        target_action = response["target_action_id"]
        if target_action == "discover":
            capabilities, _ = _discover_capabilities(response, protocol_version)
            if capabilities is None or "tools" not in capabilities:
                del actions[2:]
                return ()
        if not is_tool_page(target_action) or response["outcome"] != "success":
            return None
        if (
            pages.add(response["payload"]) is not None
            or pages.next_cursor is None
            or pages.count == max_tool_pages
        ):
            return None
        number = pages.count + 1
        action_id = tool_page_id(number)
        following = (
            Action(
                action_id,
                ActionKind.REQUEST,
                mcp_request_id=number + (1 if modern else 2),
                method="tools/list",
                protocol_version=protocol_version if modern else None,
                payload={"cursor": pages.next_cursor},
            ),
            Action(
                f"{action_id}-response", ActionKind.RESPONSE, target_action_id=action_id
            ),
        )
        actions.extend(following)
        return following

    if transport == "stdio":
        if not isinstance(target, tuple):
            raise AssertionError("stdio target must be an argv tuple")
        return await execute_stdio(
            actions, target, timeout=timeout, after_response=follow_response
        )
    if not isinstance(target, str):
        raise AssertionError("HTTP target must be a URL")
    return await execute_http(
        actions,
        target,
        headers=headers,
        timeout=timeout,
        after_response=follow_response,
    )


def _spec(protocol_version: str, location: str) -> str:
    return (
        f"https://modelcontextprotocol.io/specification/{protocol_version}/{location}"
    )


def _failure(
    *,
    kind: str,
    spec_reference: str,
    trigger_action_id: str,
    evidence: dict[str, JsonValue],
) -> Failure:
    return Failure(
        kind=kind,
        spec_reference=spec_reference,
        trigger_action_id=trigger_action_id,
        evidence=evidence,
        signature=failure_signature(kind, evidence),
    )


def _response(
    events: Sequence[Mapping[str, object]],
    target_action_id: str,
    *,
    method: str,
    protocol_version: str,
) -> tuple[Mapping[str, object] | None, Failure | None]:
    matches = [
        event
        for event in events
        if event.get("kind") == "response"
        and event.get("target_action_id") == target_action_id
    ]
    if len(matches) == 1:
        return matches[0], None
    reason = "missing" if not matches else "ambiguous"
    evidence: dict[str, JsonValue] = {
        "direction": "server_to_client",
        "method": method,
        "reason": reason,
        "subject": "server",
    }
    return None, _failure(
        kind="protocol.response_missing_or_ambiguous",
        spec_reference=_spec(protocol_version, "basic/index#responses"),
        trigger_action_id=target_action_id,
        evidence=evidence,
    )


def _invalid_result(
    method: str,
    reason: str,
    protocol_version: str,
    *,
    action_id: str | None = None,
) -> Failure:
    action_id = (
        action_id
        or {
            "initialize": "initialize",
            "server/discover": "discover",
            "ping": "ping",
            "tools/list": "tools-list",
        }[method]
    )
    location = {
        "initialize": "basic/lifecycle#initialization",
        "server/discover": "server/discover",
        "ping": "basic/utilities/ping",
        "tools/list": "server/tools#listing-tools",
    }[method]
    evidence: dict[str, JsonValue] = {
        "direction": "server_to_client",
        "method": method,
        "reason": reason,
        "subject": "server",
    }
    return _failure(
        kind=f"protocol.invalid_{method.replace('/', '_')}_result",
        spec_reference=_spec(protocol_version, location),
        trigger_action_id=action_id,
        evidence=evidence,
    )


def _discover_capabilities(
    response: Mapping[str, object], protocol_version: str
) -> tuple[Mapping[str, object] | None, Failure | None]:
    payload = response.get("payload")
    if response.get("outcome") != "success":
        reason = "error_response"
    elif not isinstance(payload, Mapping) or payload.get("resultType") != "complete":
        reason = "invalid_completion"
    else:
        versions = payload.get("supportedVersions")
        capabilities = payload.get("capabilities")
        if not isinstance(versions, list) or any(
            not isinstance(version, str) for version in versions
        ):
            reason = "invalid_supported_versions"
        elif protocol_version not in versions:
            reason = "unsupported_protocol_version"
        elif not isinstance(capabilities, Mapping) or (
            "tools" in capabilities and not isinstance(capabilities["tools"], Mapping)
        ):
            reason = "invalid_capabilities"
        else:
            return capabilities, None
    return None, _invalid_result("server/discover", reason, protocol_version)


def _evaluate(
    result: ExecutionResult,
    *,
    protocol_version: str,
    transport: str,
    max_tool_pages: int,
) -> tuple[Failure | None, str | None]:
    if transport == "stdio":
        if result.returncode is None:
            return None, "stdio server cleanup did not report a process status"
        if result.returncode != 0:
            return None, f"stdio server exited with status {result.returncode}"
    elif result.returncode is not None:
        return None, "HTTP execution returned an unexpected process status"
    elif result.cleanup.get("client_closed") is not True:
        return None, "HTTP client cleanup was not confirmed"

    for event in result.events:
        if event.get("kind") == "timeout":
            return None, "the server operation timed out"
        if event.get("kind") == "http_error":
            status = event.get("status")
            label = str(status) if type(status) is int else "invalid"
            return None, f"HTTP {label} prevented the check"

    if protocol_version in MODERN_PROTOCOL_VERSIONS:
        discover, failure = _response(
            result.events,
            "discover",
            method="server/discover",
            protocol_version=protocol_version,
        )
        if failure is not None:
            return failure, None
        assert discover is not None
        capabilities, failure = _discover_capabilities(discover, protocol_version)
        if capabilities is None or "tools" not in capabilities:
            return failure, None
        return _evaluate_tools(
            result.events, capabilities, protocol_version, max_tool_pages
        )

    initialize, failure = _response(
        result.events,
        "initialize",
        method="initialize",
        protocol_version=protocol_version,
    )
    if failure is not None:
        return failure, None
    assert initialize is not None
    if initialize.get("outcome") != "success":
        return _invalid_result("initialize", "error_response", protocol_version), None
    initialize_payload = initialize.get("payload")
    if not isinstance(initialize_payload, Mapping):
        return _invalid_result(
            "initialize", "non_object_result", protocol_version
        ), None
    negotiated = initialize_payload.get("protocolVersion")
    if negotiated not in PROTOCOL_VERSIONS:
        return _invalid_result(
            "initialize",
            "unsupported_protocol_version",
            protocol_version,
        ), None
    capabilities = initialize_payload.get("capabilities")
    server_info = initialize_payload.get("serverInfo")
    if not isinstance(capabilities, Mapping):
        return _invalid_result(
            "initialize", "invalid_capabilities", protocol_version
        ), None
    if (
        not isinstance(server_info, Mapping)
        or not isinstance(server_info.get("name"), str)
        or not isinstance(server_info.get("version"), str)
    ):
        return _invalid_result(
            "initialize", "invalid_server_info", protocol_version
        ), None

    ping, failure = _response(
        result.events,
        "ping",
        method="ping",
        protocol_version=protocol_version,
    )
    if failure is not None:
        return failure, None
    assert ping is not None
    if ping.get("outcome") != "success" or not isinstance(ping.get("payload"), Mapping):
        return _invalid_result("ping", "invalid_response", protocol_version), None

    return _evaluate_tools(
        result.events, capabilities, protocol_version, max_tool_pages
    )


def _evaluate_tools(
    events: Sequence[Mapping[str, object]],
    capabilities: Mapping[str, object],
    protocol_version: str,
    max_tool_pages: int,
) -> tuple[Failure | None, str | None]:
    _, failure = _response(
        events, "tools-list", method="tools/list", protocol_version=protocol_version
    )
    if failure is not None:
        return failure, None
    pages = ToolPages(
        protocol_version in MODERN_PROTOCOL_VERSIONS, allow_single_page_duplicates=True
    )
    for number, event in enumerate(tool_page_responses(events), start=1):
        if event.get("outcome") != "success":
            if number == 1 and "tools" not in capabilities:
                return None, None
            reason = (
                "error_despite_declared_capability" if number == 1 else "page_error"
            )
        else:
            reason = pages.add(event.get("payload"))
        if reason is not None:
            return _invalid_result(
                "tools/list", reason, protocol_version, action_id=tool_page_id(number)
            ), None
    if pages.next_cursor is not None:
        if pages.count >= max_tool_pages:
            return None, f"tools/list exceeded --max-tool-pages ({max_tool_pages})"
        return None, "tools/list ended before the final page"
    return None, None


def _safe_message(
    value: object,
    *,
    secret_values: Sequence[str] = (),
) -> str:
    safe = redact(
        str(value),
        secret_values=secret_values,
        environment=os.environ,
    )
    return safe if isinstance(safe, str) else "operation failed"


def _protocol_exception_failure(
    exc: BaseException,
    *,
    protocol_version: str,
    transport: str,
) -> Failure:
    if isinstance(exc, StdioProtocolError):
        kind = "transport.stdio_invalid_message"
    elif isinstance(exc, HTTPProtocolError):
        kind = "transport.http_invalid_response"
    else:
        kind = "protocol.invalid_peer_message"
    evidence: dict[str, JsonValue] = {
        "direction": "server_to_client",
        "subject": "server",
        "transport": transport,
        "violation": "invalid_message",
    }
    return _failure(
        kind=kind,
        spec_reference=_spec(protocol_version, "basic/index#messages"),
        trigger_action_id="check",
        evidence=evidence,
    )


def _reproducer(
    actions: Sequence[Action],
    trigger_action_id: str,
) -> tuple[dict[str, JsonValue], ...]:
    if not any(action.action_id == trigger_action_id for action in actions):
        return tuple(action.to_dict() for action in actions)
    end = next(
        index
        for index, action in enumerate(actions)
        if action.action_id == trigger_action_id
    )
    for index, action in enumerate(actions[end + 1 :], start=end + 1):
        if (
            action.kind is ActionKind.RESPONSE
            and action.target_action_id == trigger_action_id
        ):
            end = index
            break
    return tuple(action.to_dict() for action in actions[: end + 1])


def _alias_tool_cursors(
    actions: Sequence[Action], events: Sequence[Mapping[str, object]]
) -> tuple[list[Action], list[Mapping[str, object]]]:
    aliases: dict[str, str] = {}

    def alias(cursor: str) -> str:
        return aliases.setdefault(cursor, f"[TOOL_CURSOR_{len(aliases) + 1}]")

    recorded_actions = []
    for action in actions:
        payload = action.payload
        if (
            action.method == "tools/list"
            and isinstance(payload, dict)
            and isinstance(cursor := payload.get("cursor"), str)
        ):
            action = replace(action, payload={**payload, "cursor": alias(cursor)})
        recorded_actions.append(action)

    recorded_events = []
    for event in events:
        payload = event.get("payload")
        if (
            event.get("kind") == "response"
            and is_tool_page(event.get("target_action_id"))
            and isinstance(payload, dict)
            and isinstance(cursor := payload.get("nextCursor"), str)
        ):
            event = {**event, "payload": {**payload, "nextCursor": alias(cursor)}}
        recorded_events.append(event)
    return recorded_actions, recorded_events


def _write_check_artifact(
    args: argparse.Namespace,
    *,
    actions: Sequence[Action],
    events: Sequence[Mapping[str, object]],
    transport: str,
    secret_values: Sequence[str],
    outcome: str,
    expected_tools: frozenset[str] | None,
    cleanup: Mapping[str, object] | None = None,
    failure: Failure | None = None,
) -> Path:
    actions, events = _alias_tool_cursors(actions, events)
    generation = {
        "engine": "mcp-statecheck CLI",
        "outcome": outcome,
        "profile": "quick",
    }
    if expected_tools is not None:
        generation["expected_tools"] = sorted(expected_tools)
    recorder = TraceRecorder(
        protocol_version=args.protocol_version,
        adapter="wire",
        sdk_version="none",
        transport=transport,
        seed=0,
        secret_values=secret_values,
        environment=os.environ,
        fixture_id="server-smoke",
        cleanup=cleanup,
        generation=generation,
    )
    for action in actions:
        recorder.record_action(action.to_dict())
    for event in events:
        recorder.record_event(event)
    if failure is not None:
        recorder.set_failure(
            kind=failure.kind,
            spec_reference=failure.spec_reference,
            signature=failure.signature,
            minimized_reproducer=_reproducer(
                actions,
                failure.trigger_action_id,
            ),
            trigger_action_id=failure.trigger_action_id,
            evidence=failure.evidence,
        )
    artifact_path = recorder.write(args.output)
    write_reports(
        recorder.artifact(),
        source_path=artifact_path,
        junit_path=args.junit,
        sarif_path=args.sarif,
        html_path=args.html,
        secret_values=secret_values,
        environment=os.environ,
    )
    return artifact_path


def _run_check(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
) -> int:
    try:
        transport, target, headers, secrets = _validated_target(args)
        expected_tools = (
            read_expected_tools(args.expect_tools) if args.expect_tools else None
        )
        validate_output_paths(
            source_path=args.expect_tools,
            json_path=args.output,
            junit_path=args.junit,
            sarif_path=args.sarif,
            html_path=args.html,
        )
    except ValueError as exc:
        parser.error(str(exc))
    actions = list(_smoke_actions(args.protocol_version))

    try:
        result = anyio.run(
            _execute_check,
            actions,
            transport,
            target,
            headers,
            args.timeout,
            args.protocol_version,
            args.max_tool_pages,
        )
    except (ExecutionProtocolError, StdioProtocolError, HTTPProtocolError) as exc:
        message = _safe_message(exc, secret_values=secrets)
        failure = _protocol_exception_failure(
            exc,
            protocol_version=args.protocol_version,
            transport=transport,
        )
        events = (
            {
                "kind": "protocol_error",
                "message": message,
                "target_action_id": None,
            },
        )
        try:
            path = _write_check_artifact(
                args,
                actions=actions,
                events=events,
                transport=transport,
                secret_values=secrets,
                outcome="failure",
                expected_tools=expected_tools,
                failure=failure,
            )
        except (OSError, ReportError) as write_error:
            print(f"mcp-statecheck: {_safe_message(write_error)}", file=sys.stderr)
            return 2
        print(
            f"Check failed: {failure.kind} ({failure.signature}); wrote {path}",
            file=sys.stderr,
        )
        return 1
    except (
        StdioTimeout,
        HTTPTimeout,
        TimeoutError,
        StdioError,
        HTTPTransportError,
    ) as exc:
        message = _safe_message(exc, secret_values=secrets)
        events = (
            {
                "kind": "infrastructure_error",
                "message": message,
                "target_action_id": None,
            },
        )
        try:
            path = _write_check_artifact(
                args,
                actions=actions,
                events=events,
                transport=transport,
                secret_values=secrets,
                outcome="infrastructure_error",
                expected_tools=expected_tools,
            )
        except (OSError, ReportError) as write_error:
            print(f"mcp-statecheck: {_safe_message(write_error)}", file=sys.stderr)
            return 2
        print(
            f"Check infrastructure error: {message}; wrote {path}",
            file=sys.stderr,
        )
        return 2

    failure, infrastructure_error = _evaluate(
        result,
        protocol_version=args.protocol_version,
        transport=transport,
        max_tool_pages=args.max_tool_pages,
    )
    if expected_tools is not None and failure is None and infrastructure_error is None:
        pages = tool_page_responses(result.events)
        diff = tool_name_diff(expected_tools, pages)
        if any(diff.values()):
            evidence = redact(diff, secret_values=secrets, environment=os.environ)
            assert isinstance(evidence, dict)
            failure = _failure(
                kind="contract.tool_names",
                spec_reference="--expect-tools",
                trigger_action_id=tool_page_id(len(pages)) if pages else "discover",
                evidence=evidence,
            )
    events: list[Mapping[str, object]] = list(result.events)
    if infrastructure_error is not None:
        events.append(
            {
                "kind": "infrastructure_error",
                "message": infrastructure_error,
                "target_action_id": None,
            }
        )
    cleanup: dict[str, object] = dict(result.cleanup)
    if transport == "stdio":
        cleanup.update(
            {
                "server_reaped": result.returncode is not None,
                "server_returncode": result.returncode,
            }
        )
    outcome = (
        "infrastructure_error"
        if infrastructure_error is not None
        else "failure"
        if failure is not None
        else "passed"
    )
    try:
        path = _write_check_artifact(
            args,
            actions=actions,
            events=events,
            transport=transport,
            secret_values=secrets,
            outcome=outcome,
            expected_tools=expected_tools,
            cleanup=cleanup,
            failure=failure,
        )
    except (OSError, ReportError) as exc:
        print(f"mcp-statecheck: {_safe_message(exc)}", file=sys.stderr)
        return 2
    if infrastructure_error is not None:
        print(
            f"Check infrastructure error: {infrastructure_error}; wrote {path}",
            file=sys.stderr,
        )
        return 2
    if failure is not None:
        if failure.kind == "contract.tool_names":
            print(tool_contract_message(failure.evidence), file=sys.stderr)
        print(
            f"Check failed: {failure.kind} ({failure.signature}); wrote {path}",
            file=sys.stderr,
        )
        return 1
    if expected_tools is not None:
        print(f"Verified {len(expected_tools)} tool names")
    print(f"Check passed: wrote {path}")
    return 0


def _run_report(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
) -> int:
    if (
        args.json is None
        and args.junit is None
        and args.sarif is None
        and args.html is None
    ):
        parser.error(
            "report requires at least one of --json, --junit, --sarif, or --html"
        )
    try:
        artifact = load_artifact(args.artifact, environment=os.environ)
        written = write_reports(
            artifact,
            source_path=args.artifact,
            json_path=args.json,
            junit_path=args.junit,
            sarif_path=args.sarif,
            html_path=args.html,
            environment=os.environ,
        )
    except ReportError as exc:
        print(f"mcp-statecheck: {_safe_message(exc)}", file=sys.stderr)
        return 2
    print(
        f"Report wrote {len(written)} file{'s' if len(written) != 1 else ''}: "
        + ", ".join(str(path) for path in written)
    )
    return {
        "passed": 0,
        "failure": 1,
        "infrastructure_error": 2,
    }[artifact_status(artifact)]


def _run_compare(args: argparse.Namespace) -> int:
    try:
        baseline = load_artifact(args.baseline, environment=os.environ)
        current = load_artifact(args.current, environment=os.environ)
        diff = compare_catalogs(
            baseline, current, tools=args.tool, details=args.details
        )
    except ReportError as exc:
        print(f"mcp-statecheck: {_safe_message(exc)}", file=sys.stderr)
        return 2
    print(json.dumps(diff, indent=2, sort_keys=True))
    return 1 if diff["status"] == "changed" else 0


def _run_matrix(args: argparse.Namespace) -> int:
    from .matrix import (
        MatrixError,
        MatrixFailure,
        _action_profile,
        _modern_config,
        check_matrix,
        run_matrix,
    )

    if args.profile is not None and args.config is not None:
        print(
            "mcp-statecheck: --profile cannot be combined with a config path",
            file=sys.stderr,
        )
        return 2
    bundled_profile = args.profile or "legacy"
    try:
        config = _modern_config() if bundled_profile == "modern" else args.config
        action_profile = (
            _action_profile(config)
            if args.config is not None
            else (
                "modern-stateless" if bundled_profile == "modern" else "legacy-session"
            )
        )
        cell_count = 4 if action_profile == "modern-stateless" else 16
        output = args.output or (
            DEFAULT_MODERN_MATRIX_OUTPUT
            if action_profile == "modern-stateless"
            else DEFAULT_MATRIX_OUTPUT
        )
        if args.check:
            check_matrix(config, output)
        else:
            written = run_matrix(config, output)
    except MatrixFailure as exc:
        print(
            f"Matrix found a compatibility failure: {_safe_message(exc)}",
            file=sys.stderr,
        )
        return 1
    except MatrixError as exc:
        print(f"mcp-statecheck: {_safe_message(exc)}", file=sys.stderr)
        return 2
    if args.check:
        print(
            f"Matrix passed: {cell_count}/{cell_count} locked SDK transport "
            "cells match artifacts"
        )
    else:
        print(f"Matrix passed: wrote {len(written)} locked SDK transport traces")
    return 0


def _run_replay(args: argparse.Namespace) -> int:
    from .replay import (
        ReplayInfrastructureError,
        ReplayMismatch,
        replay_artifact,
    )

    try:
        result = anyio.run(replay_artifact, args.artifact, 10, args.timeout)
    except ReplayMismatch as exc:
        print(f"Replay mismatch: {_safe_message(exc)}", file=sys.stderr)
        return 1
    except (
        ExecutionProtocolError,
        HTTPProtocolError,
        HTTPTimeout,
        HTTPTransportError,
        OSError,
        ReplayInfrastructureError,
        ReportError,
        StdioError,
        StdioProtocolError,
        StdioTimeout,
        TimeoutError,
    ) as exc:
        print(f"mcp-statecheck: {_safe_message(exc)}", file=sys.stderr)
        return 2
    print(
        f"Replay reproduced {result.expected_signature} "
        f"in {len(result.attempts)}/{len(result.attempts)} attempts",
        file=sys.stderr,
    )
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.subcommand == "check":
        return _run_check(args, parser)
    if args.subcommand == "report":
        return _run_report(args, parser)
    if args.subcommand == "compare":
        return _run_compare(args)
    if args.subcommand == "matrix":
        return _run_matrix(args)
    if args.subcommand == "replay":
        return _run_replay(args)
    if args.subcommand in {"tasks", "subscriptions"}:
        return _run_controlled_campaign(args)
    raise AssertionError(f"unhandled subcommand: {args.subcommand}")


def _run_controlled_campaign(args: argparse.Namespace) -> int:
    from .replay import ReplayInfrastructureError, ReplayMismatch
    from .stateful import NoFailureFound

    if args.subcommand == "tasks":
        from .task_campaign import build_task_artifact as build_artifact

        label = "Tasks"
    else:
        from .subscription_campaign import build_artifact

        label = "Subscriptions"

    try:
        validate_output_paths(
            source_path=args.output,
            junit_path=args.junit,
            sarif_path=args.sarif,
            html_path=args.html,
        )
        path = build_artifact(
            args.output,
            fixture_id=args.fixture,
            transport=args.transport,
            seed=args.seed,
            timeout=args.timeout,
        )
        artifact = load_artifact(path)
        write_reports(
            artifact,
            source_path=path,
            junit_path=args.junit,
            sarif_path=args.sarif,
            html_path=args.html,
            environment=os.environ,
        )
    except (
        ValueError,
        OSError,
        ReportError,
        ExecutionProtocolError,
        StdioError,
        HTTPTransportError,
        TimeoutError,
        ReplayInfrastructureError,
        ReplayMismatch,
        NoFailureFound,
    ) as exc:
        print(f"mcp-statecheck: {_safe_message(exc)}", file=sys.stderr)
        return 2
    print(
        f"{label} fixture reproduced: {artifact['failure']['kind']}; "
        f"{len(artifact['failure']['minimized_reproducer'])} "
        f"{'action' if len(artifact['failure']['minimized_reproducer']) == 1 else 'actions'}; "
        f"replay 10/10; wrote {path}"
    )
    return 1


def action_main() -> int:
    """Validate the composite Action boundary before dispatching the CLI."""

    raw = os.environ.get("MCP_STATECHECK_ARGUMENTS")
    try:
        arguments = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        print("arguments must be valid JSON", file=sys.stderr)
        return 2
    if not isinstance(arguments, list) or not all(
        isinstance(argument, str) for argument in arguments
    ):
        print("arguments must be a JSON array of strings", file=sys.stderr)
        return 2
    return main(arguments)


if __name__ == "__main__":
    raise SystemExit(main())

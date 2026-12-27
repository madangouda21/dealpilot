"""Local DealPilot dashboard and AWS Partner Central Agent MCP client."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from readiness import DEMO_OPPORTUNITIES, analyze_opportunity


ROOT = Path(__file__).resolve().parent
MCP_ENDPOINT = "https://partnercentral-agents-mcp.us-east-1.api.aws/mcp"
AWS_REGION = "us-east-1"
AWS_SERVICE = "partnercentral-agents-mcp"
CLIENT_VERSION = "0.1.0"
MAX_BODY_BYTES = 64 * 1024


class IntegrationError(Exception):
    """A safe-to-display MCP or AWS credential error."""


def _aws_credentials() -> dict[str, str]:
    access_key = os.environ.get("AWS_ACCESS_KEY_ID")
    secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY")
    if access_key or secret_key:
        if not access_key or not secret_key:
            raise IntegrationError(
                "Set both AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY."
            )
        return {
            "access_key": access_key,
            "secret_key": secret_key,
            "session_token": os.environ.get("AWS_SESSION_TOKEN", ""),
        }

    command = ["aws", "configure", "export-credentials", "--format", "process"]
    profile = os.environ.get("AWS_PROFILE")
    if profile:
        command.extend(["--profile", profile])
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except FileNotFoundError as exc:
        raise IntegrationError(
            "AWS credentials were not found. Configure AWS CLI v2 or set AWS "
            "credential environment variables."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise IntegrationError("Timed out while resolving AWS credentials.") from exc
    if result.returncode:
        detail = result.stderr.strip() or "AWS CLI could not resolve credentials."
        raise IntegrationError(detail)
    try:
        exported = json.loads(result.stdout)
        return {
            "access_key": exported["AccessKeyId"],
            "secret_key": exported["SecretAccessKey"],
            "session_token": exported.get("SessionToken", ""),
        }
    except (KeyError, json.JSONDecodeError) as exc:
        raise IntegrationError(
            "AWS CLI returned credentials in an unexpected format."
        ) from exc


def _sign_headers(
    body: bytes, credentials: dict[str, str], now: time.struct_time | None = None
) -> dict[str, str]:
    """Create AWS Signature Version 4 headers for a POST to the fixed MCP endpoint."""
    now = now or time.gmtime()
    amz_date = time.strftime("%Y%m%dT%H%M%SZ", now)
    date_stamp = time.strftime("%Y%m%d", now)
    parsed = urllib.parse.urlsplit(MCP_ENDPOINT)
    payload_hash = hashlib.sha256(body).hexdigest()

    headers = {
        "content-type": "application/json",
        "host": parsed.netloc,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "x-amz-user-agent": f"DealPilot/{CLIENT_VERSION}",
    }
    token = credentials.get("session_token")
    if token:
        headers["x-amz-security-token"] = token
    signed_names = ";".join(sorted(headers))
    canonical_headers = "".join(f"{key}:{headers[key].strip()}\n" for key in sorted(headers))
    canonical_request = "\n".join(
        [
            "POST",
            parsed.path or "/",
            parsed.query,
            canonical_headers,
            signed_names,
            payload_hash,
        ]
    )
    scope = f"{date_stamp}/{AWS_REGION}/{AWS_SERVICE}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _signing_key(credentials["secret_key"], date_stamp)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={credentials['access_key']}/{scope}, "
        f"SignedHeaders={signed_names}, Signature={signature}"
    )
    headers["accept"] = "application/json, text/event-stream"
    return headers


def _signing_key(secret_key: str, date_stamp: str) -> bytes:
    key_date = hmac.new(
        ("AWS4" + secret_key).encode("utf-8"), date_stamp.encode("utf-8"), hashlib.sha256
    ).digest()
    key_region = hmac.new(key_date, AWS_REGION.encode("utf-8"), hashlib.sha256).digest()
    key_service = hmac.new(key_region, AWS_SERVICE.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(key_service, b"aws4_request", hashlib.sha256).digest()


class PartnerCentralMCP:
    """Small Streamable HTTP MCP client for Partner Central's Agent server."""

    def __init__(self) -> None:
        self.credentials = _aws_credentials()
        self.session_id: str | None = None
        self.request_id = 0
        initialize = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "dealpilot", "version": CLIENT_VERSION},
                },
            }
        )
        if isinstance(initialize, dict) and initialize.get("error"):
            raise IntegrationError(_mcp_error(initialize["error"]))
        self._post(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            allow_empty=True,
        )

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    def _post(self, payload: dict[str, Any], allow_empty: bool = False) -> Any:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = _sign_headers(body, self.credentials)
        headers["accept"] = "application/json, text/event-stream"
        if self.session_id:
            headers["MCP-Session-Id"] = self.session_id
            headers["MCP-Protocol-Version"] = "2025-03-26"
        request = urllib.request.Request(MCP_ENDPOINT, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                self.session_id = response.headers.get("MCP-Session-Id", self.session_id)
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise IntegrationError(
                f"Partner Central MCP returned HTTP {exc.code}: {detail[:1200]}"
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise IntegrationError(f"Could not reach Partner Central MCP: {exc}") from exc

        if not raw.strip():
            if allow_empty:
                return None
            raise IntegrationError("Partner Central MCP returned an empty response.")
        parsed = _parse_mcp_response(raw)
        if parsed is None and allow_empty:
            return None
        return parsed

    def list_tools(self) -> list[dict[str, Any]]:
        response = self._post(
            {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list", "params": {}}
        )
        if response.get("error"):
            raise IntegrationError(_mcp_error(response["error"]))
        tools = response.get("result", {}).get("tools", [])
        if not isinstance(tools, list):
            raise IntegrationError("Partner Central MCP returned an invalid tools list.")
        return tools

    def send_message(
        self, message: str, catalog: str, partner_session_id: str | None = None
    ) -> dict[str, Any]:
        tools = self.list_tools()
        tool = next((item for item in tools if item.get("name") == "sendMessage"), None)
        if tool is None:
            raise IntegrationError(
                "The MCP server did not advertise sendMessage. Check the configured "
                "Partner Central Agent MCP endpoint and account access."
            )
        schema = tool.get("inputSchema", {})
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        arguments: dict[str, Any] = {
            "content": [{"type": "text", "text": message}],
        }
        if "catalog" in properties or "catalog" in required:
            arguments["catalog"] = catalog
        if partner_session_id and ("sessionId" in properties or "sessionId" in required):
            arguments["sessionId"] = partner_session_id
        missing = [name for name in required if name not in arguments]
        if missing:
            raise IntegrationError(
                "The sendMessage tool requires unsupported input fields: "
                + ", ".join(missing)
            )
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {"name": "sendMessage", "arguments": arguments},
            }
        )
        if response.get("error"):
            raise IntegrationError(_mcp_error(response["error"]))
        result = response.get("result", {})
        return {
            "text": _tool_result_text(result),
            "sessionId": _find_session_id(result),
            "isError": bool(result.get("isError")),
            "result": result,
        }


def _parse_mcp_response(raw: str) -> dict[str, Any] | None:
    content = raw.strip()
    if content.startswith("data:") or "\ndata:" in content:
        events = []
        for line in content.splitlines():
            if line.startswith("data:"):
                data = line[5:].strip()
                if data and data != "[DONE]":
                    try:
                        events.append(json.loads(data))
                    except json.JSONDecodeError:
                        continue
        return events[-1] if events else None
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise IntegrationError("Partner Central MCP returned an unrecognized response.") from exc
    if not isinstance(parsed, dict):
        raise IntegrationError("Partner Central MCP returned an invalid JSON-RPC response.")
    return parsed


def _mcp_error(error: Any) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error)


def _tool_result_text(result: dict[str, Any]) -> str:
    pieces = []
    for block in result.get("content", []):
        if isinstance(block, dict) and block.get("type") == "text":
            pieces.append(str(block.get("text", "")))
    if not pieces and result.get("structuredContent") is not None:
        return json.dumps(result["structuredContent"], ensure_ascii=False, indent=2)
    return "\n\n".join(piece for piece in pieces if piece) or "The Agent returned no text."


def _find_session_id(value: Any) -> str | None:
    if isinstance(value, dict):
        candidate = value.get("sessionId")
        if isinstance(candidate, str):
            return candidate
        for child in value.values():
            found = _find_session_id(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_session_id(child)
            if found:
                return found
    elif isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            return _find_session_id(json.loads(value))
        except json.JSONDecodeError:
            return None
    return None


class DealPilotHandler(BaseHTTPRequestHandler):
    server_version = "DealPilot/0.1.0"

    def do_GET(self) -> None:
        route = urllib.parse.urlsplit(self.path).path
        if route == "/":
            self._static("index.html", "text/html; charset=utf-8")
        elif route == "/app.js":
            self._static("app.js", "text/javascript; charset=utf-8")
        elif route == "/styles.css":
            self._static("styles.css", "text/css; charset=utf-8")
        elif route == "/api/opportunities":
            self._json(
                200,
                [
                    {**item, "analysis": analyze_opportunity(item)}
                    for item in DEMO_OPPORTUNITIES
                ],
            )
        elif route == "/api/health":
            self._json(
                200,
                {
                    "status": "ok",
                    "liveMode": bool(
                        os.environ.get("AWS_ACCESS_KEY_ID")
                        or os.environ.get("AWS_PROFILE")
                    ),
                    "endpoint": MCP_ENDPOINT,
                },
            )
        else:
            self._json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        try:
            payload = self._read_json()
            route = urllib.parse.urlsplit(self.path).path
            if route == "/api/analyze":
                opportunity = payload.get("opportunity")
                if not isinstance(opportunity, dict):
                    self._json(400, {"error": "Provide an opportunity object."})
                    return
                self._json(200, analyze_opportunity(opportunity))
            elif route == "/api/live":
                message = payload.get("message")
                catalog = payload.get("catalog", "Sandbox")
                session_id = payload.get("sessionId")
                if not isinstance(message, str) or not message.strip():
                    self._json(400, {"error": "Enter a message for the Partner Central Agent."})
                    return
                if len(message) > 12000:
                    self._json(400, {"error": "Message must be 12,000 characters or fewer."})
                    return
                if catalog not in ("Sandbox", "AWS"):
                    self._json(400, {"error": "Catalog must be Sandbox or AWS."})
                    return
                client = PartnerCentralMCP()
                result = client.send_message(message.strip(), catalog, session_id)
                self._json(200, result)
            else:
                self._json(404, {"error": "Not found."})
        except (ValueError, UnicodeDecodeError) as exc:
            self._json(400, {"error": str(exc)})
        except IntegrationError as exc:
            self._json(502, {"error": str(exc)})

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid Content-Length.") from exc
        if length < 1 or length > MAX_BODY_BYTES:
            raise ValueError(f"Request body must be between 1 and {MAX_BODY_BYTES} bytes.")
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as exc:
            raise ValueError("Request body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def _static(self, filename: str, content_type: str) -> None:
        path = ROOT / "static" / filename
        try:
            content = path.read_bytes()
        except OSError:
            self._json(500, {"error": "Dashboard assets are missing."})
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _json(self, status: int, value: Any) -> None:
        content = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Avoid logging request bodies or credentials; default access logs only paths/status.
        super().log_message(fmt, *args)


def main() -> None:
    host = os.environ.get("DEALPILOT_HOST", "127.0.0.1")
    port = int(os.environ.get("DEALPILOT_PORT", "8080"))
    server = ThreadingHTTPServer((host, port), DealPilotHandler)
    print(f"DealPilot running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping DealPilot.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

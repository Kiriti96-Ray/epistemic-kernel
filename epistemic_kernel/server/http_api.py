"""Stdlib threaded HTTP observability & REST gateway for epistemic-kernel."""

from __future__ import annotations

import hmac
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from ..core.types import Confidentiality, EpistemicError, GatePolicy, Integrity, PolicyMode
from ..engine.sharded import ShardedKernelEngine

_MAX_BODY_BYTES = 1024 * 1024  # 1 MiB request cap against memory exhaustion


def create_http_server(
    engine: ShardedKernelEngine,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    auth_token: Optional[str] = None,
) -> ThreadingHTTPServer:
    """Create a localhost-safe ThreadingHTTPServer exposing kernel REST & /metrics."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def _authorized(self) -> bool:
            if not auth_token:
                return True
            hdr = self.headers.get("Authorization", "")
            expected = f"Bearer {auth_token}"
            return hmac.compare_digest(hdr, expected)

        def _send_json(self, code: int, payload: Dict[str, object]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> Tuple[Optional[Dict[str, object]], Optional[str]]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return None, "Invalid Content-Length header"
            if length < 0 or length > _MAX_BODY_BYTES:
                return None, "Request body exceeds 1 MiB limit"
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                return None, f"Invalid JSON: {exc}"
            if not isinstance(data, dict):
                return None, "Expected JSON object"
            return data, None

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/healthz":
                self._send_json(200, {"status": "ok", "shards": engine.num_shards})
                return
            if not self._authorized():
                self._send_json(401, {"error": "unauthorized"})
                return
            if parsed.path == "/metrics":
                text = engine.metrics.prometheus_text().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(text)))
                self.end_headers()
                self.wfile.write(text)
                return
            if parsed.path == "/v1/stats":
                self._send_json(200, engine.stats())
                return
            if parsed.path == "/v1/graph":
                qs = parse_qs(parsed.query)
                tenant = qs.get("tenant", ["default"])[0]
                self._send_json(200, engine.export_graph(tenant=tenant))
                return
            if parsed.path == "/v1/node":
                qs = parse_qs(parsed.query)
                tenant = qs.get("tenant", ["default"])[0]
                key = qs.get("key", [""])[0]
                if not key:
                    self._send_json(400, {"error": "missing key parameter"})
                    return
                try:
                    self._send_json(200, engine.node_info(key, tenant=tenant))
                except EpistemicError as exc:
                    self._send_json(404, {"error": str(exc)})
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._authorized():
                self._send_json(401, {"error": "unauthorized"})
                return
            data, err = self._read_json()
            if err is not None or data is None:
                self._send_json(400, {"error": err or "invalid body"})
                return
            parsed = urlparse(self.path)
            tenant = str(data.get("tenant", "default"))
            try:
                if parsed.path == "/v1/assume":
                    engine.assume(
                        str(data["key"]),
                        tenant=tenant,
                        integrity=Integrity[str(data.get("integrity", "TOOL_OUTPUT"))],
                        confidentiality=Confidentiality[str(data.get("confidentiality", "PUBLIC"))],
                        confidence=float(data.get("confidence", 1.0)),  # type: ignore[arg-type]
                        cost=float(data.get("cost", 1.0)),  # type: ignore[arg-type]
                        source=str(data.get("source", "http")),
                    )
                    self._send_json(200, {"ok": True, "key": data["key"]})
                elif parsed.path == "/v1/derive":
                    engine.derive(
                        str(data["head"]),
                        list(data["antecedents"]),  # type: ignore[arg-type]
                        tenant=tenant,
                        rule_name=str(data.get("rule_name", "")),
                        is_plan=bool(data.get("is_plan", False)),
                    )
                    self._send_json(200, {"ok": True, "head": data["head"]})
                elif parsed.path == "/v1/retract":
                    cut = engine.retract_many(list(data["keys"]), tenant=tenant)  # type: ignore[arg-type]
                    self._send_json(
                        200,
                        {
                            "newly_out_nodes": list(cut.newly_out_nodes),
                            "affected_plan_nodes": list(cut.affected_plan_nodes),
                            "preserved_plan_nodes": list(cut.preserved_plan_nodes),
                            "epoch": cut.epoch,
                        },
                    )
                elif parsed.path == "/v1/gate":
                    policy = GatePolicy(
                        policy_id=str(data.get("policy_id", "http_gate")),
                        min_integrity=Integrity[str(data.get("min_integrity", "VERIFIED_TOOL"))],
                        max_confidentiality=Confidentiality[str(data.get("max_confidentiality", "INTERNAL"))],
                        mode=PolicyMode(str(data.get("mode", "witness_clear"))),
                    )
                    verdict = engine.check_gate(str(data["node_key"]), policy, tenant=tenant)
                    self._send_json(
                        200,
                        {
                            "allowed": verdict.allowed,
                            "decision": verdict.decision.value,
                            "witness_keys": list(verdict.witness_keys),
                            "cache_hit": verdict.cache_hit,
                            "reason": verdict.reason,
                        },
                    )
                else:
                    self._send_json(404, {"error": "not found"})
            except (KeyError, ValueError, EpistemicError) as exc:
                self._send_json(400, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), Handler)

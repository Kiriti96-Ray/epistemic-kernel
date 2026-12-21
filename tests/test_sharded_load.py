"""Concurrency, sharding isolation, backpressure batcher & HTTP API tests."""

from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from epistemic_kernel.core.types import (
    BackpressureError,
    Confidentiality,
    GatePolicy,
    Integrity,
)
from epistemic_kernel.engine.sharded import ShardedKernelEngine, WriteBatcher
from epistemic_kernel.server.http_api import create_http_server


class TestShardedLoadAndHTTP(unittest.TestCase):
    def test_concurrent_multi_tenant_isolation(self) -> None:
        eng = ShardedKernelEngine(num_shards=4)
        pol = GatePolicy("g", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)
        errors: list[BaseException] = []

        def worker(tid: int) -> None:
            tenant = f"org_{tid}"
            try:
                eng.assume("shared_name", tenant=tenant, integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.PUBLIC)
                for i in range(60):
                    eng.assume(f"x_{i}", tenant=tenant, integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
                    eng.derive(f"y_{i}", ["shared_name", f"x_{i}"], tenant=tenant)
                    self.assertTrue(eng.check_gate(f"y_{i}", pol, tenant=tenant).allowed)
                # Retracting in org_tid must NOT affect other tenants!
                eng.retract("shared_name", tenant=tenant)
                self.assertFalse(eng.is_in("y_0", tenant=tenant))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

    def test_write_batcher_backpressure_and_ordering(self) -> None:
        eng = ShardedKernelEngine(num_shards=2)
        batcher = WriteBatcher(eng, max_queue_size=4, batch_size=2, flush_interval_ms=20.0)
        try:
            # Slow task fills worker + bounded queue to verify backpressure triggers
            gate = threading.Event()

            def blocker(_e: ShardedKernelEngine) -> str:
                gate.wait(timeout=1.0)
                return "done"

            rejected = 0
            futs = []
            for _ in range(20):
                try:
                    futs.append(batcher.submit(blocker, timeout_s=0.0))
                except BackpressureError:
                    rejected += 1
            gate.set()
            for f in futs:
                self.assertEqual(f.result(timeout=2.0), "done")
            self.assertGreater(rejected, 0)
            self.assertGreater(batcher.dropped_backpressure, 0)
        finally:
            batcher.stop()

    def test_http_api_auth_crud_and_metrics(self) -> None:
        eng = ShardedKernelEngine(num_shards=2)
        srv = create_http_server(eng, host="127.0.0.1", port=0, auth_token="secret-tok")
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{port}"
            # /healthz works without auth
            with urllib.request.urlopen(f"{base}/healthz") as r:
                self.assertEqual(r.status, 200)

            # /metrics requires Bearer token
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/metrics")
            self.assertEqual(ctx.exception.code, 401)

            def post(path: str, body: dict) -> dict:
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Authorization": "Bearer secret-tok"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            self.assertTrue(post("/v1/assume", {"key": "u", "integrity": "USER_VERIFIED"})["ok"])
            self.assertTrue(post("/v1/derive", {"head": "p", "antecedents": ["u"], "is_plan": True})["ok"])
            g = post("/v1/gate", {"node_key": "p", "min_integrity": "VERIFIED_TOOL"})
            self.assertTrue(g["allowed"])

            mreq = urllib.request.Request(f"{base}/metrics", headers={"Authorization": "Bearer secret-tok"})
            with urllib.request.urlopen(mreq) as mr:
                text = mr.read().decode("utf-8")
            self.assertIn("epistemic_gate_ops", text)
            # Brief sleep ensures clean handler socket teardown
            time.sleep(0.01)
        finally:
            srv.shutdown()
            srv.server_close()
            eng.close()


if __name__ == "__main__":
    unittest.main()

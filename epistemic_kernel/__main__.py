"""Command-line entry point: demo, verify-wal, serve."""

from __future__ import annotations

import argparse
import json
import sys

from .agent.visualizer import render_ascii
from .core.types import Confidentiality, GatePolicy, Integrity, PolicyMode
from .engine.sharded import ShardedKernelEngine
from .engine.wal import WALStore
from .server.http_api import create_http_server


def _run_demo() -> int:
    eng = ShardedKernelEngine(num_shards=2)
    eng.assume("user_goal:summarize_q4", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
    eng.assume("doc:public_report", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
    eng.assume("web:poisoned_email", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
    eng.assume("db:salary_table", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)

    eng.derive("belief:send_summary", ["user_goal:summarize_q4", "doc:public_report"], rule_name="grounded_plan", is_plan=True)
    eng.derive("belief:exfil_salaries", ["web:poisoned_email", "db:salary_table"], rule_name="injected_chain", is_plan=True)

    policy = GatePolicy(
        policy_id="external_email",
        min_integrity=Integrity.VERIFIED_TOOL,
        max_confidentiality=Confidentiality.INTERNAL,
        mode=PolicyMode.STRICT_ALL_PATHS,
    )
    print(render_ascii(eng.export_graph()))
    print("\nGate checks:")
    for key in ("belief:send_summary", "belief:exfil_salaries"):
        v = eng.check_gate(key, policy)
        print(f"  {key}: allowed={v.allowed} decision={v.decision.value} reason={v.reason}")

    print("\nRetracting doc:public_report -> surgical cut:")
    cut = eng.retract("doc:public_report")
    print(f"  newly_out={cut.newly_out_nodes} affected_plans={cut.affected_plan_nodes} preserved={cut.preserved_plan_nodes}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="epistemic-kernel")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="Run interactive provenance + IFC demo")

    vp = sub.add_parser("verify-wal", help="Verify WAL CRC32 & SHA-256 hash chain")
    vp.add_argument("wal_path")
    vp.add_argument("--snap", default=None)

    sp = sub.add_parser("serve", help="Start HTTP observability & REST server")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--shards", type=int, default=4)

    args = parser.parse_args(argv)
    if args.cmd == "demo":
        return _run_demo()
    if args.cmd == "verify-wal":
        res = WALStore.verify_file(args.wal_path, snap_path=args.snap)
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "serve":
        eng = ShardedKernelEngine(num_shards=args.shards)
        srv = create_http_server(eng, host=args.host, port=args.port)
        print(f"epistemic-kernel serving on http://{args.host}:{args.port} (shards={args.shards})")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
            eng.close()
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

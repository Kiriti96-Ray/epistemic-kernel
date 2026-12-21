"""Example 3: Multi-tenant sharded gateway with backpressure WriteBatcher & durable WAL."""

import tempfile

from epistemic_kernel import (
    Confidentiality,
    DurabilityMode,
    GatePolicy,
    Integrity,
    ShardedKernelEngine,
    WriteBatcher,
)

with tempfile.TemporaryDirectory() as tmpdir:
    eng = ShardedKernelEngine(
        num_shards=4,
        durability=DurabilityMode.GROUP_COMMIT,
        wal_dir=tmpdir,
        group_commit_size=32,
    )
    batcher = WriteBatcher(eng, max_queue_size=256, batch_size=32)
    futs = [
        batcher.submit(
            lambda e, t=i: e.assume(
                "user:ok",
                tenant=f"org_{t}",
                integrity=Integrity.USER_VERIFIED,
                confidentiality=Confidentiality.INTERNAL,
            )
        )
        for i in range(16)
    ]
    for f in futs:
        f.result(timeout=5.0)

    policy = GatePolicy("export", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)
    allowed = sum(1 for i in range(16) if eng.check_gate("user:ok", policy, tenant=f"org_{i}").allowed)
    print(f"Durable multi-tenant writes: {allowed}/16 allowed, batches={batcher.batches_processed}")
    batcher.stop()
    eng.compact_all()
    eng.close()

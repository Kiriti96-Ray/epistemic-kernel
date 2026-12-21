"""Tests for EarlyCutoffCache and CRC32/SHA-256 WAL durability & crash recovery."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from epistemic_kernel.core.types import (
    Confidentiality,
    DurabilityMode,
    GatePolicy,
    Integrity,
    IntegrityViolationError,
)
from epistemic_kernel.engine.cache import EarlyCutoffCache
from epistemic_kernel.engine.sharded import ShardedKernelEngine
from epistemic_kernel.engine.wal import WALStore


class TestCacheAndWAL(unittest.TestCase):
    def test_early_cutoff_cache_ignores_unrelated_retraction(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("a", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.assume("unrelated", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.derive("b", ["a"])
        pol = GatePolicy("p", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)

        v1 = eng.check_gate("b", pol)
        self.assertFalse(v1.cache_hit)
        eng.retract("unrelated")
        v2 = eng.check_gate("b", pol)
        self.assertTrue(v2.cache_hit)
        self.assertTrue(v2.allowed)

        # Retracting a MUST invalidate cache!
        eng.retract("a")
        v3 = eng.check_gate("b", pol)
        self.assertFalse(v3.cache_hit)
        self.assertFalse(v3.allowed)

    def test_cache_invalidated_on_integrity_downgrade_and_derive(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("src", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.derive("b", ["src"])
        pol = GatePolicy("p", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)
        self.assertTrue(eng.check_gate("b", pol).allowed)

        # Downgrade existing assumption metadata
        eng.assume("src", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
        v = eng.check_gate("b", pol)
        self.assertFalse(v.cache_hit)
        self.assertFalse(v.allowed)

        # Adding a verified backup path invalidates DENY cache for b
        eng.assume("backup", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.PUBLIC)
        eng.derive("b", ["backup"])
        v2 = eng.check_gate("b", pol)
        self.assertFalse(v2.cache_hit)
        self.assertTrue(v2.allowed)

    def test_lru_eviction(self) -> None:
        cache: EarlyCutoffCache[str] = EarlyCutoffCache(max_size=2)
        cache.put("k1", "v1", node_key="n1", dep_mask=1, current_live_mask=1, current_nogood_epoch=0)
        cache.put("k2", "v2", node_key="n2", dep_mask=2, current_live_mask=3, current_nogood_epoch=0)
        # Access k1 so k2 is LRU
        self.assertEqual(cache.get("k1", current_live_mask=3, current_nogood_epoch=0), (True, "v1"))
        cache.put("k3", "v3", node_key="n3", dep_mask=4, current_live_mask=7, current_nogood_epoch=0)
        self.assertEqual(cache.get("k2", current_live_mask=7, current_nogood_epoch=0), (False, None))
        self.assertEqual(cache.evictions, 1)

    def test_wal_recovery_compaction_and_tamper_detection(self) -> None:
        tmpdir = tempfile.mkdtemp(prefix="ek_test_wal_")
        try:
            eng = ShardedKernelEngine(num_shards=1, durability=DurabilityMode.GROUP_COMMIT, wal_dir=tmpdir)
            eng.assume("u", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
            eng.assume("v", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
            eng.derive("plan:x", ["u", "v"], is_plan=True)
            eng.retract("v")
            eng.flush_all()
            eng.close()

            # Restart and recover directly from WAL
            eng2 = ShardedKernelEngine(num_shards=1, durability=DurabilityMode.GROUP_COMMIT, wal_dir=tmpdir)
            self.assertTrue(eng2.is_in("u"))
            self.assertFalse(eng2.is_in("plan:x"))
            eng2.reassert("v")
            self.assertTrue(eng2.is_in("plan:x"))
            # Compact into snapshot and add post-compaction record
            snaps = eng2.compact_all()
            self.assertEqual(len(snaps), 1)
            eng2.assume("post", integrity=Integrity.VERIFIED_TOOL)
            eng2.close()

            # Recover from snapshot + post-compaction WAL tail
            eng3 = ShardedKernelEngine(num_shards=1, durability=DurabilityMode.GROUP_COMMIT, wal_dir=tmpdir)
            self.assertTrue(eng3.is_in("plan:x"))
            self.assertTrue(eng3.is_in("post"))
            eng3.close()

            # Verify offline checker passes
            wal_file = str(Path(tmpdir) / "shard_0.wal")
            snap_file = str(Path(tmpdir) / "shard_0.snap")
            report = WALStore.verify_file(wal_file, snap_path=snap_file)
            self.assertTrue(report["ok"])

            # Simulate crash partial tail bytes -> safely skipped on recovery
            with open(wal_file, "ab") as fh:
                fh.write(b"\x00\x00\x00\x10badtail")
            wal = WALStore(directory=tmpdir, name="shard_0", durability=DurabilityMode.GROUP_COMMIT)
            _, _, skipped = wal.recover(allow_truncated_tail=True, verify_chain=True)
            self.assertGreater(skipped, 0)
            wal.close()

            # Flip a byte inside a valid frame body -> CRC32 MUST reject!
            raw = bytearray(Path(wal_file).read_bytes())
            self.assertGreater(len(raw), 12)
            raw[-1] ^= 0xFF
            Path(wal_file).write_bytes(bytes(raw))
            with self.assertRaises(IntegrityViolationError):
                WALStore.verify_file(wal_file, snap_path=snap_file)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

"""CRC32-framed, SHA-256 hash-chained Write-Ahead Log (WAL) with snapshot compaction.

On-disk binary frame format:
  [length: uint32 BE][crc32: uint32 BE][payload_utf8: length bytes]

Every payload is compact canonical JSON containing:
  {"seq": int, "ts": int, "prev": hex64, "hash": hex64, "op": str, "data": {...}}

Properties:
  1. Per-frame CRC32 detects bit flips or truncated tail writes after crashes.
  2. SHA-256 hash chain makes historical belief mutations tamper-evident.
  3. Group-commit buffering amortizes fsync() latency across concurrent bursts.
  4. Atomic snapshot compaction (write tmp -> fsync -> os.replace) bounds WAL size.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import threading
import time
import zlib
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from ..core.types import DurabilityMode, IntegrityViolationError

_FRAME_HEADER = struct.Struct(">II")
_GENESIS_HASH = "0" * 64


def _canonical_json(obj: Dict[str, object]) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _record_hash(seq: int, ts_ns: int, prev_hash: str, op: str, data: Dict[str, object]) -> str:
    body = _canonical_json(
        {"seq": seq, "ts": ts_ns, "prev": prev_hash, "op": op, "data": data}
    )
    return hashlib.sha256(body).hexdigest()


class WALStore:
    """Durable, tamper-evident WAL with atomic snapshot compaction."""

    def __init__(
        self,
        directory: Optional[str] = None,
        *,
        name: str = "shard_0",
        durability: DurabilityMode = DurabilityMode.MEMORY_ONLY,
        group_commit_size: int = 64,
        group_commit_interval_ms: float = 5.0,
    ) -> None:
        self.durability = durability
        self.group_commit_size = max(1, group_commit_size)
        self.group_commit_interval_s = max(0.0005, group_commit_interval_ms / 1000.0)
        self._lock = threading.Lock()
        self.seq = 0
        self.head_hash = _GENESIS_HASH
        self.bytes_written = 0
        self.fsync_count = 0
        self.pending_frames = 0
        self._last_flush_ns = time.monotonic_ns()
        self._fh = None
        self.wal_path: Optional[Path] = None
        self.snap_path: Optional[Path] = None

        if durability != DurabilityMode.MEMORY_ONLY:
            if not directory:
                raise ValueError("directory is required for persistent WAL durability modes")
            base = Path(directory)
            base.mkdir(parents=True, exist_ok=True)
            self.wal_path = base / f"{name}.wal"
            self.snap_path = base / f"{name}.snap"
            self._open_wal()

    def _open_wal(self) -> None:
        assert self.wal_path is not None
        self._fh = open(self.wal_path, "ab+")
        self._fh.seek(0, os.SEEK_END)

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                self._flush_locked(force_fsync=True)
                self._fh.close()
                self._fh = None

    def append_record(self, op: str, data: Dict[str, object]) -> Tuple[int, str]:
        """Append a hash-chained mutation record with CRC32 framing."""
        with self._lock:
            prev_hash = self.head_hash
            self.seq += 1
            seq = self.seq
            ts_ns = time.time_ns()
            rec_hash = _record_hash(seq, ts_ns, prev_hash, op, data)
            self.head_hash = rec_hash
            if self.durability == DurabilityMode.MEMORY_ONLY or self._fh is None:
                return seq, rec_hash

            payload = _canonical_json(
                {
                    "seq": seq,
                    "ts": ts_ns,
                    "prev": prev_hash,
                    "hash": rec_hash,
                    "op": op,
                    "data": data,
                }
            )
            crc = zlib.crc32(payload) & 0xFFFFFFFF
            frame = _FRAME_HEADER.pack(len(payload), crc) + payload
            self._fh.write(frame)
            self.bytes_written += len(frame)
            self.pending_frames += 1

            now_ns = time.monotonic_ns()
            should_sync = (
                self.durability == DurabilityMode.SYNC_EVERY_WRITE
                or self.pending_frames >= self.group_commit_size
                or (now_ns - self._last_flush_ns) >= int(self.group_commit_interval_s * 1_000_000_000)
            )
            if should_sync:
                self._flush_locked(force_fsync=True)
            return seq, rec_hash

    def flush(self) -> None:
        with self._lock:
            self._flush_locked(force_fsync=True)

    def _flush_locked(self, *, force_fsync: bool = True) -> None:
        if self._fh is None:
            return
        self._fh.flush()
        if force_fsync and self.pending_frames > 0:
            os.fsync(self._fh.fileno())
            self.fsync_count += 1
            self.pending_frames = 0
            self._last_flush_ns = time.monotonic_ns()

    def compact(self, snapshot: Dict[str, object]) -> Optional[Path]:
        """Atomically persist compacted snapshot and truncate WAL."""
        if self.durability == DurabilityMode.MEMORY_ONLY or self.snap_path is None or self.wal_path is None:
            return None
        with self._lock:
            self._flush_locked(force_fsync=True)
            envelope = {
                "seq": self.seq,
                "head_hash": self.head_hash,
                "ts": time.time_ns(),
                "snapshot": snapshot,
            }
            payload = _canonical_json(envelope)
            crc = zlib.crc32(payload) & 0xFFFFFFFF
            frame = _FRAME_HEADER.pack(len(payload), crc) + payload
            tmp_snap = self.snap_path.with_suffix(".snap.tmp")
            with open(tmp_snap, "wb") as sf:
                sf.write(frame)
                sf.flush()
                os.fsync(sf.fileno())
            os.replace(tmp_snap, self.snap_path)
            self.fsync_count += 1

            # Truncate WAL cleanly after snapshot commit
            if self._fh is not None:
                self._fh.close()
            with open(self.wal_path, "wb") as wf:
                wf.flush()
                os.fsync(wf.fileno())
            self._open_wal()
            self.pending_frames = 0
            self.bytes_written = 0
            return self.snap_path

    def recover(
        self,
        *,
        allow_truncated_tail: bool = True,
        verify_chain: bool = True,
    ) -> Tuple[Optional[Dict[str, object]], List[Dict[str, object]], int]:
        """Load snapshot (if any) + replay WAL frames with CRC32 & SHA-256 verification.

        Returns (snapshot_or_none, wal_records, truncated_tail_bytes_skipped).
        """
        if self.durability == DurabilityMode.MEMORY_ONLY:
            return None, [], 0
        with self._lock:
            snapshot: Optional[Dict[str, object]] = None
            base_seq = 0
            expected_prev = _GENESIS_HASH

            if self.snap_path is not None and self.snap_path.exists():
                raw = self.snap_path.read_bytes()
                if len(raw) < _FRAME_HEADER.size:
                    raise IntegrityViolationError("Corrupt snapshot: truncated header")
                length, crc = _FRAME_HEADER.unpack_from(raw, 0)
                if len(raw) != _FRAME_HEADER.size + length:
                    raise IntegrityViolationError("Corrupt snapshot: length mismatch")
                payload = raw[_FRAME_HEADER.size :]
                if (zlib.crc32(payload) & 0xFFFFFFFF) != crc:
                    raise IntegrityViolationError("Corrupt snapshot: CRC32 mismatch")
                env = json.loads(payload.decode("utf-8"))
                snapshot = env["snapshot"]
                base_seq = int(env["seq"])
                expected_prev = str(env["head_hash"])

            records: List[Dict[str, object]] = []
            skipped_tail = 0
            if self.wal_path is not None and self.wal_path.exists():
                data = self.wal_path.read_bytes()
                offset = 0
                total = len(data)
                while offset < total:
                    if total - offset < _FRAME_HEADER.size:
                        if allow_truncated_tail:
                            skipped_tail = total - offset
                            break
                        raise IntegrityViolationError("Truncated WAL frame header")
                    length, crc = _FRAME_HEADER.unpack_from(data, offset)
                    end = offset + _FRAME_HEADER.size + length
                    if end > total:
                        if allow_truncated_tail:
                            skipped_tail = total - offset
                            break
                        raise IntegrityViolationError("Truncated WAL frame body")
                    payload = data[offset + _FRAME_HEADER.size : end]
                    if (zlib.crc32(payload) & 0xFFFFFFFF) != crc:
                        raise IntegrityViolationError(
                            f"WAL CRC32 mismatch at byte offset {offset}"
                        )
                    rec = json.loads(payload.decode("utf-8"))
                    if verify_chain:
                        if rec["prev"] != expected_prev:
                            raise IntegrityViolationError(
                                f"WAL hash chain broken at seq={rec['seq']}"
                            )
                        recomputed = _record_hash(
                            int(rec["seq"]),
                            int(rec["ts"]),
                            str(rec["prev"]),
                            str(rec["op"]),
                            rec["data"],
                        )
                        if recomputed != rec["hash"]:
                            raise IntegrityViolationError(
                                f"WAL record hash tampered at seq={rec['seq']}"
                            )
                    base_seq = int(rec["seq"])
                    expected_prev = str(rec["hash"])
                    records.append(rec)
                    offset = end

                # If a partial trailing frame was skipped, truncate WAL to valid boundary
                if skipped_tail > 0:
                    if self._fh is not None:
                        self._fh.close()
                    with open(self.wal_path, "wb") as wf:
                        wf.write(data[: total - skipped_tail])
                        wf.flush()
                        os.fsync(wf.fileno())
                    self._open_wal()

            self.seq = base_seq
            self.head_hash = expected_prev
            return snapshot, records, skipped_tail

    @classmethod
    def verify_file(cls, wal_path: str, snap_path: Optional[str] = None) -> Dict[str, object]:
        """Offline verification tool for WAL/snapshot integrity."""
        p = Path(wal_path)
        tmp = cls(
            directory=str(p.parent),
            name=p.stem,
            durability=DurabilityMode.GROUP_COMMIT,
        )
        if snap_path is not None:
            tmp.snap_path = Path(snap_path)
        try:
            snap, recs, skipped = tmp.recover(allow_truncated_tail=False, verify_chain=True)
            return {
                "ok": True,
                "has_snapshot": snap is not None,
                "wal_records": len(recs),
                "head_seq": tmp.seq,
                "head_hash": tmp.head_hash,
                "skipped_tail_bytes": skipped,
            }
        finally:
            tmp.close()

    def stats(self) -> Dict[str, object]:
        with self._lock:
            return {
                "durability": self.durability.value,
                "seq": self.seq,
                "head_hash": self.head_hash[:16],
                "bytes_written": self.bytes_written,
                "fsync_count": self.fsync_count,
                "pending_frames": self.pending_frames,
            }

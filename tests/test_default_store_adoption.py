"""SC1 scratch-only process harness for the desktop default-store adoption.

Provides the hash-and-barrier seams the ADOPT-09 native-process cases will
use: a tree hash helper and a subprocess mode that holds a leaf lock open
and rendezvouses on a barrier file. No production adoption code exists yet;
these utilities and the self-check run against scratch directories only.

Native runner availability (host report):
- Linux: native subprocess + file-lock behavior available on this host.
- Windows: not available locally; ADOPT-09's Windows sharing/rename proof
  must run on CI or the owner's Windows machine.
- macOS: out of scope per owner sign-off A3.
"""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HARNESS_MODE = "--adoption-harness"


def tree_hash(root: Path) -> dict[str, str]:
    """SHA-256 of every file under root, keyed by relative POSIX path."""
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _harness_main() -> None:
    """Subprocess mode: write a payload file, hold a lock file open, and wait
    on a barrier file before exiting. Used to emulate a live legacy/new
    writer during adoption proofs."""
    args = sys.argv[sys.argv.index(HARNESS_MODE) + 1 :]
    payload, lock, barrier = (Path(v) for v in args[:3])
    payload.write_text(json.dumps({"pid": None, "ready": True}))
    with lock.open("a") as held:
        held.flush()
        deadline = time.time() + 60
        while not barrier.exists() and time.time() < deadline:
            time.sleep(0.05)
    lock.unlink(missing_ok=True)


def spawn_holder(payload: Path, lock: Path, barrier: Path) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, __file__, HARNESS_MODE, str(payload), str(lock), str(barrier)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_harness_self_check(tmp_path):
    """Two holders rendezvous on barriers; payload hashes stay stable and the
    seams behave the same way the ADOPT-09 process cases will drive them."""
    payload_a = tmp_path / "a.json"
    payload_b = tmp_path / "b.json"
    lock_a = tmp_path / "leaf-a.lock"
    lock_b = tmp_path / "leaf-b.lock"
    barrier_a = tmp_path / "barrier-a"
    barrier_b = tmp_path / "barrier-b"

    holder_a = spawn_holder(payload_a, lock_a, barrier_a)
    holder_b = spawn_holder(payload_b, lock_b, barrier_b)

    deadline = time.time() + 30
    while not (payload_a.exists() and payload_b.exists()) and time.time() < deadline:
        time.sleep(0.05)
    assert payload_a.exists() and payload_b.exists()
    assert lock_a.exists() and lock_b.exists()

    before = tree_hash(tmp_path)
    barrier_a.touch()
    barrier_b.touch()
    assert holder_a.wait(timeout=30) == 0
    assert holder_b.wait(timeout=30) == 0
    after = tree_hash(tmp_path)

    # Lock files are transient control data; payload bytes never change.
    for name, digest in before.items():
        if name.endswith(".json"):
            assert after.get(name) == digest


if __name__ == "__main__" and HARNESS_MODE in sys.argv:
    _harness_main()

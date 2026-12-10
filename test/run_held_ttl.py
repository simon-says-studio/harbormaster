#!/usr/bin/env python3
"""A lease held by its run (exec, reown) is not reaped on TTL while that run
is alive (0.25.0).

2026-12-03..10: `harbormaster exec` leased a reserved block with the default
one-hour TTL, and reserved leases reaped on TTL even with a live owner, so
walk2gether's full iOS e2e run had its emulators SIGTERMed at ~60 minutes
every night and ~40 of 84 specs never ran.
Pure: loads the script as a module; no daemon, no ports.

    python3 test/run_held_ttl.py
"""
import importlib.machinery, importlib.util, os, pathlib, tempfile, threading, time

HM = pathlib.Path(__file__).resolve().parent.parent / "harbormaster"
os.environ["FBPORTS_STATE_DIR"] = tempfile.mkdtemp()
loader = importlib.machinery.SourceFileLoader("harbormaster", str(HM))
spec = importlib.util.spec_from_loader("harbormaster", loader)
hm = importlib.util.module_from_spec(spec); loader.exec_module(hm)

failed = 0
def check(name, ok):
    global failed
    print(("  ok  " if ok else "FAIL  ") + name)
    if not ok:
        failed += 1

b = hm.Broker.__new__(hm.Broker)
b.lock = threading.RLock()
b._save = lambda: None
b.leases = {}
me = os.getpid()
start = hm._proc_start(me)
now = time.time()
dead_pid = 2**22 + 12345

def lease(**kw):
    base = {"leaseId": "L", "kind": "reserved", "block": 11040, "ports": {"base": 11040},
            "pid": None, "owner_pid": me, "owner_start": start, "expires": now - 1}
    return {**base, **kw}

check("an expired run-held lease with a live owner is kept",
      b._dead_reason(lease(held_by_run=True), now) is None)
check("an expired reserved lease NOT held by its run still reaps on TTL",
      b._dead_reason(lease(), now) == "ttl expired")
check("a run-held lease whose owner died is reaped",
      "gone" in (b._dead_reason(lease(held_by_run=True, owner_pid=dead_pid, owner_start=None), now) or ""))
check("run-held without a tracked owner gets no exemption",
      b._dead_reason(lease(held_by_run=True, owner_pid=None), now) == "ttl expired")

# allocate records the flag only with a tracked owner.
b._free_block = lambda: 11040
rec = b.allocate(me, start, label="exec", held_by_run=True)
check("allocate(held_by_run) marks the lease", b.leases[rec["leaseId"]].get("held_by_run") is True)
rec2 = b.allocate(None, None, label="x", held_by_run=True)
check("…but not one with no owner", not b.leases[rec2["leaseId"]].get("held_by_run"))
rec3 = b.allocate(me, start, label="plain")
check("a plain allocate is not run-held", not b.leases[rec3["leaseId"]].get("held_by_run"))

raise SystemExit(1 if failed else 0)

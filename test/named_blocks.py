#!/usr/bin/env python3
"""A NAMED block is the same block every time (0.26.0).

An SSB review's private copy embeds its port in the hostnames the installed
app was built with; the copy restarts, and a fresh block broke the app. A
caller that names what the block is for gets that block back whenever it is
free, and nobody else is handed it while the name lives. No daemon, no ports.

    python3 test/named_blocks.py
"""
import importlib.machinery, importlib.util, os, pathlib, tempfile

os.environ["FBPORTS_STATE_DIR"] = tempfile.mkdtemp(prefix="hm-named-")
HM = pathlib.Path(__file__).resolve().parent.parent / "harbormaster"
loader = importlib.machinery.SourceFileLoader("harbormaster", str(HM))
spec = importlib.util.spec_from_loader("harbormaster", loader)
hm = importlib.util.module_from_spec(spec)
loader.exec_module(hm)
hm.STATE_DIR.mkdir(parents=True, exist_ok=True)

failed = 0
def check(name, ok):
    global failed
    print(("  ok  " if ok else "FAIL  ") + name)
    if not ok:
        failed += 1

hm._port_open = lambda port, host="127.0.0.1": False
hm._docker_published_ports = lambda: set()
b = hm.Broker.__new__(hm.Broker)
b.lock, b.leases, b.draining, b.names = hm.threading.RLock(), {}, {}, {}

a1 = b.allocate(None, label="review", name="review:A")
check("a name gets a block, not yet pinned", a1["pinned"] is False)
b.release(a1["leaseId"]); b.draining.clear()
other = b.allocate(None, label="run")
check("while the name lives its block is not handed to anyone else", other["base"] != a1["base"])
a2 = b.allocate(None, label="review", name="review:A")
check("the same name gets the SAME block back, pinned", a2["base"] == a1["base"] and a2["pinned"] is True)
b2 = b.allocate(None, label="review", name="review:B")
check("another name gets its own block", b2["base"] not in (a1["base"], other["base"]))
a3 = b.allocate(None, label="review", name="review:A")
check("a name still leased falls back to a new block, said, and keeps its own", a3["base"] != a1["base"] and a3["pinned"] is False and b.names["review:A"]["base"] == a1["base"])
b.release(a2["leaseId"]); b.draining.clear()
check("forget drops the name", b.forget("review:B") == {"forgot": True} and "review:B" not in b.names)
b.names["review:old"] = {"base": 99999, "used": 1}
b._prune_names()
check("a name unused past NAME_TTL is forgotten", "review:old" not in b.names)
for i in range(hm.NAME_MAX + 5):
    b.names[f"n{i}"] = {"base": 50000 + i * 20, "used": 10_000_000_000 + i}
b._prune_names()
check("past NAME_MAX the oldest names go", len(b.names) == hm.NAME_MAX and "n0" not in b.names)
raise SystemExit(1 if failed else 0)

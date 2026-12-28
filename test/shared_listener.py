#!/usr/bin/env python3
"""A teardown never kills a listener that serves more than the lease.

On a Mac every port a container publishes is listened on by colima's one ssh
master, which also carries docker.sock. The teardown's port sweep killed it with
one dead lease's block, and Docker stopped answering for the whole box: 11 times
on one Mac, 2026-12-22 to 24. Real processes and real ports; no daemon.

    python3 test/shared_listener.py
"""
import importlib.machinery, importlib.util, os, pathlib, socket, subprocess, sys, tempfile, time

def free_base():
    for base in range(23000, 29000, 60):
        socks = []
        try:
            for p in range(base, base + 60):
                s = socket.socket(); socks.append(s); s.bind(("127.0.0.1", p))
            return base
        except OSError:
            continue
        finally:
            for s in socks: s.close()
    raise SystemExit("no free ports")

BASE = free_base()
HM = pathlib.Path(__file__).resolve().parent.parent / "harbormaster"
os.environ["FBPORTS_STATE_DIR"] = tempfile.mkdtemp()
os.environ["FBPORTS_POOL_BASE"], os.environ["FBPORTS_POOL_BLOCKS"] = str(BASE), "3"
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("harbormaster", str(HM))
spec = importlib.util.spec_from_loader("harbormaster", loader)
hm = importlib.util.module_from_spec(spec); loader.exec_module(hm)

failed = 0
def check(name, ok):
    global failed
    print(("  ok  " if ok else "FAIL  ") + name, flush=True)
    if not ok:
        failed += 1

LISTEN = """
import socket, sys, time
held = []
for p in sys.argv[1:]:
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", int(p))); s.listen(); held.append(s)
print("up", flush=True)
time.sleep(600)
"""
procs = []
def listener(*ports):
    p = subprocess.Popen([sys.executable, "-c", LISTEN, *map(str, ports)], stdout=subprocess.PIPE, text=True)
    p.stdout.readline(); procs.append(p)
    return p

def iso(ago=0):
    return hm.datetime.fromtimestamp(time.time() - ago, hm.timezone.utc).isoformat(timespec="seconds")

def teardown(started, **rec):
    b = hm.Broker.__new__(hm.Broker)
    b._cleanup({"leaseId": "alloc:t", "kind": "reserved", "block": BASE, "ports": {"base": BASE}, "started": started, **rec})

def alive(p):
    return p.poll() is None

try:
    p = listener(BASE, BASE + 1, BASE + 20)
    teardown(iso(ago=60))
    check("a listener that also serves another block is left alone", alive(p))
    p.kill(); p.wait()

    p = listener(BASE, BASE + 4)
    time.sleep(4)
    teardown(iso())
    check("a listener that was running before the lease is left alone", alive(p))
    p.kill(); p.wait()

    p = listener(BASE, 0)
    teardown(iso(ago=60))
    check("the caller's own server, an ephemeral port beside it, still dies", not alive(p))

    p = listener(BASE, BASE + 20)
    teardown(iso(ago=60), tree={str(p.pid): hm._proc_start(p.pid)})
    check("a process the lease is recorded to have started still dies", not alive(p))

    p = listener(BASE)
    check("the world sweep's answer comes from the same test",
          hasattr(hm, "_not_ours") and hm._not_ours(p.pid, "ssh [mux]", {}) == "not provably ours"
          and hm._not_ours(p.pid, "ssh [mux]", {p.pid: hm._proc_start(p.pid)}) is None)
finally:
    for p in procs:
        if p.poll() is None:
            p.kill()
sys.exit(1 if failed else 0)

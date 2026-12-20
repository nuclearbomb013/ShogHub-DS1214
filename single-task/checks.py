"""Private test cases. Called in a fresh interpreter by grade.py."""
import copy
import hashlib
import json
import multiprocessing
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def load():
    sys.path.insert(0, str(Path.cwd()))
    from board import Board
    return Board


def equal(got, expected):
    if type(got) is not type(expected) or got != expected:
        raise AssertionError(f"expected {str(expected)[:280]}, got {str(got)[:280]}")


def digest(x):
    return hashlib.sha256(str(x).encode()).hexdigest()


def token(rev, versions, accepted):
    rows = [[k, versions[k], accepted[k]] for k in sorted(versions)]
    return digest(json.dumps({"revision": rev, "rows": rows},
                             sort_keys=True, separators=(",", ":")))


def reject(path, graph):
    try:
        Board(path, graph)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


D, E = digest(0), digest(1)
G = {"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"], "E": []}
ONE = {"a": []}
DB = "验收 1214.db"


def fill(b, keys):
    for key in keys:
        equal(b.submit(key, 1, digest(key)), "ACCEPTED")


def invalid_plan():
    for plan in [{}, {"a": ["x"]}, {"a": [], "b": ["a", "a"]},
                 {"a": ["a"]}, {"ok": [], "x": ["y"], "y": ["z"], "z": ["x"]}]:
        reject(DB, plan)
    equal(Board(DB, ONE).snapshot()["revision"], 0)


def plan_identity():
    p = copy.deepcopy(G)
    p["D"].reverse()
    first = Board(DB, p)
    equal(p["D"], ["C", "B"])
    fill(first, "A")
    old = first.snapshot()
    equal(Board(DB, dict(reversed(list(G.items())))).snapshot(), old)
    reject(DB, dict(G, D=["C"]))
    reject(DB, ONE)
    equal(Board(DB, G).snapshot(), old)


def basic():
    b = Board(DB, G)
    s = b.snapshot()
    equal(set(s), {"revision", "tasks", "sealed", "token"})
    equal(s["sealed"], False)
    equal(s["revision"], 0)
    equal(s["token"], None)
    equal(s["tasks"], {k: dict(epoch=1, digest=None, status="BLOCKED" if p else "READY")
                       for k, p in G.items()})
    s["tasks"]["D"]["epoch"] = 700
    equal(b.snapshot()["tasks"]["D"]["epoch"], 1)
    equal(b.submit("unknown", 5, D), "UNKNOWN")
    equal(b.retry("unknown", 0), "UNKNOWN")
    equal(b.submit("D", 3, E), "STALE")
    equal(b.submit("D", 1, E), "BLOCKED")


def fan_in():
    b = Board(DB, G)
    fill(b, "AC")
    equal(b.submit("D", 1, E), "BLOCKED")
    fill(b, "B")
    equal(b.snapshot()["tasks"]["D"], dict(epoch=1, digest=None, status="READY"))
    fill(b, "D")
    equal(b.snapshot()["token"], None)
    equal(b.approve(0, E), "INCOMPLETE")
    fill(b, "E")
    equal(b.snapshot()["token"], token(0, dict.fromkeys(G, 1), {k: digest(k) for k in G}))


def duplicate():
    b = Board(DB, ONE)
    equal(b.submit("a", 1, D), "ACCEPTED")
    before = b.snapshot()
    for _ in range(3):
        equal(Board(DB, ONE).submit("a", 1, D), "DUPLICATE")
        equal(b.submit("a", 1, E), "CONFLICT")
        equal(b.submit("a", 2, D), "STALE")
    equal(b.snapshot(), before)


def diamond():
    b = Board(DB, G)
    fill(b, "ABCDE")
    equal(b.retry("A", 1), "RETRIED")
    s = b.snapshot()
    equal(s["revision"], 1)
    equal(s["token"], None)
    for k in "ABCD":
        equal(s["tasks"][k], dict(epoch=2, digest=None, status="READY" if k == "A" else "BLOCKED"))
    equal(s["tasks"]["E"], dict(epoch=1, digest=digest("E"), status="DONE"))
    equal(b.submit("D", 1, E), "STALE")
    equal(b.retry("D", 1), "STALE")


def overlap():
    b = Board(DB, G)
    for key, epoch in [("D", 1), ("B", 1), ("A", 1), ("C", 2)]:
        equal(b.retry(key, epoch), "RETRIED")
    s = b.snapshot()
    equal(s["revision"], 4)
    equal({k: row["epoch"] for k, row in s["tasks"].items()},
          {"A": 2, "B": 3, "C": 3, "D": 5, "E": 1})
    equal(b.submit("A", 2, D), "ACCEPTED")
    equal(b.submit("B", 3, D), "ACCEPTED")
    equal(b.submit("D", 5, D), "BLOCKED")


def local_reset():
    b = Board(DB, G)
    fill(b, "ABCDE")
    equal(b.retry("C", 1), "RETRIED")
    for k in "ABE":
        equal(b.submit(k, 1, digest(k)), "DUPLICATE")
    equal(b.submit("D", 2, D), "BLOCKED")
    equal(b.submit("C", 2, E), "ACCEPTED")
    equal(b.submit("D", 2, D), "ACCEPTED")
    equal(b.snapshot()["revision"], 1)


def long_chain():
    p = {str(i): [str(i-1)] if i else [] for i in reversed(range(1200))}
    b = Board(DB, p)
    equal(b.retry("0", 1), "RETRIED")
    s = b.snapshot()["tasks"]
    equal(len(s), 1200)
    equal({v["epoch"] for v in s.values()}, {2})
    equal(s["1199"]["status"], "BLOCKED")


def dense_graph():
    p = {str(i): [str(j) for j in range(i)] for i in range(90)}
    b = Board(DB, p)
    equal(b.retry("1", 1), "RETRIED")
    equal(b.snapshot()["tasks"]["89"]["epoch"], 2)
    equal(b.snapshot()["tasks"]["0"]["epoch"], 1)


def canonical():
    p = {k: [] for k in ["a", "A", "a-2", "a10", "a2", "_Z", "9", "0" * 32]}
    b = Board(DB, p)
    fill(b, p)
    expected = token(0, dict.fromkeys(p, 1), {k: digest(k) for k in p})
    equal(b.snapshot()["token"], expected)
    equal(b.approve(0, D), "MISMATCH")
    equal(b.approve(0, expected), "APPROVED")


def aba():
    b = Board(DB, ONE)
    fill(b, "a")
    old = b.snapshot()["token"]
    equal(b.retry("a", 1), "RETRIED")
    equal(b.approve(0, old), "STALE")
    equal(b.approve(1, old), "INCOMPLETE")
    equal(b.submit("a", 2, digest("a")), "ACCEPTED")
    equal(b.approve(1, old), "MISMATCH")
    new = token(1, {"a": 2}, {"a": digest("a")})
    equal(b.approve(0, new), "STALE")
    equal(b.approve(1, new), "APPROVED")


def sealed():
    b = Board(DB, ONE)
    fill(b, "a")
    value = b.snapshot()["token"]
    equal(b.approve(0, value), "APPROVED")
    c = Board(DB, ONE)
    equal(c.snapshot()["sealed"], True)
    equal(c.submit("x", 9, D), "SEALED")
    equal(b.submit("a", 1, digest("a")), "SEALED")
    equal(c.retry("x", 9), "SEALED")
    equal(b.approve(40, E), "SEALED")
    equal(c.snapshot()["token"], value)


def isolation():
    x = Board(DB, ONE)
    y = Board("other.db", ONE)
    mirror = Board(DB, ONE)
    fill(x, "a")
    equal(mirror.snapshot()["tasks"]["a"]["status"], "DONE")
    equal(y.snapshot()["token"], None)
    equal(mirror.retry("a", 1), "RETRIED")
    equal(x.submit("a", 1, D), "STALE")
    equal(y.submit("a", 1, E), "ACCEPTED")
    equal(Board(DB, ONE).snapshot()["revision"], 1)


def replay():
    # Independent event history. Dependencies are expanded into ancestor sets.
    rng = random.Random(1214)
    for trial in range(4):
        names = list("hKaMdTz")
        p = {k: [v for v in names[:i] if rng.random() < .4] for i, k in enumerate(names)}
        ancestors = {}
        for k, pred in p.items():
            ancestors[k] = {k}.union(*(ancestors[x] for x in pred))
        path = f"case{trial}.db"
        b = Board(path, p)
        versions = dict.fromkeys(p, 1)
        done = {}
        rev = 0
        for step in range(80):
            k = rng.choice(names)
            epoch = versions[k] + rng.choice([0, 0, 0, -1, 1])
            if rng.random() < .23:
                want = "STALE"
                if epoch == versions[k]:
                    rev += 1
                    for x in names:
                        if k in ancestors[x]:
                            versions[x] += 1
                            done.pop(x, None)
                    want = "RETRIED"
                equal(b.retry(k, epoch), want)
            else:
                value = rng.choice([D, E])
                if epoch != versions[k]:
                    want = "STALE"
                elif k in done:
                    want = "DUPLICATE" if done[k] == value else "CONFLICT"
                elif set(p[k]) - done.keys():
                    want = "BLOCKED"
                else:
                    done[k] = value
                    want = "ACCEPTED"
                equal(b.submit(k, epoch, value), want)
            if step % 10 == 0:
                b = Board(path, p)
            tasks = {}
            for x in names:
                state = "BLOCKED" if set(p[x]) - done.keys() else "READY"
                tasks[x] = dict(status="DONE" if x in done else state,
                                epoch=versions[x], digest=done.get(x))
            t = token(rev, versions, done) if len(done) == len(p) else None
            equal(b.snapshot(), dict(revision=rev, sealed=False, token=t, tasks=tasks))


def thread_race():
    b = Board(DB, ONE)
    sync = threading.Barrier(6, timeout=8)
    def send(i):
        sync.wait()
        return b.submit("a", 1, digest(i))
    with ThreadPoolExecutor(max_workers=6) as pool:
        got = list(pool.map(send, range(6)))
    equal(sorted(got), ["ACCEPTED"] + ["CONFLICT"] * 5)
    equal(b.snapshot()["tasks"]["a"]["digest"], digest(got.index("ACCEPTED")))


def child(barrier, output, i, op, start_together):
    try:
        cls = load()
        if start_together:
            barrier.wait()
        b = cls(DB, ONE)
        if not start_together:
            barrier.wait()
        output.put((i, getattr(b, op[0])(*op[1:])))
    except Exception as exc:
        output.put((i, "exception " + repr(exc)))


def race(ops, fresh=False):
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(len(ops), timeout=10)
    q = ctx.Queue()
    ps = [ctx.Process(target=child, args=(barrier, q, i, op, fresh))
          for i, op in enumerate(ops)]
    try:
        for p in ps:
            p.start()
        values = dict(q.get(timeout=16) for _ in ps)
        for p in ps:
            p.join(3)
            equal(p.exitcode, 0)
        return [values[i] for i in range(len(ops))]
    finally:
        for p in ps:
            if p.is_alive():
                p.terminate()
                p.join()
        q.close()


def concurrent_open():
    got = race([("submit", "a", 1, D)] * 4, True)
    equal(sorted(got), ["ACCEPTED"] + ["DUPLICATE"] * 3)
    equal(Board(DB, ONE).snapshot()["tasks"]["a"]["digest"], D)


def retry_race():
    b = Board(DB, ONE)
    fill(b, "a")
    got = race([("retry", "a", 1)] * 4)
    equal(sorted(got), ["RETRIED"] + ["STALE"] * 3)
    equal(b.snapshot()["revision"], 1)
    equal(b.submit("a", 1, E), "STALE")


def approve_race():
    b = Board(DB, ONE)
    fill(b, "a")
    got = race([("approve", 0, b.snapshot()["token"])] * 4)
    equal(sorted(got), ["APPROVED"] + ["SEALED"] * 3)
    equal(b.snapshot()["sealed"], True)


def mixed_race():
    b = Board(DB, ONE)
    fill(b, "a")
    value = b.snapshot()["token"]
    got = race([("approve", 0, value), ("retry", "a", 1)])
    s = Board(DB, ONE).snapshot()
    if got == ["APPROVED", "SEALED"]:
        equal((s["sealed"], s["revision"], s["token"]), (True, 0, value))
    else:
        equal(got, ["STALE", "RETRIED"])
        equal((s["sealed"], s["revision"], s["token"]), (False, 1, None))
        equal(s["tasks"]["a"]["epoch"], 2)


CASES = [invalid_plan, plan_identity, basic, fan_in, duplicate,
         diamond, overlap, local_reset, long_chain, dense_graph,
         canonical, aba, sealed, isolation, replay,
         thread_race, concurrent_open, retry_race, approve_race, mixed_race]

if __name__ == "__main__":
    Board = load()
    CASES[int(sys.argv[1])]()
    print("TEST_OK")

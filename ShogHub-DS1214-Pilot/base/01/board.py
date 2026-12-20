"""ShogHub 的任务收件模块。接口定义见 TASK.md。"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import time
from collections import deque

_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")
_MAX_TASKS = 1200
_MAX_EDGES = 6000
_BUSY_TIMEOUT_MS = 30000
_RETRY_DEADLINE_SECONDS = 60.0


def _validate_plan(plan):
    if not isinstance(plan, dict) or len(plan) == 0:
        raise ValueError("plan must be a non-empty dict")
    if len(plan) > _MAX_TASKS:
        raise ValueError("too many tasks")

    for task_id in plan:
        if not isinstance(task_id, str) or _ID_RE.fullmatch(task_id) is None:
            raise ValueError("invalid task id")

    normalized = {}
    edge_count = 0
    for task_id, preds in plan.items():
        if not isinstance(preds, list):
            raise ValueError("predecessors must be a list")
        seen = set()
        for pred in preds:
            if not isinstance(pred, str) or _ID_RE.fullmatch(pred) is None:
                raise ValueError("invalid predecessor id")
            if pred not in plan:
                raise ValueError("unknown predecessor")
            if pred == task_id:
                raise ValueError("self loop")
            if pred in seen:
                raise ValueError("duplicate edge")
            seen.add(pred)
        edge_count += len(seen)
        if edge_count > _MAX_EDGES:
            raise ValueError("too many edges")
        normalized[task_id] = sorted(seen)

    # Kahn's algorithm: any remaining node belongs to or is blocked by a cycle.
    indegree = {task_id: len(preds) for task_id, preds in normalized.items()}
    successors = {task_id: [] for task_id in normalized}
    for task_id, preds in normalized.items():
        for pred in preds:
            successors[pred].append(task_id)

    queue = deque(task_id for task_id, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        task_id = queue.popleft()
        visited += 1
        for nxt in successors[task_id]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(normalized):
        raise ValueError("graph contains a cycle")

    ordered_ids = sorted(normalized)
    canonical = json.dumps(
        [[task_id, normalized[task_id]] for task_id in ordered_ids],
        separators=(",", ":"),
        ensure_ascii=True,
    )
    edge_pairs = [
        (task_id, pred)
        for task_id in ordered_ids
        for pred in normalized[task_id]
    ]
    return canonical, ordered_ids, edge_pairs


def _compute_token(revision, rows):
    ordered = sorted(rows, key=lambda row: row[0])
    payload_rows = [[task_id, epoch, digest] for task_id, epoch, digest in ordered]
    raw = json.dumps(
        {"revision": revision, "rows": payload_rows},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_busy_error(exc):
    message = str(exc).lower()
    if "locked" in message or "busy" in message:
        return True
    code = getattr(exc, "sqlite_errorcode", None)
    if code is not None:
        try:
            primary = code & 0xFF
            return primary in (5, 6)  # SQLITE_BUSY, SQLITE_LOCKED
        except TypeError:
            pass
    return False


class Board:
    def __init__(self, path: str, plan: dict[str, list[str]]):
        canonical, task_ids, edge_pairs = _validate_plan(plan)
        self._path = path
        self._initialize(canonical, task_ids, edge_pairs)

    def _initialize(self, canonical, task_ids, edge_pairs):
        def action(conn):
            conn.execute(
                "CREATE TABLE IF NOT EXISTS meta ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tasks ("
                "task_id TEXT PRIMARY KEY, epoch INTEGER NOT NULL, digest TEXT)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS edges ("
                "task_id TEXT NOT NULL, pred_id TEXT NOT NULL, "
                "PRIMARY KEY (task_id, pred_id))"
            )
            row = conn.execute(
                "SELECT value FROM meta WHERE key = 'graph'"
            ).fetchone()
            if row is not None:
                if row[0] != canonical:
                    raise ValueError("plan does not match existing graph")
                return
            conn.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                [("graph", canonical), ("revision", "0"), ("sealed", "0")],
            )
            conn.executemany(
                "INSERT INTO tasks (task_id, epoch, digest) VALUES (?, 1, NULL)",
                [(task_id,) for task_id in task_ids],
            )
            conn.executemany(
                "INSERT INTO edges (task_id, pred_id) VALUES (?, ?)",
                edge_pairs,
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_edges_pred ON edges (pred_id)"
            )

        self._run_transaction(True, action)

    def _run_transaction(self, write, action):
        deadline = time.monotonic() + _RETRY_DEADLINE_SECONDS
        while True:
            conn = None
            try:
                conn = sqlite3.connect(
                    self._path,
                    timeout=_BUSY_TIMEOUT_MS / 1000.0,
                    isolation_level=None,
                )
                conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
                conn.execute("PRAGMA synchronous = FULL")
                conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                try:
                    result = action(conn)
                    conn.execute("COMMIT")
                    return result
                except BaseException:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    raise
            except sqlite3.OperationalError as exc:
                if _is_busy_error(exc) and time.monotonic() < deadline:
                    time.sleep(random.uniform(0.002, 0.02))
                    continue
                raise
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def snapshot(self) -> dict:
        def action(conn):
            meta = dict(
                conn.execute("SELECT key, value FROM meta").fetchall()
            )
            revision = int(meta["revision"])
            sealed = meta["sealed"] == "1"
            task_rows = conn.execute(
                "SELECT task_id, epoch, digest FROM tasks"
            ).fetchall()
            edge_rows = conn.execute(
                "SELECT task_id, pred_id FROM edges"
            ).fetchall()

            info = {
                task_id: (epoch, digest)
                for task_id, epoch, digest in task_rows
            }
            predecessors = {task_id: [] for task_id in info}
            for task_id, pred_id in edge_rows:
                predecessors[task_id].append(pred_id)

            tasks_out = {}
            all_done = True
            for task_id in sorted(info):
                epoch, digest = info[task_id]
                if digest is not None:
                    status = "DONE"
                else:
                    all_done = False
                    if all(
                        info[pred_id][1] is not None
                        for pred_id in predecessors[task_id]
                    ):
                        status = "READY"
                    else:
                        status = "BLOCKED"
                tasks_out[task_id] = {
                    "epoch": epoch,
                    "status": status,
                    "digest": digest,
                }

            token = None
            if all_done:
                token = _compute_token(
                    revision,
                    [
                        (task_id, info[task_id][0], info[task_id][1])
                        for task_id in info
                    ],
                )
            return {
                "revision": revision,
                "sealed": sealed,
                "tasks": tasks_out,
                "token": token,
            }

        return self._run_transaction(False, action)

    def submit(self, task: str, epoch: int, digest: str) -> str:
        def action(conn):
            sealed = conn.execute(
                "SELECT value FROM meta WHERE key = 'sealed'"
            ).fetchone()[0]
            if sealed == "1":
                return "SEALED"

            row = conn.execute(
                "SELECT epoch, digest FROM tasks WHERE task_id = ?", (task,)
            ).fetchone()
            if row is None:
                return "UNKNOWN"
            current_epoch, current_digest = row
            if epoch != current_epoch:
                return "STALE"
            if current_digest is not None:
                return "DUPLICATE" if digest == current_digest else "CONFLICT"

            blocked = conn.execute(
                "SELECT 1 FROM edges e JOIN tasks p ON p.task_id = e.pred_id "
                "WHERE e.task_id = ? AND p.digest IS NULL LIMIT 1",
                (task,),
            ).fetchone()
            if blocked is not None:
                return "BLOCKED"

            conn.execute(
                "UPDATE tasks SET digest = ? WHERE task_id = ?",
                (digest, task),
            )
            return "ACCEPTED"

        return self._run_transaction(True, action)

    def retry(self, task: str, epoch: int) -> str:
        def action(conn):
            sealed = conn.execute(
                "SELECT value FROM meta WHERE key = 'sealed'"
            ).fetchone()[0]
            if sealed == "1":
                return "SEALED"

            row = conn.execute(
                "SELECT epoch FROM tasks WHERE task_id = ?", (task,)
            ).fetchone()
            if row is None:
                return "UNKNOWN"
            if epoch != row[0]:
                return "STALE"

            edge_rows = conn.execute(
                "SELECT task_id, pred_id FROM edges"
            ).fetchall()
            successors = {}
            for child, parent in edge_rows:
                successors.setdefault(parent, []).append(child)

            affected = []
            seen = {task}
            stack = [task]
            while stack:
                current = stack.pop()
                affected.append(current)
                for nxt in successors.get(current, ()):
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)

            conn.executemany(
                "UPDATE tasks SET epoch = epoch + 1, digest = NULL "
                "WHERE task_id = ?",
                [(task_id,) for task_id in affected],
            )
            revision = int(
                conn.execute(
                    "SELECT value FROM meta WHERE key = 'revision'"
                ).fetchone()[0]
            )
            conn.execute(
                "UPDATE meta SET value = ? WHERE key = 'revision'",
                (str(revision + 1),),
            )
            return "RETRIED"

        return self._run_transaction(True, action)

    def approve(self, revision: int, token: str) -> str:
        def action(conn):
            sealed = conn.execute(
                "SELECT value FROM meta WHERE key = 'sealed'"
            ).fetchone()[0]
            if sealed == "1":
                return "SEALED"

            current_revision = int(
                conn.execute(
                    "SELECT value FROM meta WHERE key = 'revision'"
                ).fetchone()[0]
            )
            if revision != current_revision:
                return "STALE"

            rows = conn.execute(
                "SELECT task_id, epoch, digest FROM tasks"
            ).fetchall()
            if any(digest is None for _, _, digest in rows):
                return "INCOMPLETE"

            if token != _compute_token(current_revision, rows):
                return "MISMATCH"

            conn.execute(
                "UPDATE meta SET value = '1' WHERE key = 'sealed'"
            )
            return "APPROVED"

        return self._run_transaction(True, action)

import hashlib
import tempfile
import unittest
from pathlib import Path

from board import Board

D = "a" * 64
E = "b" * 64


class Public(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = str(Path(root.name) / "board.db")

    def test_blocked_delivery(self):
        b = Board(self.path, {"A": [], "B": ["A"]})
        self.assertEqual(b.submit("B", 1, E), "BLOCKED")
        self.assertEqual(b.submit("A", 1, D), "ACCEPTED")
        self.assertEqual(b.snapshot()["tasks"]["B"],
                         {"status": "READY", "epoch": 1, "digest": None})

    def test_replay(self):
        b = Board(self.path, {"A": []})
        self.assertEqual(b.submit("A", 1, D), "ACCEPTED")
        self.assertEqual(b.submit("A", 1, D), "DUPLICATE")
        self.assertEqual(b.submit("A", 1, E), "CONFLICT")
        self.assertEqual(b.snapshot()["tasks"]["A"]["digest"], D)

    def test_retry(self):
        b = Board(self.path, {"A": [], "B": ["A"], "C": []})
        for task in "ABC":
            self.assertEqual(b.submit(task, 1, D), "ACCEPTED")
        self.assertEqual(b.retry("A", 1), "RETRIED")
        self.assertEqual(b.submit("B", 1, E), "STALE")
        self.assertEqual(b.snapshot()["tasks"]["C"]["status"], "DONE")
        self.assertIsNone(b.snapshot()["token"])

    def test_seal_and_reopen(self):
        b = Board(self.path, {"A": []})
        self.assertEqual(b.approve(0, E), "INCOMPLETE")
        self.assertEqual(b.submit("A", 1, D), "ACCEPTED")
        raw = '{"revision":0,"rows":[["A",1,"' + D + '"]]}'
        token = hashlib.sha256(raw.encode()).hexdigest()
        self.assertEqual(b.snapshot()["token"], token)
        self.assertEqual(b.approve(0, token), "APPROVED")
        self.assertEqual(Board(self.path, {"A": []}).retry("A", 1), "SEALED")

    def test_cycle(self):
        with self.assertRaises(ValueError):
            Board(self.path, {"A": ["B"], "B": ["A"]})


if __name__ == "__main__":
    unittest.main()

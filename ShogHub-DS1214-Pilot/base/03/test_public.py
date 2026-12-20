import unittest,tempfile,os
from init_db import create
from joiner import arrive
class Public(unittest.TestCase):
    def test_two(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,'board.db')
            create(p)
            self.assertEqual(arrive(p,1,'A'),'WAIT')
            self.assertEqual(arrive(p,1,'B'),'BUILD')
    def test_stale(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,'board.db')
            create(p)
            self.assertEqual(arrive(p,2,'A'),'STALE')

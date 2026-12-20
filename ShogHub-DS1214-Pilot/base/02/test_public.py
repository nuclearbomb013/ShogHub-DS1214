import unittest
from gate import allow
class Public(unittest.TestCase):
    def test_pass(self):
        self.assertIs(allow(['a'], [('a','PASS')], 0), True)
    def test_fail(self):
        self.assertIs(allow(['a'], [('a','FAIL')], 0), False)
    def test_skip(self):
        self.assertIs(allow(['a'], [('a','SKIP')], 0), False)

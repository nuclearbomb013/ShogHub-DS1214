import unittest
from consumer import decide
class Public(unittest.TestCase):
    def test_no(self):
        self.assertEqual(decide({'v':1,'decision':'no'}),'REJECT')

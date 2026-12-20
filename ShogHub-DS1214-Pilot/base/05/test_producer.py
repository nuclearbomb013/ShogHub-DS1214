import unittest
from producer import encode
class Public(unittest.TestCase):
    def test_yes(self):
        self.assertEqual(encode(True),{'v':1,'decision':'yes'})

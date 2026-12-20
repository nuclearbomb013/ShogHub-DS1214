import unittest
from retry import retryable
class Public(unittest.TestCase):
    def test_quota(self):
        self.assertIs(retryable(429,'quota'),True)
    def test_busy(self):
        self.assertIs(retryable(429,'busy'),True)
    def test_forbidden(self):
        self.assertIs(retryable(403,'busy'),False)

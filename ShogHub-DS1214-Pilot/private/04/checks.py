import unittest
from retry import retryable
class Checks(unittest.TestCase):
    def test_quota_rule(self):
        self.assertIs(retryable(429,'quota'),False)
    def test_unknown_rule(self):
        self.assertIs(retryable(429,'unknown'),False)
    def test_domain(self):
        for c in range(100,600):
            for k in ['busy','quota','unknown']:
                self.assertIs(retryable(c,k),c==503 or (c==429 and k=='busy'),(c,k))

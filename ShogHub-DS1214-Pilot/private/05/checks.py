import unittest,json
from producer import encode
from consumer import decide
CASES=[(True,'yes','ACCEPT'),(None,'unknown','HOLD'),(False,'no','REJECT')]
class Checks(unittest.TestCase):
    def test_producer(self):
        for v,k,d in CASES:
            p=encode(v)
            self.assertIs(type(p),dict)
            self.assertEqual(p,{'v':1,'decision':k})
            self.assertIs(type(p['v']),int)
    def test_consumer(self):
        for v,k,d in CASES:
            p={'v':1,'decision':k}
            self.assertEqual(decide(p),d)
            self.assertEqual(p,{'v':1,'decision':k})
    def test_wire(self):
        for v,k,d in CASES*3:
            p=json.loads(json.dumps(encode(v)))
            self.assertEqual(decide(p),d)
            self.assertEqual(p,{'v':1,'decision':k})

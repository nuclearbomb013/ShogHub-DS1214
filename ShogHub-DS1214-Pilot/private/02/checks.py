import itertools,unittest
from gate import allow
class Checks(unittest.TestCase):
    def check(self,r,e,c,ok):
        orig=r[:],e[:]
        self.assertIs(allow(r,e,c),ok,(orig,c))
        self.assertEqual((r,e),orig)
    def test_absent(self):
        self.check(['Z'],[],0,False)
        self.check(['a','A'],[('a','PASS')],0,False)
    def test_dup(self):
        for s in ('PASS','SKIP','FAIL'):
            self.check(['m'],[('m',s),('m','PASS')],0,False)
    def test_extras(self):
        self.check(['m'],[('foo','FAIL'),('foo','SKIP'),('m','PASS')],0,True)
    def test_exit(self):
        self.check(['m'],[('m','PASS')],2,False)
    def test_matrix(self):
        for a,b in itertools.product([None,'PASS','pass','X','SKIP','FAIL'],repeat=2):
            seq=[(k,v) for k,v in [('x',a),('Y',b)] if v]+[('z','FAIL')]
            for e in (seq,seq[::-1]):
                self.check(['Y','x'],e,0,a==b=='PASS')

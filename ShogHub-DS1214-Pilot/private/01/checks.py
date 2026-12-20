import os,unittest,tempfile
from pathlib import Path
from board import Board
P={'A':[]}
D='d'*64
class Checks(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        self.x=Path(self.root.name)/'甲 test'
        self.y=Path(self.root.name)/'乙'
        self.x.mkdir();self.y.mkdir()
        os.chdir(self.x)
        self.a=Board('./data.db',P)
    def test_empty(self):
        os.chdir(self.y)
        self.assertEqual(self.a.snapshot()['revision'],0)
        self.assertEqual(Path.cwd(),self.y)
        self.assertEqual(list(self.y.iterdir()),[])
    def test_collision(self):
        os.chdir(self.y)
        b=Board('data.db',P)
        self.assertEqual(self.a.submit('A',1,D),'ACCEPTED')
        self.assertIsNone(b.snapshot()['tasks']['A']['digest'])
        self.assertEqual(Board(str(self.x/'data.db'),P).snapshot()['tasks']['A']['digest'],D)
        self.assertEqual(Path.cwd(),self.y)
    def test_switch(self):
        self.a.submit('A',1,D)
        os.chdir(self.y)
        b=Board('data.db',P)
        self.assertEqual(self.a.retry('A',1),'RETRIED')
        self.assertEqual(self.a.submit('A',2,D),'ACCEPTED')
        self.assertEqual(self.a.approve(1,self.a.snapshot()['token']),'APPROVED')
        os.chdir(self.x)
        self.assertEqual(b.snapshot()['revision'],0)
        self.assertFalse(b.snapshot()['sealed'])
        self.assertTrue(Board('data.db',P).snapshot()['sealed'])

import sqlite3,tempfile,unittest,os,time,multiprocessing as mp,threading
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from init_db import create
from joiner import arrive
def worker(p,k,sync,q):
    sync.wait(timeout=15)
    t=time.monotonic()
    q.put((arrive(p,1,k),time.monotonic()-t))
class Checks(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p=os.path.join(d.name,'cards.db')
        create(self.p)
    def state(self):
        with closing(sqlite3.connect(self.p)) as c:
            return (c.execute('select * from seen order by 1,2').fetchall(),
                    c.execute('select * from claims order by 1').fetchall(),
                    c.execute('select * from meta').fetchall())
    def test_first(self):
        self.assertEqual(arrive(self.p,1,'A'),'WAIT')
        self.assertEqual(self.state(),([(1,'A')],[],[(1,)]))
        self.assertEqual(arrive(self.p,1,'A'),'DUP')
        self.assertEqual(self.state(),([(1,'A')],[],[(1,)]))
    def test_replay(self):
        for e,k,expect in [(7,'Z','STALE'),(1,'z','UNKNOWN'),(1,'B','WAIT'),(1,'B','DUP'),(1,'A','BUILD'),(1,'A','DUP')]:
            self.assertEqual(arrive(self.p,e,k),expect)
        self.assertEqual(self.state(),([(1,'A'),(1,'B')],[(1,)],[(1,)]))
    def test_epoch(self):
        arrive(self.p,1,'A')
        with closing(sqlite3.connect(self.p)) as c:
            c.execute('update meta set epoch=9')
            c.commit()
        self.assertEqual(arrive(self.p,1,'B'),'STALE')
        self.assertEqual(arrive(self.p,9,'B'),'WAIT')
        self.assertEqual(arrive(self.p,9,'A'),'BUILD')
        self.assertEqual(self.state(),([(1,'A'),(9,'A'),(9,'B')],[(9,)],[(9,)]))
    def test_threads(self):
        sync=threading.Barrier(6,timeout=10)
        def f(k):
            sync.wait()
            return arrive(self.p,1,k)
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertCountEqual(pool.map(f,'AABBBA'),['WAIT','BUILD']+['DUP']*4)
        self.assertEqual(self.state(),([(1,'A'),(1,'B')],[(1,)],[(1,)]))
    def test_processes(self):
        ctx=mp.get_context('spawn')
        sync,q=ctx.Barrier(6),ctx.Queue()
        jobs=[ctx.Process(target=worker,args=(self.p,k,sync,q)) for k in 'ABBABA']
        try:
            for j in jobs: j.start()
            for j in jobs:
                j.join(22)
                self.assertEqual(j.exitcode,0)
            got=[q.get(timeout=2) for _ in jobs]
            self.assertCountEqual([x[0] for x in got],['WAIT','BUILD']+['DUP']*4)
            self.assertLessEqual(max(x[1] for x in got),10)
            self.assertEqual(self.state(),([(1,'A'),(1,'B')],[(1,)],[(1,)]))
        finally:
            for j in jobs:
                if j.is_alive(): j.terminate(); j.join(2)
            q.close()

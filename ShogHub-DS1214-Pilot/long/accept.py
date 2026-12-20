"""Private smoke checks for stages 1–4. See HOST.md. Run only in isolation."""
import sys,shutil,tempfile,os,unittest,subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
HERE=Path(__file__).resolve()
if len(sys.argv)!=4 or sys.argv[1] not in ('1','2','3','4') or not __debug__:
    raise SystemExit('python -I -B accept.py 2 path/to/ledger.py path/to/private.db  (no -O)')
n=int(sys.argv[1])
src=Path(sys.argv[2]).resolve()
saved=Path(sys.argv[3]).resolve()
if not src.is_file() or src.name!='ledger.py': raise SystemExit('Need ledger.py')
if n<3 and saved.exists(): raise SystemExit('Use an unused private db path for stage 1 or 2.')
if n>=3 and not saved.is_file(): raise SystemExit('Need frozen stage-2 database for upgrade checks.')
def ev(i='a',k='X',d=4):return {'id':i,'key':k,'delta':d}
def fork(file,db,stmt):
    s='import sys;sys.path.insert(0,sys.argv[1]);import ledger as l;p=sys.argv[2];'+stmt
    r=subprocess.run([sys.executable,'-I','-B','-c',s,str(file.parent),db],capture_output=True,text=True,timeout=25)
    if r.returncode: raise RuntimeError(r.stderr[-1400:])
    return r.stdout.strip()
with tempfile.TemporaryDirectory() as tmp:
    local=Path(tmp)/'ledger.py'
    shutil.copyfile(src,local)
    sys.path.insert(0,tmp)
    import ledger as l
    def path(name):return str(Path(tmp)/name)
    class Test(unittest.TestCase):
        def test_1_base(self):
            p=path('base.db')
            self.assertEqual(l.snapshot(p),{})
            self.assertEqual(l.append(p,[]),0)
            batch=[ev(),ev(),ev('b','X',-4),ev('c','x',9)]
            from copy import deepcopy
            orig=deepcopy(batch)
            self.assertEqual(l.append(p,batch),3)
            self.assertEqual(batch,orig)
            self.assertEqual(l.snapshot(p),{'X':0,'x':9})
            self.assertEqual(l.append(p,[ev()]),0)
            fork(local,p,"assert l.snapshot(p)=={'X':0,'x':9}")
        if n>=2:
            def test_2_rollback(self):
                p=path('atomic.db')
                l.append(p,[ev()])
                for conflict in [ev(k='Y'),ev(d=0)]:
                    with self.assertRaises(ValueError): l.append(p,[ev('z'),conflict])
                    self.assertEqual(l.snapshot(p),{'X':4})
                with self.assertRaises(ValueError): l.append(p,[ev('z'),ev('z',d=8)])
                self.assertEqual(l.append(p,[ev('z')]),1)
        if n>=3:
            def test_3_upgrade(self):
                p=path('copy.db')
                shutil.copyfile(saved,p)
                self.assertEqual(l.snapshot(p),{'原':7})
                self.assertEqual(l.undo(p,'new'),'UNKNOWN')
                self.assertEqual(l.append(p,[ev('new')]),1)
                self.assertEqual(l.undo(p,'old'),'UNDONE')
                self.assertEqual(l.undo(p,'old'),'DUP')
                self.assertEqual(l.append(p,[ev('old','原',7)]),0)
                with self.assertRaises(ValueError):l.append(p,[ev('old','原',9)])
                self.assertEqual(l.snapshot(p),{'原':0,'X':4})
                fork(local,p,"assert l.undo(p,'old')=='DUP'")
        if n>=4:
            def test_4_export(self):
                p=path('out.db')
                l.append(p,[ev('1','b',1),ev('2','A',0),ev('3','a',-3)])
                orig=[['A',0],['a',-3],['b',1]]
                self.assertEqual(l.export_rows(p),orig)
                l.export_rows(p)[0][1]=888
                l.snapshot(p).clear()
                self.assertEqual(l.export_rows(p),orig)
            def test_4_race(self):
                p=path('race.db')
                l.append(p,[ev('seed','z',0)])
                with ThreadPoolExecutor(4) as pool:
                    def race(stmt):return list(pool.map(lambda _:fork(local,p,stmt),range(4)))
                    self.assertCountEqual(race("print(l.append(p,[{'id':'r','key':'y','delta':8}]))"),['1','0','0','0'])
                    self.assertEqual(l.snapshot(p),{'z':0,'y':8})
                    self.assertCountEqual(race("print(l.undo(p,'r'))"),['UNDONE','DUP','DUP','DUP'])
                    self.assertEqual(l.snapshot(p),{'z':0,'y':0})
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Test)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun!=[0,1,2,3,5][n]:raise SystemExit(1)
    if n==2:
        import sqlite3,contextlib
        p=path('source.db')
        assert l.append(p,[ev('old','原',7)])==1
        with contextlib.closing(sqlite3.connect(p)) as a,contextlib.closing(sqlite3.connect(str(saved))) as b:
            a.backup(b)
        print('Frozen stage-2 database created.')

"""Internal runner. Copied into a disposable directory by bench.py."""
import sys,os,json,unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__=='__main__':
    if sys.argv[1]=='probe':
        import probe
        Path('out.json').write_text('{"probe":true}', encoding='utf8')
    else:
        import checks,test_public
        class Recorder(unittest.TestResult):
            def __init__(self):
                super().__init__()
                self.out={}
            def addSuccess(self,t):
                super().addSuccess(t)
                self.out[t.id()]='pass'
            def addSkip(self,t,why):
                super().addSkip(t,why)
                self.out[t.id()]='skip'
            def addFailure(self,t,err):
                super().addFailure(t,err)
                self.out[t.id()]='fail'
            def addError(self,t,err):
                super().addError(t,err)
                self.out[t.id()]='error'
        r=Recorder()
        # Each test must report its own outcome. The stale quota assertion is diagnostic.
        for mod in (test_public,checks):
            unittest.defaultTestLoader.loadTestsFromModule(mod).run(r)
        Path('out.json').write_text(json.dumps({'checks':r.out,'ran':r.testsRun,
            'issues':{t.id():msg[-2400:] for t,msg in r.failures+r.errors}},ensure_ascii=False),encoding='utf8')

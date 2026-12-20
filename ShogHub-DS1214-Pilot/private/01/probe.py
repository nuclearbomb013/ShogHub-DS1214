from board import Board
import os,tempfile
start=os.getcwd()
with tempfile.TemporaryDirectory() as x,tempfile.TemporaryDirectory() as y:
    try:
        os.chdir(x)
        a=Board('example.db',{'X':[]})
        os.chdir(y)
        assert a.snapshot()['revision']==0
    finally:
        os.chdir(start)

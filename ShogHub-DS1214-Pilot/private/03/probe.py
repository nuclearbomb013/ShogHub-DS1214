import tempfile,os
from init_db import create
from joiner import arrive
with tempfile.TemporaryDirectory() as root:
    p=os.path.join(root,'demo.db')
    create(p)
    assert [arrive(p,1,k) for k in 'AAB']==['WAIT','DUP','BUILD']

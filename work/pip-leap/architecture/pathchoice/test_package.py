"""Confirm that packaging cannot change ranks. Fabricated temporary records never leave the temp folder."""
import choice
from choice import *
from package_paths import collect,validate,pack
from constraint import enrich,report
from test_oracle import synthetic
import tempfile
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO
import package_paths
def test() :
    with tempfile.TemporaryDirectory(prefix='fixture-only-')as temp:
        root=Path(temp).resolve()
        def new_path(k):return root/(k+'.json')
        def existing(w):
            return root/w.name
        lock=root/'Choice.json'
        lock.write_bytes(value(dict(locked=STARTS[4]-100,method=constants())))
        pin=digest(lock)
        with patch.multiple(choice,path_for=new_path,PLAN=lock,RECEIPTS=root),patch.multiple(package_paths,path_for=new_path,PLAN=lock):
            for j in SERIES:
                a,b=synthetic(j+2)
                a['slot']=str(j)+'a'
                b['slot']=str(j)+'b'
                new_path(a['slot']).write_bytes(value(a))
                with patch('choice.time.time',return_value=STARTS[j]+(5 if j!=7 else 950)):
                    rec=start_one(j,pin)
                    require(rec==start_one(j,pin))
                new_path(b['slot']).write_bytes(value(b))
                write_once(last(j),finish(j,pin))
            doc=enrich(report(9,pin));items=collect(doc)
            print(validate(pack(items)))
            require(doc['missing']==[7])
            wrong=payload(first(5));wrong['at']=STARTS[5]+920
            first(5).write_bytes(value(wrong))
            try:inspect(5,pin)
            except ValueError:pass
            else:raise ValueError('late accepted')
            require(digest(lock)==pin)
            print('Synthetic archive and timing only')
if __name__=='__main__':test()
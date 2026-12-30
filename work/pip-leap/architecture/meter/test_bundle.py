"""Check the user's extracted archive, including the two supplemental readers."""
from contextlib import redirect_stdout
import io,sys,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from publish import kit,chainproof,augment,sample
import verify as v

class FileLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=chainproof(augment(sample(),True),True)
        cls.encoded=kit(dict(cls.source))
        with zipfile.ZipFile(io.BytesIO(cls.encoded))as z:
            cls.parts={name:z.read(name)for name in z.namelist()}
        cls.table=v.read(cls.parts['Hashes.json'])
    def test_three_snapshots(self):
        for h in [1,3,6]:
            table=dict(self.table)
            for x in v.HOURS:
                if x>h:
                    for k in ('after','identical','fields'):table.pop(f'{k}-{x}.json')
            self.assertEqual(v.members(table),h)
    def test_all_required_files(self):
        for name in self.table:
            d=dict(self.table);del d[name]
            with self.subTest(missing=name),self.assertRaises(ValueError):v.members(d)
    def test_unknown_names(self):
        for name in ('../x.py','x.py','field_c.py','field-set.py','CON','nul.txt','/bad.py','extra.md',
                     'field_chain.py/','IDENTICAL-1.json','\\bad.json','after-4.json','file:stream',''):
            with self.subTest(k=name),self.assertRaises(ValueError):v.members(self.table|{name:'f'*64})
    def test_reject_bad_hash(self):
        for data in (None,False,0,'',{},[],56*'b',64*'B','x'*64):
            with self.assertRaises(ValueError):v.members(self.table|{'field_chain.py':data})
    def test_unknown_before_any_file_read(self):
        wrong=self.table|{'other.json':'1'*64}
        with patch.object(v,'raw',return_value=v.dump(wrong))as rd:
            with self.assertRaises(ValueError):v.replay()
            self.assertEqual(rd.call_count,1)
    def test_identical_reconstruction(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder).resolve()
            for k,b in self.parts.items():
                self.assertEqual(Path(k).name,k)
                with (p/k).open('xb')as f:f.write(b)
            with patch.object(v,'ROOT',p),redirect_stdout(io.StringIO())as capture:
                v.replay()
                self.assertIn('6 hours.',capture.getvalue())
                for k in ('field_chain.py','field_set.py','after-3.json','fields-6.json','identical-1.json'):
                    q=p/k;q.write_bytes(self.parts[k]+b' ')
                    with self.assertRaises(ValueError):v.replay()
                    q.write_bytes(self.parts[k])
    def test_standalone(self):
        with tempfile.TemporaryDirectory()as d:
            p=Path(d).resolve()
            v.members(self.table)
            for k,b in self.parts.items():(p/k).write_bytes(b)
            proc=subprocess.run([sys.executable,'-I','-B','verify.py'],cwd=p,capture_output=True,text=True,timeout=18)
            self.assertEqual(proc.returncode,0,proc.stderr[-175:])
            self.assertEqual(proc.stdout.count('Previously affected pool'),3)
    def test_cannot_remove_middle_window(self):
        d={k:b for k,b in self.table.items()if not k.endswith('-3.json')}
        with self.assertRaises(ValueError):v.members(d)
    def test_other_hash_type(self):
        for v0 in (0,False,[],None,{},'abc'):
            with self.assertRaises(ValueError):v.members(v0)
if __name__=='__main__':unittest.main()

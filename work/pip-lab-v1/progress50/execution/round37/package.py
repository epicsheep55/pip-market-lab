"""Reproducible kit. Smoke-test the extracted files with both trusted source paths."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
from zipfile import ZipInfo, ZipFile, ZIP_DEFLATED
import json, subprocess, sys

HERE=Path(__file__).resolve().parent
SOURCES={"Original":HERE.parents[4]/"outputs/crypto_consensus/data/entry_quotes.py",
         "Result":HERE.parents[1]/"steps/screen/candidate/data/entry_quotes.py"}
NAMES=("Corpus.json","Correction.md","InitialOriginal.json","InitialCandidate.json",
       "Original.json","Result.json","README.md","check.py","recheck.py","lifecycle.py")


def pack():
    payload=BytesIO()
    with ZipFile(payload,"w") as archive:
        for name in sorted(NAMES):
            info=ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            archive.writestr(info,(HERE/name).read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=9)
    return payload.getvalue()


def verify(buf):
    with TemporaryDirectory(dir=HERE) as folder:
        dest=Path(folder)
        with ZipFile(BytesIO(buf)) as archive:
            assert archive.testzip() is None and archive.namelist()==sorted(NAMES)
            for name in NAMES:
                data=archive.read(name)
                assert data==(HERE/name).read_bytes()
                (dest/name).write_bytes(data)
        for label,path in SOURCES.items():
            expected=json.loads((dest/(label+".json")).read_bytes())
            def run(program):
                out=subprocess.check_output([sys.executable,"-B","-I","-S",str(dest/program),
                    "--candidate",str(path),"--sha256",expected["source_sha256"]],cwd=folder,timeout=45)
                return json.loads(out)
            result=run("recheck.py")
            result["supplement"]=run("lifecycle.py")
            assert result==expected and not result["failures"]
            print(label,result["matched"],result["supplement"]["tested"])


if __name__=="__main__":
    assert sys.version_info[:2]==(3,12) and __debug__
    payload=pack()
    verify(payload)
    archive=HERE/"Regression.zip"
    if sys.argv[1:]==["--record"]:
        with archive.open("xb") as f:f.write(payload)
    assert archive.read_bytes()==payload
    print(len(payload),sha256(payload).hexdigest())

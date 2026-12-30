"""Read only the pinned PIP-426 plan, agreement, three tables and this audit's protocol."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/'ideas/round59'
PROTOCOL='82026698e616d12d0038bcefdc1519c4e039b164670df3bc68294b28de24a6c4'
PLAN='7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89'
PIN='8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb'

def verified(file,digest):
    raw=file.read_bytes()
    if sha256(raw).hexdigest()!=digest: raise ValueError('source changed '+file.name)
    return raw.decode('utf-8')

def load():
    """Tuple of list[dict[str,str]] for sales, reviews, accounts, plus Agreement dict."""
    verified(HERE/'Protocol.md',PROTOCOL)
    verified(SOURCE/'Plan.md',PLAN)
    agreement=json.loads(verified(SOURCE/'Agreement.json',PIN))
    tables=[]
    for key in ('Sales','Reviews','Accounts'):
        name=key+'.csv'
        text=verified(SOURCE/name,agreement['files'][name])
        reader=csv.DictReader(StringIO(text))
        data=list(reader)
        if (len(data)!=agreement['verified'][key] or len(set(reader.fieldnames))!=len(reader.fieldnames)
            or any(None in row or None in row.values() for row in data)):
            raise ValueError('shape '+name)
        tables.append(data)
    return (*tables,agreement)

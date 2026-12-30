"""Independent evidence checks against the frozen, public-only diagnostic."""
from pathlib import Path
from hashlib import sha256
import sys
import runpy
import json

HERE=Path(__file__).resolve().parent
PINS={
    'Scope.md':'212828ce00d598938ec308451e2c3ca103e4a9ae9542a54d925abde05e089ba0',
    '../../operator/Protocol.md':'61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb',
    '../../cost_shadow/Result.json':'2cb2b0feb7f1527546cf7f52935f0d939f007777a69f57dcdcc150b9cbb4075a',
    'residual/schema.py':'847bfcbc3773af539b840a2d97f8ca6a20bda41cd678efd433b911711f8cdc47',
    'residual/overlap.py':'33a1eb606806e231fe7a88ba4b8725d4964ee52f5287fc259773d3728a61aff8',
    'critic/integration.py':'c50c9e927611825feec1ac9df8a81b38d90e8a67aec92f7b11efb731adfcacde',
    'critic/Agreement.json':'8fe5a0ee3da2b7da00963a17535cf4c1916a5ee18fa8c76e8fc1cb0cb71e4818',
    'paper.py':'e07629142593450067c418c8ab41d0a5ae80a5a06167a9894d7bdabd3b83dc17',
    'interval.py':'a91512816d3584fcf966f2e798dfd5ba83930d5dae6d44cd3cb053245aa017a3',
}


def read(name):
    return json.loads((HERE/name).read_bytes())


def call(file,method):
    return runpy.run_path(str(HERE/file))[method]()


def checks():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    for name,pin in PINS.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    schema=call('residual/schema.py','proof')
    overlap=call('residual/overlap.py','witnesses')
    assert schema==read('residual/Schema.json')
    assert overlap==read('residual/Overlap.json')
    critic=call('critic/integration.py','verify')
    review=call('paper.py','examples')
    slots=call('interval.py','check_cases')
    return {'first':slots['checked_first'],'malformed_sets':slots['malformed_sets'],
            'numerical_test':review,'independent_check':critic,
            'synthetic_aggregate_cases':overlap['synthetic_row_sets'],
            'malformed_aggregate_cases':overlap['malformed_rejected']}

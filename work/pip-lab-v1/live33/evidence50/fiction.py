"""Invented handoff records. No credentials, prices, observations or executable instructions."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256

D=Path(__file__).resolve().parent

def close_case():
    return dict(mode='fictional',rule='fixed-A',frozen_at=1100,signal_at=1200,
                source_unseen=True,eligible_rule=True,independent=True,profile='paper8',
                case_id='example-A',already_counted=False,entry_at=1201,entry_units=993,
                debit=501600,entry_confirmed=True,expected_exit_at=98401,exit_at=98401,
                exit_units=993,exit_confirmed=True,credit=485774,reviewed_at=98402,
                costs_verified=True,exit_case='example-A',rule_at_exit='fixed-A')

def inputs():
    base=run_path(str(D.parents[1]/'progress50/evidence/round59/fiction.py'))['example']()
    return dict(mode='fictional',receipt=base,source='record',retained=True,reviewed=True,
                providers='fresh',demand='required',response='usable',earlier_pair=False,
                market_review=True,pair_review=True,cost_review=True,
                paper=close_case())

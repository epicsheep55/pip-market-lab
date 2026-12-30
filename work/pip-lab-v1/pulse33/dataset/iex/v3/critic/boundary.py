"""Separate observation about HTTP whitespace. No imports of the candidate."""
from email.parser import Parser
from pathlib import Path
from runpy import run_path


def check():
    here = Path(__file__).resolve().parent
    lib = run_path(str(here/'verify.py'))
    program = lib['_compile'](here.parent/'Candidate.txt',lib['PIN'])
    admitted = []
    for value in ('identity\t','identity\u00a0','gzip\u00a0'):
        reply = lib['_Response'](lib['Q'])
        reply.headers = Parser().parsestr(
            'Content-Type: application/json\r\nContent-Length: 13\r\nContent-Encoding: '
            +value+'\r\n\r\n')
        state,result = lib['_call'](program,[reply,lib['_Response'](lib['N'])])
        lib['_demand'](reply.headers.get_all('Content-Encoding')==[value],'parser_changed_token')
        allowed = 'unavailable' not in result['quotes']
        lib['_demand'](state.sends==1+int(allowed),'unexpected_sends')
        admitted.append(allowed)
    lib['_demand'](admitted==[True,True,False],'changed_whitespace')
    return dict(cases=len(admitted),tab_allowed=admitted[0],nonbreaking_space_allowed=admitted[1],
                gzip_allowed=admitted[2],network_calls=0)

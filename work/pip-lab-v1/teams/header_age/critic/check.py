"""Independent PIP-109 timestamp oracle. Reads source bytes, never executes them."""
import json,re,sys
from hashlib import sha256
from pathlib import Path
from datetime import datetime,timedelta,timezone
from email.utils import parsedate_to_datetime,format_datetime

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
source=HERE.parents[2]/'entry_clock/boundary3/scratch/live/exchange.py'
def digest(b):return sha256(b).hexdigest()
S='a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11'
scope='3159fdabb7d630f873611b99be55b9bbcb4f07b175dd96518d920826b132d09c'
assert digest((HERE/'Scope.md').read_bytes())==scope
raw=source.read_bytes()
assert digest(raw)==S
parts=raw.decode('utf8').splitlines()
anchors={45:'0 <= int(response.headers.get("age", 0)) <= age',46:'parsedate_to_datetime(response.headers["date"]).timestamp()',
 47:'-5 <= time.time() - at <= age',49:'async for chunk',52:'return json.loads',141:'age=10'}
for n,fragment in anchors.items():assert fragment in parts[n-1]
zero=datetime(2024,1,1,tzinfo=timezone.utc)
def provider(seconds):return format_datetime(zero+timedelta(seconds=seconds),usegmt=True)
d=provider(0)
def oracle(text,age,offset=0,now_ms=0):
    # For naive input, stipulate an offset. Never call timestamp on a naive datetime.
    record={'age_text':age,'date_text':text,'wall_offset_ms':now_ms,
            'age_unsigned_digits':bool(age is not None and re.fullmatch('[0-9]+',age)),
            'accepted':False}
    try:
        seconds=int(age) if age is not None else 0
        if text is None:return record
        dt=parsedate_to_datetime(text)
        naive=dt.tzinfo is None
        if naive:dt=dt.replace(tzinfo=timezone(timedelta(hours=offset)))
        stamp_ms=int((dt-zero).total_seconds()*1000)
        diff=now_ms-stamp_ms
        record.update(age_seconds=seconds,naive=naive,assumed_zone_hours=offset if naive else None,
                      date_age_ms=diff,canonical_utc=(not naive and format_datetime(dt.astimezone(timezone.utc),usegmt=True)==text),
                      accepted=(0<=seconds<=10 and -5000<=diff<=10000))
    except (TypeError,ValueError,OverflowError):pass
    return record
headers={}
def case(label,expected,*args):
    v=oracle(*args)
    assert v['accepted']==expected,(label,v)
    headers[label]=v
case('canonical',True,d,'0')
case('date_missing',False,None,'0')
case('date_too_old',False,provider(-10),'0',0,1)
case('date_age_exactly_10s',True,provider(-10),'0')
case('date_5s_ahead',True,provider(5),'0')
case('date_5s_1ms_ahead',False,provider(5),'0',0,-1)
case('wrong_weekday',True,d.replace('Mon','Sun'),'0')
case('trailing_text',True,d+' other','0')
case('utc_alias',True,d[:-3]+'UTC','0')
for label,value in [('no_zone',d[:-4]),('unknown_zone',d[:-3]+'XYZ'),('minus_zero',d[:-3]+'-0000'),
                    ('joined_if_delivered_as_text',d+', '+provider(3))]:
    case(label+'_utc',True,value,'0',0)
    case(label+'_plus_one',False,value,'0',1)
    assert headers[label+'_utc']['naive'] and headers[label+'_plus_one']['date_age_ms']==3600000
for label,value,expected in [('missing',None,True),('explicit_zero','0',True),('ten','10',True),('eleven','11',False),
                            ('signed','+1',True),('minus_zero','-0',True),('underscore','1_0',True),
                            ('fraction','1.0',False),('comma','1,0',False),('negative','-1',False),('empty','',False)]:
    case('age_'+label,expected,d,value)
assert headers['age_missing']['age_seconds']==headers['age_explicit_zero']['age_seconds']
by_age=[]
def elapsed(label,date_ms,age_ms,body_ms,extra_ms,wall_delta_ms):
    assert -5000<=date_ms<=10000 and 0<=age_ms<=10000
    body=max(date_ms,age_ms)+body_ms
    final=body+extra_ms
    by_age.append(dict(label=label,header_date_age_ms=date_ms,header_age_ms=age_ms,body_duration_ms=body_ms,
                       subsequent_elapsed_ms=extra_ms,wall_date_age_at_end_ms=date_ms+wall_delta_ms,
                       projected_body_age_ms=body,projected_final_age_ms=final))
    return body,final
assert elapsed('age_alone_binds',0,10000,1,0,1)==(10001,10001)
assert elapsed('date_alone_binds',9900,0,101,0,101)==(10001,10001)
assert elapsed('age_crosses_after_body',0,9000,900,101,1001)==(9900,10001)
assert elapsed('backward_wall_clock',9850,9000,100,200,-500)==(9950,10150)
assert elapsed('same_age_not_additive',9000,9000,200,300,500)==(9200,9500)
assert elapsed('exact_final_boundary',9000,6000,250,750,1000)==(9250,10000)
report=dict(method_sha256=scope,source_sha256=S,source_line_anchors=list(anchors),
            oracle_sha256=digest(Path(__file__).read_bytes()),header_controls=len(headers),
            elapsed_controls=len(by_age),headers=headers,elapsed=by_age,
            assumptions='Input strings are hypothetical values reaching the parser. Naive dates use stipulated fixed offsets. Projected age uses max(Date age, Age) plus elapsed time. No live clock or provider observation.',
            limits='Pure algebra and standard library parsing. No app execution or HTTP header normalization tests.')
data=(json.dumps(report,indent=2,sort_keys=True)+'\n').encode()
p=HERE/'Receipt.json'
if p.exists():assert p.read_bytes()==data
else:
    with p.open('xb')as f:f.write(data)
print('PASS',len(headers),len(by_age),digest(data))

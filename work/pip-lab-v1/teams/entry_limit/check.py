"""Pinned source inspection and independent clock arithmetic only. No application imports."""
from pathlib import Path
import ast, hashlib, json, sys
assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
SRC=LAB/'entry_clock/boundary3/scratch'
SOURCE={
    'live/exchange.py':'a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11',
    'live/routes.py':'28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047',
    'live/orders.py':'ebc9913aafb596002dd503f3ac0d75b8d39a1e9d609cc529cd43502b25be1dee',
    'live/session.py':'04a6460617d5530a12dcc7ee2c3ca9eb9528f19998dcc12725d205957d320ac6',
    'live/preflight.py':'378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7',
    'live/admission.py':'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
    'data/feeds.py':'46861352a027baf4e3cc9ce306a3cdf8c3bccf65545288e64b8b97a51e8a1596',
    'data/gmgn.py':'17a0f1f5f4f98bd738c26511d3fa51e9427c38935413ea53397422a0eb71b5c4',
    'agents/common.py':'5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1',
    'agents/proof.py':'74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b',
    'tests/test_entry_refresh.py':'8c7fb0b60588aebc928dfac77a402f96c78ba2422e700962c56934d23381a868',
    'core/models.py':'b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a'}
prior='85931347d3dcf9220bfeac6f54f58d1da4cfce2f092e760c1b750f24dfeea1fc'
scope='80efa963c761ae19d98f62fd313112ac5da66549a96817c6f24871aae7b9146f'
sha=lambda x:hashlib.sha256(x).hexdigest()
def pin(path,digest):
    assert path.resolve()==path and path.is_file()
    b=path.read_bytes()
    assert sha(b)==digest,path.name
    return b.decode('utf-8-sig')
pin(HERE/'Scope.md',scope)
older=pin(HERE.parent/'entry_time_review/README.md',prior)
assert '750 ms' in older and '1.5 seconds from the original start' in older
code={name:pin(SRC/name,sig)for name,sig in SOURCE.items()}
matches={}
def anchors(f,spec):
    lines=code[f].splitlines()
    for i,term in spec.items():assert term in lines[i-1],(f,i,term)
    matches[f]=list(spec)
anchors('live/exchange.py',{36:'timeout(6)',38:'no-cache',45:'headers.get("age", 0)',46:'headers["date"]',
    47:'-5 <= time.time() - at <= age',49:'async for chunk',52:'return json.loads',141:'age=10',152:'return parse_build',
    208:'started = time.time()',211:'observed_at, started, 90',213:'timeout(22)',214:'await rpc.mint_info',
    224:'asyncio.gather',226:'entry=True',227:'route.token_program',228:'time.time(), 30',229:'25_000',
    232:'validate_route_price',238:'order.audited_pool',240:'>= order.observed_at',242:'route.candidate_pools',
    245:'reverse = await',248:'reverse.candidate_pools',253:'Decimal(".95")',258:'validate_route_price',260:'await preflight',
    262:'fresh(started, time.time(), 20)',263:'time.time(), 30',265:'check_debit',267:'return Checked'})
anchors('live/routes.py',{70:'class Route',77:'candidate_pools',347:'def parse_build',383:'return Route('})
anchors('data/feeds.py',{890:'"no-cache"',894:'cooldown',898:'timeout(5)',916:'now = time.time()',921:'get_list("date")',
    922:'get_list("age")',923:'len(stamps) != 1',928:'format_datetime',931:'date > now',935:'max(age, now - date)',
    944:'min(now - age, date)',1058:'entry=True',1061:'_deepest_quotes',1335:'len(held) != 1',1341:'quote_times'})
anchors('data/gmgn.py',{54:'timeout=4.0'})
anchors('live/preflight.py',{351:'timeout(12)'})
anchors('live/session.py',{242:'stop_requested',350:'time.time(), 30',356:'time.time(), 30',369:'actual == order',376:'30)',
    384:'all(fresh',412:'batch == self.last_scan',414:'self.last_scan = batch',415:'now, 30',419:'"approved"',
    479:'await self.next_order',485:'await check_order',499:'await submit'})
anchors('live/admission.py',{27:'TTL = 30',200:'signals.get("cycle")',241:'observed_at, now, 90',245:'scan["approved"]',
    249:'decision.approved',261:'ballot_hash = fingerprint',263:'verified.approved',284:'signals["at"]',287:'QUOTE_TTL',
    294:'scan["market_at"]',301:'ballot_hash=ballot_hash'})
anchors('live/orders.py',{280:'checked.order == order',297:'checked.started, now, 20',298:'checked.reference_at, now, 30',
    299:'90 if order.buy',301:'all(fresh',311:'await recheck',314:'verify_times',315:'VersionedTransaction',
    321:'journal.reserve',324:'await recheck',329:'verify_times',330:'await _broadcast'})
anchors('agents/common.py',{39:'0 <= now - stamp <= limit'})
anchors('agents/proof.py',{9:'QUOTE_TTL = 60',69:'<= 12'})
anchors('tests/test_entry_refresh.py',{74:'test_same_older_reply',76:'older than the price',78:'missing_or_invalid',109:'test_cooldown',
    130:'test_late_result',139:'test_cancel',141:'CancelledError',142:'len(self.calls),1'})
anchors('core/models.py',{18:'MAX_AGE'})
def node(file,name):
    return next(t for t in ast.parse(code[file]).body if getattr(t,'name',None)==name)
def fields(f,name):return [t.target.id for t in node(f,name).body if isinstance(t,ast.AnnAssign)]
route_fields=fields('live/routes.py','Route')
assert route_fields==['swap','out_amount','minimum','lookups','impact','setup','candidate_pools','token_program','plan']
checked_fields=fields('live/exchange.py','Checked')
assert checked_fields==['prepared','minimum','decimals','started','reference','order','reference_at','token_program','reverse_minimum','reference_usd']
for func,target in [('_get','json.loads'),('route_for','parse_build'),('check_order','Checked')]:
    returns=[t.value for t in ast.walk(node('live/exchange.py',func))if isinstance(t,ast.Return)]
    assert len(returns)==1 and ast.unparse(returns[0].func)==target
assert not any('monotonic' in ast.unparse(n)for n in ast.walk(node('live/exchange.py','check_order')) if isinstance(n,ast.Call))

# Independent relative-clock arithmetic, milliseconds. Start lies on a whole UTC second.
checks=[]
def test(label,predicate):
    assert predicate,label
    checks.append(label)
def budget(at,done):return 0<=at<1500 and at<=done<=min(at+750,1500)
def age(stamp,when,limit):return 0<=when-stamp<=limit
def dex(stamp,age_ms,receipt):
    if stamp is None or stamp>receipt or age_ms<0:return None
    return min(stamp,receipt-age_ms)
def build(date,age_at_headers,headers,finish):
    assert date%1000==0 and age_at_headers%1000==0
    assert -5000<=headers-date<=10000 and 0<=age_at_headers<=10000
    # Date alone proves expiry in the primary counterexample. Other examples also
    # show how a supplied Age could grow while the body is being read.
    return dict(header_ms=headers,date_ms=date,age_header_ms=age_at_headers,finish_ms=finish,
                date_age_ms=finish-date,elapsed_age_ms=age_at_headers+finish-headers)
pair=[build(0,0,250,1200),build(-9000,0,250,1200)]
test('Both headers admitted. Identical unmodified route data stipulated.',all(h['header_ms']-h['date_ms']<=10000 for h in pair))
test('Same in-budget finish yields opposite date freshness',budget(750,1200) and [h['date_age_ms']<=10000 for h in pair]==[True,False])
test('An old representation can expire while streaming',build(-9000,0,250,1001)['date_age_ms']==10001)
test('A ten-second Age can have zero slack',build(0,10000,250,251)['elapsed_age_ms']==10001)
test('Forward header Date tolerance permits future values',build(5000,0,250,1200)['date_age_ms']<0)
test('Original fresh older DEX and newer second DEX can coexist',age(dex(-2000,0,750),750,30000) and dex(-2000,0,750)<-1000<=dex(1000,0,1200))
test('Same Date and Age may repeat the refusal',dex(-2000,0,1200)<-1000)
test('An advanced Date does not overcome a larger Age',dex(1000,3000,1200)==-1800)
test('Equality meets chronology only',dex(-1000,0,1200)==-1000)
test('Missing or future Date cannot supply chronology',dex(None,0,1200) is None and dex(2000,0,1200) is None)
test('Budget equality and 1 ms overflow',budget(750,1500) and not budget(750,1501) and not budget(749,1500))
test('Elapsed time compresses the allowance',budget(1499,1500) and not budget(1499,1501) and not budget(1500,1500))
test('Original start includes mint and concurrent waits',not budget(1450,1550))
test('Stalled wall clock cannot excuse monotonic overrun',not budget(750,1501) and 1200-750<=750)
test('Wall reversal invalidates chronology despite short monotonic span',budget(750,1200) and 700<750)
test('A new mark cannot renew a 20-second preparation',age(1000,20001,30000) and not age(0,20001,20000))
test('Later deadlines do not promise spare time',1500+6000+12000==19500 and 19500+501>20000)
# An admissible first mark makes a soon-expiring 90s price impossible on a stable clock.
test('90s observation cannot expire in this short interval on a stable clock',30000+1500<90000)
proposal=dict(first_receipt=750,first_dex=dex(-29000,30000,750),voted_observation=-29000,
              published=-28990,second_receipt=1200,second_dex=dex(1000,0,1200))
test('Old mark can be 30s old while the vote is younger',proposal['first_dex']==-29250 and proposal['first_dex']<proposal['voted_observation'])
test('Approval clock can expire in 450ms',age(-28990,750,30000) and not age(-28990,1200,30000) and age(-29000,1200,90000))
test('A held mark can independently expire',age(-29000,750,30000) and not age(-29000,1200,30000))
test('A sixty-second preview can independently expire',age(-59000,750,60000) and not age(-59000,1200,60000))
test('A reserved attempt can cross the later time limit',age(0,19990,20000) and not age(0,20010,20000))
# Negative controls against a budget-and-price-only test. These synthetic events
# change no observed price. This is a logical model, not an app or transport test.
def evidence_counterexample(event=None,at=1050):
    timeline=[(750,'older'),(1200,'finish')]
    if event:timeline.append((at,event))
    flags=dict(cancelled=False,stopped=False,same_ballot=True,eligible=True,provider_ready=True,matching_route=True)
    markers={'cancel':('cancelled',True),'stop':('stopped',True),'ballot_change':('same_ballot',False),
             'revocation':('eligible',False),'backoff':('provider_ready',False),'pool_mismatch':('matching_route',False)}
    for tick,what in sorted(timeline):
        if what in markers:
            k,v=markers[what];flags[k]=v
        elif what=='finish':
            only_clocks=budget(750,tick) and dex(-2000,0,750)<-1000<=dex(1000,0,tick)
            blocker=next((k for k,v in flags.items() if v==(k in ('cancelled','stopped'))),None)
            return dict(event=event,at_ms=at if event else None,clock_and_price_match=only_clocks,distinct_blocker=blocker)
controls=[evidence_counterexample()]
test('Logical timing control has no injected veto',controls[0]['distinct_blocker'] is None)
for event,at,field in [('cancel',1199,'cancelled'),('stop',900,'stopped'),('ballot_change',900,'same_ballot'),
                       ('revocation',1100,'eligible'),('backoff',745,'provider_ready'),('pool_mismatch',745,'matching_route')]:
    example=evidence_counterexample(event,at)
    controls.append(example)
    test(event+' is not determined by a new price',example['clock_and_price_match'] and example['distinct_blocker']==field)
grid=0
for start in range(1501):
    allowed=max(0,min(750,1500-start))
    for duration in (1,2,249,250,449,450,749,750,751):
        assert budget(start,start+duration)==(duration<=allowed)
        grid+=1
result=dict(verdict='Insufficient forward timing evidence. The supplied copy performs one DEX read and no second read.',
            scope_sha256=scope,prior_review_sha256=prior,checker_sha256=sha(Path(__file__).read_bytes()),
            source_sha256=SOURCE,pinned_line_count=sum(map(len,matches.values())),pinned_lines=matches,
            route_fields=route_fields,checked_fields=checked_fields,synthetic_case_count=len(checks),synthetic_cases=checks,
            grid_count=grid,forward_date_counterexample_ms=pair,approval_counterexample_ms=proposal,independent_vetoes=controls,
            limits='Text, syntax and synthetic millisecond arithmetic only. No actual headers, route, app imports, cancellation runtime or approval replay.')
payload=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
target=HERE/'Receipt.json'
if target.exists():assert target.read_bytes()==payload
else:
    with target.open('xb')as stream:stream.write(payload)
print(len(SOURCE),result['pinned_line_count'],len(checks),grid,sha(payload))

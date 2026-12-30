"""Trial03 public Order only. Optional diagnostics at the original exception boundary.

The trusted lab loader verifies sources before bind(). The caller must pass the original
exception immediately, before changing the response. No retry, parser, transport or clock.
Only local fixed strings can leave this module.
"""
from decimal import Decimal, localcontext
from hashlib import sha256


def unknown():
    return dict(detail='unknown',impact_source='unknown',sign='unknown',band='unknown')


def _record(group,detail,source='unknown',sign='unknown',band='unknown'):
    return (group,detail,source,sign,band)


def _format(saved,side,coarse):
    if saved is None or type(coarse) is not str or type(side) is not str or side not in ('entry','sale'):
        return unknown()
    prefix='entry_' if side=='entry' else 'exit_'
    group,why,source,sign,band=saved
    if group=='price_band':
        if coarse!=group: return unknown()
    elif group in ('candidate_split','bridge_split'):
        edge=group.split('_')[0]
        suffix=('bad_bps','alternatives3','alternatives_other','both3','both_other','malformed','unknown')
        if coarse!=prefix+'split_refused' and coarse not in {prefix+edge+'_'+s for s in suffix}:
            return unknown()
    elif coarse!=prefix+group:
        return unknown()
    return dict(detail=why,impact_source=source,sign=sign,band=band)


def _observed(data,key,magnitude):
    """Only for a field the parser already consumed in the throwing predicate."""
    raw=data[key]
    if key=='priceImpactPct':
        if type(raw) is not str or not 0<len(raw)<=40: return None
        with localcontext(prec=48):
            signed=Decimal(raw)*100
    elif type(raw) in (float,int,Decimal):
        signed=raw if type(raw) is Decimal else Decimal(str(raw))
    else:
        return None
    if not signed.is_finite(): return None
    value=signed.copy_abs()
    if not Decimal(1)<value<=100: return None
    if type(magnitude) is Decimal:
        if magnitude!=value: return None
    elif type(magnitude) not in (float,int) or float(value)!=magnitude:
        return None
    sign='negative' if signed.is_signed() else 'positive'
    band=('gt1_le2' if value<=2 else 'gt2_le5' if value<=5 else
          'gt5_le10' if value<=10 else 'gt10_le100')
    return sign,band


def _over(scope,detail):
    data=scope['data']
    if type(data) is not dict: return None
    if detail=='dual_impact_limit':
        over=[(k,scope[n]) for k,n in [('priceImpact','primary'),('priceImpactPct','alternate')]
              if scope[n]>1]
    else:
        key='priceImpact' if 'priceImpact' in data else 'priceImpactPct'
        over=[(key,scope['exact'] if detail=='exact_decimal_limit' else scope['impact'])]
    parts=[_observed(data,key,value) for key,value in over]
    if not parts or None in parts: return None
    sign,band=parts[0]
    if len(parts)==2:
        sign=sign if parts[1][0]==sign else 'mixed'
        band=band if parts[1][1]==band else 'unknown'
    return _record('impact',detail,'both' if len(parts)==2 else over[0][0],sign,band)


def _classify(name,line,s,parent,malformed):
    if name=='receive':
        if not malformed and line==562: return _record('unexpected_fields','receipt_envelope_refused')
        if not malformed: return None
        if line==563:
            if s['data'].get('inputMint')!=s['src']: return _record('malformed','receipt_input_asset_mismatch')
            if s['data'].get('outputMint')!=s['dst']: return _record('malformed','receipt_output_asset_mismatch')
        if line==564: return _record('malformed','receipt_units_invalid')
        if line==565: return _record('malformed','receipt_bps_missing')
        if line==566:
            if s['raw']!=s['self'].next: return _record('malformed','receipt_input_units_mismatch')
            if s['nominal']<s['minimum']: return _record('malformed','receipt_minimum_above_nominal')
            return _record('malformed','receipt_bps_invalid')
        return None
    if malformed:
        return _record('malformed','route_structure') if name in ('_route','_reject_split_detour') else None
    if name=='_order_measure':
        if line==41: return _record('unexpected_fields','unexpected_transaction_or_account')
        d=s['data']
        if type(d) is not dict: return None
        if line==44:
            if d.get('errorCode') is not None: return _record('route_refused','provider_code')
            if d.get('error'): return _record('route_refused','provider_error')
            if d.get('errorMessage'): return _record('route_refused','provider_message')
            if d.get('router')!='metis': return _record('route_refused','unsupported_router')
            if d.get('swapMode')!='ExactIn': return _record('route_refused','unsupported_mode')
        if line==47:
            if d.get('inputMint')!=s['src']: return _record('asset_or_amount','input_asset_mismatch')
            if d.get('outputMint')!=s['dst']: return _record('asset_or_amount','output_asset_mismatch')
            if d.get('inAmount')!=str(s['raw']): return _record('asset_or_amount','input_units_mismatch')
        if line==55:
            b=s['bps']
            if type(b) is not int or not 0<=b<=75: return _record('slippage','reported_bps_invalid')
            return _record('slippage','minimum_out_of_bounds')
    if name=='_raw' and line==92:
        target={('_order_measure',48):'nominal_units_invalid',('_order_measure',49):'minimum_units_invalid',
                ('_route',266):'hop_input_invalid',('_route',267):'hop_output_invalid',
                ('_reject_split_detour',148):'detour_units_invalid'}.get(parent)
        if target: return _record('invalid_amount',target)
    if name=='_impact':
        if line==104:
            why='legacy_invalid' if 'priceImpactPct' in s['data'] else 'impact_absent'
            return _record('impact_unknown',why)
        if line in (110,116): return _record('impact_unknown','impact_invalid')
        if line==114: return _over(s,'exact_decimal_limit')
    if name=='_match_impacts':
        if line==69: return _over(s,'dual_impact_limit')
        if line==74: return _record('impact_unknown','impact_fields_disagree')
    if name=='_leg':
        if line==156: return _over(s,'impact_limit')
        if line==154: return _record('impact_unknown','impact_invalid')
        if line==164: return _record('price_band','market_price_limit')
    if name=='_route':
        if line==205: return _record('route_refused','missing_or_unsupported_plan')
        if line==222: return _record('response','unsupported_detour_shape')
        if line==228: return _record('response','unsupported_detour_hop')
        if line==236: return _record('fee_invalid','fee_fields_invalid')
        if line==255:
            group='candidate_split' if s['audited'] else 'bridge_split'
            return _record(group,group+'_refused')
        if line==259:
            if s['portions']: return _record('wrong_pool','second_audited_portion')
            if s['pool']!=s['c'].pair: return _record('wrong_pool','pool_key_mismatch')
            return _record('wrong_pool','venue_label_mismatch')
        if line==261: return _record('bridge','bridge_pool_invalid')
        if line==264: return _record('bridge','bridge_venue_invalid')
        if line==280:
            if not 0<s['credit']<2**64: return _record('route_refused','hop_credit_invalid')
            if s['routed']!=s['debit']: return _record('route_refused','hop_input_mismatch')
            return _record('route_refused','hop_allocation_invalid')
        if line==284:
            why='unused_hop' if s['index']!=len(s['items']) else 'net_output_mismatch'
            return _record('route_refused',why)
        if line==290:
            if s['bridge_issue']=='unsupported SOL bridge': return _record('bridge','bridge_label_refused')
            if s['bridge_issue']=='unsupported intermediate asset': return _record('response','accounted_detour_refused')
    if name=='_reject_split_detour':
        if line in (130,140,146): return _record('response','unsupported_split_detour')
        if line==143:
            why='pool_key_mismatch' if s['pool']!=s['c'].pair else 'venue_label_mismatch'
            return _record('wrong_pool',why)
        if line==157: return _record('route_refused','detour_accounting')
        if line==158: return _record('response','accounted_detour_refused')
    if name=='_request':
        if line==101: return _record('response','nonobject_reply')
        if line==85: return _record('stale_or_invalid','header_clock_or_size')
        if line==95: return _record('stale_or_invalid','completion_clock')
        if line==123: return _record('unavailable','request_or_decode_failed')
    return None


class _Once:
    """Per attempted pair, never shared. A missing first diagnosis cannot be backfilled."""
    def __init__(self,probe):
        self._probe=probe
        self._captured=False
        self._side=None
        self._saved=None

    def note(self,exc,*,side):
        if self._captured: return
        self._captured=True
        if type(side) is str and side in ('entry','sale'):
            self._side=side
            self._saved=self._probe._capture(exc,side)

    def result(self,coarse):
        return _format(self._saved,self._side,coarse)


class _Probe:
    def __init__(self,route,receive):
        lib=route._route.__globals__
        self._codes={fn.__code__:fn.__name__ for fn in (
            route._leg,route._order_measure,route._match_impacts,route._raw,route._impact,
            route._route,lib['_reject_split_detour'],lib['_request'])}
        self._types=(route.Unavailable,lib['_BridgeMismatch'])
        self._asset=route.USDC
        self._endpoint=route.QUOTE
        if receive is not None:
            code=receive.__code__
            offsets=tuple((start,end,n-code.co_firstlineno if n is not None else None)
                          for start,end,n in code.co_lines())
            layout=(code.co_code,code.co_consts,code.co_names,code.co_varnames,code.co_exceptiontable,offsets)
            if (receive.__name__!='receive' or receive.__globals__['route'] is not route
                    or sha256(repr(layout).encode()).hexdigest()!=
                    '484988450c448e5581f960111dd3c5132ebf623fb21ce8f403b425d8371878f2'):
                raise ValueError('unsupported receipt helper')
            self._codes[code]='receive'

    def first(self):
        return _Once(self)

    def __call__(self,exc,*,side,coarse):
        one=self.first()
        one.note(exc,side=side)
        return one.result(coarse)

    def _capture(self,exc,side):
        # Only the active failure can be observed. Do not inspect caller locals or save a frame.
        try:
            malformed=type(exc) in (TypeError,KeyError,ValueError,AttributeError,OverflowError)
            if not malformed and type(exc) not in self._types: return None
            trace=exc.__traceback__
            parent=None
            origin=None
            count=0
            while trace is not None:
                count+=1
                if count>40: return None
                code=trace.tb_frame.f_code
                name=next((v for k,v in self._codes.items() if k is code),None)
                if name is not None:
                    scope=trace.tb_frame.f_locals
                    if name=='receive':
                        if scope.get('kind')!=side or scope['self'].method!='Order': return None
                        site=trace.tb_lineno-code.co_firstlineno+541
                        if site in {562,563,564,565,566}:
                            return _classify(name,site,scope,origin,malformed)
                    if name=='_leg' and scope.get('method')!='Order': return None
                    if name in ('_leg','_order_measure','_route'):
                        a,b=scope['src'],scope['dst']
                        if type(a) is not str or type(b) is not str: return None
                        if (a==self._asset)!=(side=='entry') or (b==self._asset)!=(side=='sale'): return None
                    if name=='_request' and (scope.get('url')!=self._endpoint or scope.get('method')!='GET'):
                        return None
                    if name=='_request' and not origin: return None
                    if name=='_impact' and (not origin or origin[0] not in ('_order_measure','_match_impacts')):
                        return None
                    if name=='_reject_split_detour' and (not origin or origin[0]!='_route'):
                        return None
                    if name=='_match_impacts':
                        d=scope['data']
                        if type(d) is not dict: return None
                        a,b=d.get('inputMint'),d.get('outputMint')
                        if (type(a) is not str or type(b) is not str or not a or not b
                                or a!=a.strip() or b!=b.strip()): return None
                        if (a==self._asset)!=(side=='entry') or (b==self._asset)!=(side=='sale'): return None
                    parent=origin
                    origin=name,trace.tb_lineno
                    if trace.tb_next is None:
                        return _classify(*origin,scope,parent,malformed)
                trace=trace.tb_next
        except Exception:
            return None
        return None


def bind(route,*,receive=None):
    """Use only with the original pinned routing/control dispatcher and trial03 data modules."""
    return _Probe(route,receive)

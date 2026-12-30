"""Stream an approved results file, comparing the independent contract account by account."""
import json
from collections import Counter
def need(ok,why='bad results container'):
    if not ok:raise ValueError(why)
def unique(items):
    obj=dict(items)
    need(len(obj)==len(items),'duplicate JSON key')
    return obj
def invalid(_):
    raise ValueError('nonfinite JSON')
class Stream:
    def __init__(self,f):
        self.f=f
        self.buf=''
        self.at=0
        self.done=False
        self.decoder=json.JSONDecoder(object_pairs_hook=unique,parse_constant=invalid)
    def extend(self):
        x=self.f.read(65536)
        self.done=not x
        self.buf=self.buf[self.at:]+x
        self.at=0
        need(len(self.buf)<=16_000_000,'oversized aggregate element')
    def peek(self):
        while True:
            while self.at<len(self.buf) and self.buf[self.at] in ' \n\r\t':
                self.at+=1
            if self.at<len(self.buf):return self.buf[self.at]
            if self.done:return ''
            self.extend()
    def take(self,ch):
        need(self.peek()==ch)
        self.at+=1
    def value(self):
        need(self.peek())
        while True:
            try:x,i=self.decoder.raw_decode(self.buf,self.at)
            except json.JSONDecodeError:
                if self.done:raise ValueError('truncated or invalid JSON') from None
                self.extend()
                continue
            if not self.done and i==len(self.buf):
                self.extend()
                continue
            self.at=i
            return x
    def keys(self):
        self.take('{')
        seen=set()
        if self.peek()=='}':
            self.take('}')
            return
        while True:
            key=self.value()
            need(type(key)is str and key not in seen,'duplicate or nonstring key')
            seen.add(key)
            self.take(':')
            yield key
            if self.peek()=='}':
                self.take('}')
                return
            self.take(',')
def same(want,got,prefix='contract'):
    need(type(want) is type(got),prefix+' type')
    if type(want)is dict:
        for k,v in want.items():
            need(k in got,prefix+'/'+k+' absent')
            same(v,got[k],prefix+'/'+k)
    elif type(want)is list:
        need(len(want)==len(got),prefix+' length')
        for i,x in enumerate(want):same(x,got[i],prefix+'/'+str(i))
    else:need(want==got,prefix+' mismatch')
def match(f,summary,simulate):
    s=Stream(f)
    counts=Counter()
    required={'accounts','passives','checks'}
    for section in s.keys():
        if section not in required:
            s.value()
            continue
        required.remove(section)
        if section=='checks':
            same(summary['checks'],s.value())
            counts['decision_checks']=1
            continue
        expected=set(summary[section])
        for name in s.keys():
            need(name in expected,'unknown account key')
            expected.remove(name)
            actual=s.value()
            computed=simulate(section,name)
            same(computed,actual,section+'/'+name)
            counts[section]+=1
            counts['trades']+=computed['bought']
            counts['priced']+=computed['sold']
            counts['unresolved']+=computed['bought']-computed['sold']
            counts['missing_passive_entries']+=int(computed['status']=='entry_missing')
            del computed,actual
        need(not expected,'missing accounts')
    need(not required and s.peek()=='','missing sections or trailing data')
    return dict(counts)

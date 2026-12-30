"""In-memory controls only. Does not read real market, sentiment or portfolio files."""
from io import BytesIO
import json
import unittest
from zipfile import ZipFile, ZIP_DEFLATED
import check as a

SYM="BTCUSDT"
FIRST=a.FIRST
BARE=a.BAR.pack(100,101,99,100,200,4,100)


def row(i,step=0,end=None,**changes):
    start=(a.START+i*a.HOUR)*1000+step
    fields=[str(start),"100","101","99","100","2",str(start+a.MS-1 if end is None else end),"200","4","1","100","0"]
    for pos,v in changes.items():fields[int(pos[1:])]=str(v)
    return (",".join(fields)+"\n").encode("ascii")


def fixture(rows,month="2018-02",member=None,extra=False):
    stream=BytesIO()
    name=a.filename(SYM,month)
    with ZipFile(stream,"w",compression=ZIP_DEFLATED) as z:
        z.writestr(member or name[:-4]+".csv",b"".join(rows))
        if extra:z.writestr("extra.csv",b"ignore\n")
    raw=stream.getvalue()
    return raw,(a.digest(raw)+"  "+name+"\n").encode("ascii")


def parse(rows):
    return a.inspect_archive(SYM,"2018-02",*fixture(rows))


def populated():
    feed=a.Feed()
    for sym in a.SYMBOLS:
        for k,(lo,hi) in enumerate(zip(a.BOUNDARIES,a.BOUNDARIES[1:])):
            ready=sym in a.SYMBOLS[:4]
            feed.assign(sym,k,(b"V" if ready else b"C")*(hi-lo),BARE*(hi-lo) if ready else None)
    return feed


def replace(feed,slot,bar):
    pos=(a.SYMBOLS.index(SYM)*a.END+slot)*a.BAR.size
    feed.price[pos:pos+a.BAR.size]=bar


class Calendar(unittest.TestCase):
    def test_seal_and_boundaries(self):
        a.sealed()
        self.assertEqual(a.utc(FIRST-168),"2018-01-25T00:00:00Z")
        self.assertEqual(a.utc(FIRST),"2018-02-01T00:00:00Z")
        self.assertEqual(a.utc(a.DECISIONS[-1]),"2019-12-31T18:00:00Z")
        self.assertEqual(a.utc(a.END-1),"2019-12-31T23:00:00Z")
        self.assertEqual(a.utc(a.END),"2020-01-01T00:00:00Z")
        self.assertEqual((len(a.SYMBOLS)*len(a.MONTHS),len(a.DECISIONS)),(168,2796))

    def test_timestamp_correction(self):
        samples=[row(FIRST+i,step=900000,end=(a.START+(FIRST+i+1)*a.HOUR)*1000-1) for i in range(22)]
        samples.extend(row(FIRST+i,end=(a.START+(FIRST+i)*a.HOUR)*1000+59999) for i in range(22,44))
        signals,prices,meta,omitted=parse(samples+[row(FIRST+44)])
        self.assertEqual((meta["supplied"],meta["kept"],meta["unaligned"],meta["partial"]),(45,1,22,22))
        self.assertEqual(signals[:45],b"M"*22+b"P"*22+b"V")
        self.assertEqual(prices[:44*a.BAR.size],bytes(44*a.BAR.size))
        self.assertEqual(len(omitted),44)

    def test_both_sides_of_one_second_overlap(self):
        flags,_,meta,skips=parse([row(FIRST,step=1000),row(FIRST+1),row(FIRST+2)])
        self.assertEqual((meta["overlap"],meta["unaligned"],meta["kept"],meta["missing"]),(2,0,1,671))
        self.assertEqual(flags[:3],b"MOV")
        self.assertEqual([r[-1] for r in skips],["overlap","overlap"])

    def test_overlap_chain_and_one_millisecond_overlap(self):
        x=(a.START+FIRST*3600)*1000
        samples=[row(FIRST,end=x+10),row(FIRST,step=10,end=x+50),row(FIRST,step=50,end=x+90),row(FIRST+1)]
        flags,_,meta,_=parse(samples)
        self.assertEqual((meta["overlap"],meta["kept"],flags[:2]),(3,1,b"OV"))

    def test_leading_interior_and_trailing_gaps(self):
        flags,bars,meta,_=parse([row(FIRST+1),row(FIRST+3),row(FIRST+670)])
        self.assertEqual((len(flags),meta["missing"],meta["kept"]),(672,669,3))
        self.assertEqual(flags[:4],b"MVMV")
        self.assertEqual(flags[-2:],b"VM")
        self.assertEqual(bars[a.BAR.size:2*a.BAR.size],BARE)

    def test_inactive_and_inconsistent(self):
        flags,_,meta,_=parse([row(FIRST,f8=0),row(FIRST+1,f5=0,f9=0),row(FIRST+2,f7=0,f10=0),
            row(FIRST+4,f9=0),row(FIRST+5,f10=1),row(FIRST+6,f1="100.00000000000000001")])
        self.assertEqual(flags[:7],b"IIIMXXX")
        self.assertEqual((meta["inactive"],meta["inconsistent"]),(3,3))

    def test_clock_and_schema_fail_closed(self):
        bad=([row(FIRST-1)],[row(FIRST+672)],[row(FIRST),row(FIRST)],[row(FIRST+2),row(FIRST+1)],
             [row(FIRST,f4="NaN")],[row(FIRST,f9=3)],[row(FIRST,f2=90)],[row(FIRST,f7=400)],
             [row(FIRST,f8="1.5")],[row(FIRST,f1="-1")],[b"incomplete\n"],[])
        for rows in bad:
            with self.subTest(example=str(rows)[:60]),self.assertRaises(ValueError):parse(rows)

    def test_checksum_and_zip_identity(self):
        raw,ck=fixture([row(FIRST)])
        for data,side in ((raw+b"x",ck),(raw,ck.replace(b"BTC",b"XRP")),
                          fixture([row(FIRST)],member="../evil.csv"),fixture([row(FIRST)],extra=True)):
            with self.assertRaises(ValueError):a.inspect_archive(SYM,"2018-02",data,side)
        with self.assertRaises(ValueError):a.filename("BCHABCUSDT","2018-02")
        with self.assertRaises(ValueError):a.filename(SYM,"2020-01")


class Histories(unittest.TestCase):
    def test_prior_day_utc_and_missing(self):
        pairs=[(FIRST-24,0),(FIRST,91),(FIRST+24,20),(FIRST+25,30),(a.END,80)]
        raw=dict(name="Fear and Greed Index",metadata={"error":None},
                 data=[dict(timestamp=str(a.START+i*3600),value=str(v)) for i,v in pairs])
        values=a.observations(json.dumps(raw).encode())
        for i in (FIRST,FIRST+6,FIRST+12,FIRST+18):self.assertEqual(a.prior_day(i,values),("2018-01-31",0))
        self.assertEqual(a.prior_day(FIRST+24,values)[1],91)
        self.assertIsNone(a.prior_day(FIRST+48,values)[1])
        self.assertIsNone(a.prior_day(FIRST+72,values)[1])
        self.assertNotIn("2020-01-01",values)

    def test_earliest_available_after_gap(self):
        feed=populated()
        feed.state[SYM][FIRST]=ord("M")
        result,schedule=a.coverage(feed,{})
        self.assertEqual(result["full"],len(a.DECISIONS)-28)
        self.assertEqual([schedule[i][7] for i in (0,1,28,29)],[1,0,0,1])
        self.assertEqual(result["months"]["2018-02"],[84,112])
        self.assertEqual(result["eligible"],23)
        self.assertTrue(result["coverage_pass"])
        self.assertEqual(a.indicators(feed,SYM,FIRST),[0,0,0,0,0,100/101-1,1,.5,0,.5,0,0,0,0,4800])
        self.assertIsNone(a.indicators(feed,SYM,FIRST+6))
        self.assertFalse(feed.eligible(SYM,a.END))
        with self.assertRaises(ValueError):feed.bar(SYM,a.END)

    def test_no_backfill(self):
        feed=populated()
        feed.state[SYM][:]=b"A"*a.END
        receipt,schedule=a.coverage(feed,{})
        self.assertEqual((receipt["full"],receipt["eligible"],receipt["coverage_pass"]),(0,0,False))
        self.assertEqual(len(schedule),2796)
        self.assertEqual(len(a.runs(feed)),4)
        self.assertEqual(a.exposure_grid(feed,schedule),[])

    def test_feature_lag_and_demand_tampering(self):
        feed=populated()
        records=[a.indicators(feed,s,FIRST) for s in a.SYMBOLS]
        flags=[False]*7
        for candidate in ([FIRST+1,None,records,flags],[FIRST,20,records,flags],[FIRST,None,[None]*7,flags],
                          [FIRST,None,[[0]*15]+records[1:],flags],[FIRST,None,records,[True]*7]):
            with self.assertRaises(ValueError):a.coverage(feed,{},[json.dumps(candidate)])

    def test_eight_percent_and_decimal_volume_limits(self):
        feed=populated()
        def candidate(cl,vol,buy):
            for i in range(FIRST-6,FIRST):replace(feed,i,a.BAR.pack(100,110,99,cl,vol,7,buy))
            return a.cap15(feed,SYM,FIRST)
        self.assertTrue(candidate(108,300,165.01))
        self.assertFalse(candidate(108,300,165))
        self.assertFalse(candidate(108.00000001,300,200))
        self.assertFalse(candidate(108,299.99,200))
        self.assertFalse(candidate(100,300,200))

    def test_btc_endpoints_and_continuity(self):
        feed=populated()
        feed.state[SYM][FIRST+72]=ord("M")
        spans=list(a.btc_intervals(feed))
        self.assertEqual(len(spans),52)
        self.assertEqual(spans[0][4:],(True,False,1,a.utc(FIRST+72)))
        self.assertEqual(spans[1][4:],(True,False,1,a.utc(FIRST+72)))
        feed.state[SYM][FIRST+1]=ord("M")
        spans=list(a.btc_intervals(feed))
        self.assertEqual((spans[0][4],spans[1][4]),(False,True))

    def test_held_boundaries_and_stop_precedence(self):
        feed=populated()
        for delay in (1,2):
            for duration in a.DURATIONS:
                entry=FIRST+delay
                exit_t=entry+duration
                def trace(stop=a.END):return feed.exposure(SYM,FIRST,delay,duration,stop)
                self.assertEqual(trace(exit_t),("window_end",None))
                self.assertEqual(trace(exit_t+1),("observable_exit",exit_t))
                for slot,kind in ((entry,"missing_entry"),(entry+1,"missing_held"),(exit_t,"missing_exit")):
                    feed.state[SYM][slot]=ord("P")
                    self.assertEqual(trace(),(kind,slot))
                    feed.state[SYM][slot]=a.VALID
                feed.state[SYM][entry+1]=ord("M")
                replace(feed,entry,a.BAR.pack(.06,.061,.051,.055,190,5,90))
                self.assertEqual(trace(),("observable_stop",entry))
                self.assertEqual(trace(exit_t),("window_end",None))
                feed.state[SYM][entry+1]=a.VALID
                replace(feed,entry,BARE)


if __name__=="__main__":
    unittest.main()

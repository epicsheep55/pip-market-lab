"""Invented boundary cases. They never enter historical coverage."""
def fixture(api):
    s = api['Scope'](1, 1, 101, 201, 600000, 74)
    date = lambda ms: (ms*1000000+1000000000000, ms*1000000+500000000000)
    prior = api['Prior'](True,10,0,True,True,True,True,True,True,True)
    leg = api['Leg']
    entry = leg(s,600000,600000,1000000,992600,74,74,'0.3',True,date(200),date(250))
    sale = leg(s,992600,992600,614548,610000,74,74,'-0.1',True,date(2400),date(2450))
    risk = api['Risk']('0','0','2',True,True,True,True,True,True)
    return api['Snapshot'](prior,s,entry,sale,risk,date(0),date(100),date(2500),date(2550),
                           '1',(20000,20000))

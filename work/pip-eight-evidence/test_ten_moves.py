from unittest import TestCase
import ten_moves as m


def vote(**changes):
    return dict(dict(t=m.PRE,cycle=10,tag='a',hash='h',good=True,market=True,watch=False,approved=False,
                     ten=True,y=list(range(10))),**changes)


def point(dt=0,**changes):
    return dict(dict(t=m.PRE+dt,obs=m.PRE+dt,cycle=10+dt,token='a',digest='h',pool='p',symbol='AA',
                     real=False,watch=False,good=True,p=2.),**changes)


class Tests(TestCase):
    def test_ten_even_when_blocked(self):
        a,=m.follow([vote()],[point(),point(920,p=1),point(950,p=4),point(3601,p=3)],m.f.CLOSE)
        self.assertEqual((a['short'],a['hour'],a['passed'],a['early']),(-.5,.5,False,False))

    def test_ignore_history(self):
        rows=[vote(t=m.am.START-1),vote(t=m.f.END),vote(ten=False),vote(watch=True),vote(market=False),vote(good=False)]
        self.assertEqual(m.follow(rows,[],m.f.CLOSE),[])

    def test_approved_and_known(self):
        a,=m.follow([vote(t=m.PRE-1,cycle=9,approved=True)],[point(-1,real=True)],m.f.CLOSE)
        self.assertTrue(a['passed'] and a['early'])
        self.assertEqual(a['hour'],'missing')

    def test_unavailable(self):
        points=[point(),point(900,token='other'),point(920,pool='different'),point(960,good=False),
                point(1300),point(3700,obs=m.PRE+3599)]
        a,=m.follow([vote()],points,m.PRE+3701)
        self.assertEqual((a['short'],a['hour']),('missing','waiting'))

    def test_all_including_repeats(self):
        q=m.follow([vote(),vote(t=m.PRE+60,cycle=70)],[point(),point(60)],m.f.CLOSE)
        self.assertEqual(len(q),2)

    def test_mismatch(self):
        for p in (point(real=True),point(digest='x'),point(obs=m.PRE+1),point(good=False),point(p=0)):
            with self.assertRaises(ValueError):m.follow([vote()],[p],m.f.CLOSE)

    def test_repeat_or_future(self):
        for ballots,prices in (([vote(),vote()],[point()]),([vote()],[point(),point()]),([vote()],[point(),point(66)])):
            with self.assertRaises(ValueError):m.follow(ballots,prices,m.PRE+60)

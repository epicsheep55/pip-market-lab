from pathlib import Path
from runpy import run_path
root=Path(__file__).resolve().parent
check=run_path(root/"review.py")["check"]
page="""<!doctype html><html><head>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'">
<style>.conceal{display:none}</style></head><body>
<header>Watch-only. No trading permissions changed.</header>
<h1>Price checks resumed before the release.</h1>
<article>Before release Cycle 17664 RugCheck reports 0/3 Candidates checked 0/3 Quote pairs 0</article>
<article>Natural recovery Cycle 17683 RugCheck reports 2/2 Candidates checked 1/2 Quote pairs 1. A macro veto blocked entry.</article>
<article id="first-scan">First after release Cycle 17738 RugCheck reports 3/3 Candidates checked 0/3 Quote pairs 0. Leaving quote availability untested.</article>
<section id="first-evidence">Published 03:06:30.540 UTC Observed 03:06:30.654 UTC Skipped 3 Failed checks 0 Vetoed 3 Approved 0 Workers 12 Votes per candidate 12 · 12 · 12. No risk outage or separate hold.</section>
<p>The first cycle is included once in 12. A technical check cannot establish a cause or approve a trade.</p>
<section>Research milestone Market checks complete 1/4 Qualifying paper sales 0/100</section>
<section>Timeout replay Original rule 227 Revised rule 5 The replay counted repeat labels in 307 timeout reviews. A label can carry over from an earlier review. These counts establish no recovered trades.</section>
</body></html>""".replace("1. A macro","1 A macro").replace("0. Leaving","0 Leaving")

def run():
    assert check(page)
    attempts=0
    def reject(candidate):
        nonlocal attempts
        assert candidate!=page
        try:
            check(candidate)
        except ValueError:
            attempts+=1
            return
        raise AssertionError("Accepted contaminated report: "+str(attempts+1))
    for old,new in [
        ('Watch-only','Live'),('No trading permissions changed.','Trading permissions changed.'),
        ('No trading permissions changed.','<span hidden>No trading permissions changed.</span>'),
        ('before the release','after the release'),('Natural recovery','The patch caused recovery'),
        ('Cycle 17738','Cycle 17739'),('Cycle 17738','Cycle 17683'),
        ('3/3 Candidates checked 0/3','3/3 Candidates checked 1/3'),
        ('2/2 Candidates checked 1/2','1/2 Candidates checked 2/2'),('macro veto','observation'),
        ('Vetoed 3','Vetoed 0'),('Approved 0','Approved 1'),
        ('03:06:30.540','03:06:30.654'),('Observed','Published'),('Published','Observed'),
        ('once in 12','again in 13'),('1/4','2/4'),('0/100','1/100'),
        ('0/100','<span class="conceal">0/100</span>'),('307 timeout','305 timeout'),
        ('carry over','never carry forward'),('repeat labels','new penalties'),
        ('no recovered trades','222 recovered trades'),('227','225'),('rule 5','rule 4'),
        ('technical check cannot','technical check can'),('first-scan','second-scan'),
    ]:
        reject(page.replace(old,new))
    for fragment in [
        '<button>Start</button>', '<iframe></iframe>', '<a href="link">Link</a>',
        '<script></script>','<form></form>', '<meta http-equiv="refresh" content="3">',
        '<span onclick="test">Click</span>', '<span role="button">Start</span>',
        '<span contenteditable>Edit</span>','<div aria-live="polite">Stream</div>',
        '<p>Updates automatically</p>','<p>Updates every minute</p>','<p>Live feed</p>',
        '<style>p {background:url(image)}</style>','<style>@import "sheet";</style>',
        '<p>Cycle 17738</p>', '<p>Cycle 17690</p>', '<section id="first-scan"></section>',
        '<article>Additional results</article>', '<p>The repair restored quotes.</p>',
        '<p>Trading authorized.</p>','<p>222 saved slots</p>',
    ]:
        reject(page.replace('</body>',fragment+'</body>'))
    print("PASS: one synthetic positive,",attempts,"misleading or active variants rejected")
if __name__=="__main__":
    run()

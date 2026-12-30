from packet import *
from urllib.parse import quote
def routes():
    # Each path is checked relative to the eventual project output location.
    groups=[
    ('Project decisions',[
     ('PLAN.md','Owner plan','Seven interview decisions and the questions still open.'),
     ('TASKS.md','Open tasks','Add one request between the inbox markers.'),
     ('RESUME.md','Current handoff','Read before resuming a study.'),
     ('TASKS-COMPLETE.md','Reviewed outcomes','Closed investigations and their evidence.'),
     ('WORKFLOW.md','Working agreement','Scope, delegation and independent checks.'),
     ('Pip Knowledge/Home.md','Obsidian research home','Open this note inside the Pip Knowledge vault to follow wiki links.')]),
    ('Research viewers',[
     ('outputs/Pip-Lab/Lab.html','Strategy Lab','Twelve rules, fixed time periods and five example splits.'),
     ('outputs/Pip-Choices/Research.html','Monthly choices','What happened when the current rule was replaced?'),
     ('outputs/Pip-Leap/Desk/Today.html','Market studies','Past public observations and availability checks.'),
     ('outputs/Pip-Leap/Balance/Balance.html','Wallet movement','Separate the change in SOL from the cost of trading.'),
     ('work/pip-lab-v1/teams/review_reasons/README.md','How live decisions differ','A vote can still be blocked before a swap.'),
     ('work/pip-lab-v1/teams/low_turnover/README.md','Fewer repeat purchases','What was saved on costs and what gains were missed?')]),
    ('Independent checks',[
     ('work/pip-lab-v1/teams/evidence_referee/README.md','Review of the 54 accounts','Overlap, gaps and checks on repeated gains.'),
     ('work/pip-lab-v1/fresh2/Decision.md','Earlier market decision','The 2018–19 rules, reader correction and outcomes.'),
     ('work/pip-lab-v1/teams/fresh_review/post/README.md','Prior market reconstruction','Independent results on the main comparisons.'),
     ('work/pip-lab-v1/teams/cost_boundary/Review.md','Cost and minimum check','How much worse can the resale price get?'),
     ('work/pip-lab-v1/teams/floor_view/review/Review.md','Core stress examples','Check the 768 scenarios against their source.'),
     ('work/pip-lab-v1/teams/core_constraints/README.md','Protection and restart limits','When a given split cannot pay for a restart.')]),
    ('Local files',[
     ('outputs/Pip-Workbench/Results.csv','54 results','One row per primary account. Blank amounts are unknown.'),
     ('outputs/Pip-Workbench/Sales.csv','3,128 sales','Recorded net changes, including shared intervals.'),
     ('outputs/Pip-Workbench/Gaps.csv','19 first missing marks','Each unresolved simulated trade by market and UTC time.'),
     ('outputs/Pip-Workbench/Core-cases.csv','768 examples','Synthetic summaries and reservations.'),
     ('outputs/Pip-Workbench/Core-events.csv','3,840 periods','The sequence of cash balances, exposure and limits.'),
     ('outputs/Pip-Workbench/Readme.md','Methods and sources','Amounts, assumptions, checks and limitations.')])]
    out=[]
    for title,items in groups:
        group=[]
        for path,caption,desc in items:
            p=ROOT/path
            ok(p==p.resolve()and p.is_relative_to(ROOT) and(p.parent==OUT or p.is_file()),path)
            href=quote(Path(os.path.relpath(p,OUT)).as_posix(),safe='/.-_')
            ok(re.fullmatch(r'[a-zA-Z0-9.%_/-]+',href))
            group.append([href,caption,desc])
        out.append([title,group])
    return out
import os

from recover_receipts import reconcile
FILES={
  "research": "r114-115.json",
  "edge": "r114-115.json"
}
TIMES={
  "research": [
    "2026-12-27T05:04:46Z",
    "2026-12-27T14:42:25Z"
  ],
  "edge": [
    "2026-12-27T05:04:41Z",
    "2026-12-27T14:42:56Z"
  ]
}
NOTE="Only existing Edge and Research specialists remained open and were assigned. They challenged the held-out documentation test using invented counts and no second-period data. Reviews from leads alone are excluded from the individual totals. Two R114 summaries were withheld because only the R115 direct replies remained. Edge and Research supplied their preserved reports after the interruption."
if __name__=="__main__":
    reconcile(114,FILES,TIMES,"handoff-r114-115.json",NOTE)

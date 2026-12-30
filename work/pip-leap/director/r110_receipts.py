from recover_receipts import reconcile
FILES={
  "engineering": "r110-111.json",
  "execution": "r110-111.json",
  "signals": "r110-111.json",
  "edge": "r110-111.json"
}
TIMES={
  "engineering": [
    "2026-12-27T04:43:31Z",
    "2026-12-27T05:05:34Z"
  ],
  "execution": [
    "2026-12-27T04:47:38Z",
    "2026-12-27T14:29:58Z"
  ],
  "signals": [
    "2026-12-27T04:47:54Z",
    "2026-12-27T14:33:37Z"
  ],
  "edge": [
    "2026-12-27T04:47:43Z",
    "2026-12-27T14:34:14Z"
  ]
}
NOTE="The four continuing teams and three engineering reviewers contributed. Engineering restarted three original specialists after a headroom check. Other positions remained closed for system stability. All figures are analytical reviews and reference scenarios only. Research retained only paired summaries, excluded from the stage totals. The other leads' post-interruption filings are recorded at their actual receipt times."
if __name__=="__main__":
    reconcile(110,FILES,TIMES,"handoff-r110-111.json",NOTE)

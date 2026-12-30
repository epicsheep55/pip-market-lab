from recover_receipts import reconcile
FILES={
  "edge": "r92-93.json",
  "product": "r92-93.json",
  "engineering": "r92-93.json",
  "research": "r92-93.json",
  "execution": "r92-93.json",
  "signals": "r92-93.json",
  "creatives": "r92-93.json",
  "critics": "r92-93.json"
}
TIMES={
  "edge": [
    "2026-12-27T03:29:14Z",
    "2026-12-27T03:42:16Z"
  ],
  "product": [
    "2026-12-27T03:29:19Z",
    "2026-12-27T03:42:28Z"
  ],
  "engineering": [
    "2026-12-27T03:32:19Z",
    "2026-12-27T03:42:48Z"
  ],
  "research": [
    "2026-12-27T03:31:10Z",
    "2026-12-27T03:42:58Z"
  ],
  "execution": [
    "2026-12-27T03:32:24Z",
    "2026-12-27T03:43:34Z"
  ],
  "signals": [
    "2026-12-27T03:31:05Z",
    "2026-12-27T03:43:59Z"
  ],
  "creatives": [
    "2026-12-27T03:32:43Z",
    "2026-12-27T03:45:08Z"
  ],
  "critics": [
    "2026-12-27T03:32:37Z",
    "2026-12-27T03:46:18Z"
  ]
}
NOTE="All eight leads preserved individual contributions, including the separate library accessibility review. Product and Edge closed their 30 specialist sessions after returning the two stages. The 98-session status listing is later than those teams' reports."
if __name__=="__main__":
    reconcile(92,FILES,TIMES,"handoff-r92-93.json",NOTE)

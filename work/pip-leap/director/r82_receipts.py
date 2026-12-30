from recover_receipts import reconcile
FILES={
  "edge": "r82-83.json",
  "research": "r82-83.json",
  "critics": "r82-83.json",
  "signals": "r82-83.json",
  "engineering": "r82-83.json",
  "execution": "r82-83.json",
  "creatives": "r82-83.json"
}
TIMES={
  "edge": [
    "2026-12-27T02:38:38Z",
    "2026-12-27T02:49:08Z"
  ],
  "research": [
    "2026-12-27T02:39:25Z",
    "2026-12-27T02:49:40Z"
  ],
  "critics": [
    "2026-12-27T02:38:33Z",
    "2026-12-27T02:50:01Z"
  ],
  "signals": [
    "2026-12-27T02:30:28Z",
    "2026-12-27T02:50:03Z"
  ],
  "engineering": [
    "2026-12-27T02:40:57Z",
    "2026-12-27T03:23:37Z"
  ],
  "execution": [
    "2026-12-27T02:39:17Z",
    "2026-12-27T03:24:40Z"
  ],
  "creatives": [
    "2026-12-27T02:39:29Z",
    "2026-12-27T03:25:40Z"
  ]
}
NOTE="Partial seven-team handoff after resource recovery. Unavailable Product records omitted. Creative R82 has one additional standalone first-stage result. Only actual preserved original-identity replies included, not promises of deployment or simultaneous activity."
if __name__=="__main__":
    reconcile(82,FILES,TIMES,"handoff-r82-83.json",NOTE)

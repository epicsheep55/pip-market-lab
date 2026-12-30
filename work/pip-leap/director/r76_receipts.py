from recover_receipts import reconcile
FILES={
  "critics": "r76-77.json",
  "signals": "r76-77.json",
  "edge": "r76-77.json",
  "execution": "r76-77.json",
  "research": "r76-77.json",
  "product": "r76-77.json",
  "creatives": "r76-77.json",
  "engineering": "r76-77.json"
}
TIMES={
  "critics": [
    "2026-12-27T02:17:42Z",
    "2026-12-27T02:21:00Z"
  ],
  "signals": [
    "2026-12-27T02:17:56Z",
    "2026-12-27T02:22:06Z"
  ],
  "edge": [
    "2026-12-27T02:17:37Z",
    "2026-12-27T02:22:39Z"
  ],
  "execution": [
    "2026-12-27T02:17:32Z",
    "2026-12-27T02:23:04Z"
  ],
  "research": [
    "2026-12-27T02:17:51Z",
    "2026-12-27T02:23:59Z"
  ],
  "product": [
    "2026-12-27T02:18:01Z",
    "2026-12-27T02:24:45Z"
  ],
  "creatives": [
    "2026-12-27T02:18:06Z",
    "2026-12-27T02:27:08Z"
  ],
  "engineering": [
    "2026-12-27T02:17:21Z",
    "2026-12-27T02:28:25Z"
  ]
}
NOTE="Original specialists challenged the independent affordability model using fixed and synthetic fee marks, integer support, identity, unit and counterfactual comparisons. The separate authorized 2a evidence supported coverage checks only. Each team handoff time records the lead report or independent receipt inspection."
if __name__=="__main__":
    reconcile(76,FILES,TIMES,"handoff-r76-77.json",NOTE)

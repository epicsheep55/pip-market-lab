# Five offline research examples

Start in the directory that contains `work/`. Use Python 3.12 with its standard library and keep assertions enabled. Replace `python` with `python3.12` on Linux or `py -3.12` on Windows if needed. Each script builds its own fictional inputs. No installation, external data, credentials or network access is needed.

```sh
python -B -I -S work/pip-lab-v1/live33/ideas/next/residual/test_signal.py
python -B -I -S work/pip-lab-v1/progress50/execution/round25/stop_gap/test.py
python -B -I -S work/pip-lab-v1/progress50/execution/round27/quote_guard/test.py
python -B -I -S work/pip-lab-v1/progress50/execution/round25/fee_room/test.py
python -B -I -S work/pip-lab-v1/progress50/evidence/round59/test_state.py
```

| Example | What to look for | Verified result |
| --- | --- | --- |
| Signal selection | An invented week of hourly prices exercises ties, missing values and the 24- or 72-hour holding decision. | 8 unit tests passed |
| Migration evidence | A positive vote cannot rescue a mismatched pool, missing coverage or stale evidence. | 5 accepted controls and 64 expected rejections |
| Quote timing | A sale request cannot precede the purchase receipt. The tests cover equality, expiry and a one-millisecond overrun. | 134 checks passed |
| Rounding and price impact | Rounding down by one unit can exceed the loss limit. The test covers output sizes from 1 through 10,000 and the unsigned 64-bit boundary. | 65,686 checks passed |
| Fictional review | Omitting a field or skipping a required review stops progress. Even a complete example earns zero verified trades and no live authority. | 5 unit tests passed |

The first script needs its sibling `signal.py`. Each of the three execution tests needs the `rule.py` in its own directory. Keep `test_state.py` beside `fiction.py`, `state.py` and the four files `calculator/audit.py`, `outliers/audit.py`, `months/audit.py` and `fees/audit.py`. Run the five named scripts individually. Other studies in the tree can require additional sources.

## Verification

All five entry points exited successfully on CPython 3.12.16 for Windows. Each ran as `__main__` in a fresh temporary directory containing only its listed source files. A separate Python audit hook blocked networking, subprocesses, writes and reads outside the selected files and standard library. The hook passed a simulated socket-event check. The tests triggered no blocked operations and all source bytes stayed unchanged. The command-line flags alone do not disable networking.

The 15 reviewed source files total 37,912 bytes. The SHA-256 of the sorted file manifest is `eb230b6470a71f67a482b9e53d75b18ca6260bbfe1f85e8f5e52d6e39b10ba57`. Each UTF-8 line contains the lowercase SHA-256 of the file, two spaces and its path beginning with `work/`, sorted by path and terminated by LF. These tests demonstrate behavior on synthetic inputs. They establish no market performance or authorization.

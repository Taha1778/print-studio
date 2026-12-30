# Performance review, 30 December 2026

What was slow or wasteful on the live 1 GB server, what changed, and the measurements behind it.

## Findings and changes

| Finding | Cause | Change |
| --- | --- | --- |
| The idle dashboard used about 20% of a CPU | Every 60 s the sync parsed three copies of the workbook and rewrote its baseline, even with no edits | The sync compares version numbers first and stops when both sides are unchanged |
| Saves could wait on Google | The sync held the write lock while calling Drive | The version check runs without that lock; only a real merge takes it |
| Idle messaging workers rewrote files all day | Closing the last SQLite connection deletes the WAL files, so about 30 opens per second recreated them | One connection stays open |
| The shop website's API calls took about 43 ms instead of 2 ms | Headers and body were sent separately; through an SSH tunnel the second part waited for a delayed ACK | Both are sent together |
| Health checks were most of the containers' idle CPU once the fixes above were live | Each check started Python with `urllib`, in three containers every 30 s | A raw-socket check every 60 s |

A full merge still runs after a restart, an edit on either side, an error or an unresolved conflict.

## Results on the live server

| Measurement | Before | After |
| --- | ---: | ---: |
| Dashboard CPU while idle, 70 s | 19.86% | 1.59% |
| Dashboard writes while idle, 70 s | 63.68 MB | 0.02 MB |
| Shop API through the tunnel, median | 43.0 ms | 2.2 ms |
| Shop API through the tunnel, mean | 49.6 ms | 5.5 ms |
| Requests over 30 ms | 39 of 60 | 5 of 60 |
| Three containers' idle CPU, 62 s | 8.06% | 2.80% |

"Writes" is the kernel's count of data dirtied by the process; some of those short-lived files may never
have reached the disk. A later run of 200 tunnel requests had a 2.1 ms median and 7 requests over 30 ms.
Those are irregular 50-70 ms delays, not the fixed penalty, and were rare (1 of 200) without the tunnel.

Isolating the tunnel delay with a minimal test server, 25 requests each:

| Response sent as | Median |
| --- | ---: |
| Headers, then body | 43.1 ms |
| One write | 1.6 ms |

After deployment, every workbook cell, message and reply matched the backup taken just before it,
and the sync kept advancing without errors or conflicts.

## Reproduce

```bash
python -m unittest discover -s tests -p 'test_idle_cost.py' -v
sudo python3 scripts/measure_idle.py 'studio/server.py' 70
```

Two of the five tests in `test_idle_cost.py` failed on the previous code; the other three guard against missed
edits, hidden errors and skipped conflicts. All other suites pass except `test_agent_errors.py`, whose five
failures also occur without this change.

## Why slow requests can still happen

The server is an Oracle `VM.Standard.E2.1.Micro` with a hard CPU cap. Under parallel load the host withheld 73% of
CPU time, and requests stalled for about 80-90 ms (95th percentile). A control server locked in RAM stalled just
as much, which rules out swap as the main cause. Less background work makes stalls rarer; only a larger machine
removes them.

## Not changed

- The Shop API received the same fix on the server. Its source is not in this repository yet, so it is not in this diff.
- The messaging workers still check for work every 0.2 s. That is now cheap, and replies stay fast.
- A real merge still holds the write lock while it talks to Drive. Shortening it needs a redesign of the merge.

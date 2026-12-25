# Step 7: acceptance tests

`tests/test_acceptance.py`, scripted day, in-memory SQLite, no Gemini key. First run: 5 passed, 3 failed
(raw output in `step7_first_run.txt`).

| Test | First result | What was wrong | Fix |
|---|---|---|---|
| F150 caption variants → vehicle / blue / Ford F150 | pass | | |
| Log line "Blue Ford F150 spotted at garage, 08:15." | pass | The scripted truck reaches the garage at 08:18, so the exact sentence is asserted from a test detection | |
| F150 has 3 visits; dog never alerts | pass | | |
| Loitering, perimeter breach, intrusion path, battery, wind, long parking | pass | Loitering starts 23:58 and fires at 00:03 | |
| Long loitering streak is one incident (added) | **fail** | A later hit of the same streak, over 10 minutes after the previous one, opened a second alert | `agent/risk.py` measures the gap from the streak's start |
| Object search, time range, re-ingest | pass | | |
| Offline answers are grounded | **fail** | "What vehicles came today?" kept only "entering" and dropped the white van | `agent/qa.py` filters by action only for "when" questions; "after midnight" is now understood |
| 500 random frames | **fail** | 214 alerts in memory, 213 in the database: two shared a key | Same fix as the long streak |

After the fixes all of these pass.

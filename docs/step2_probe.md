# Step 2: rule detector against unfamiliar wording

The 91 scripted captions scored 0 wrong on the first run (`step2_first_run.txt`). The same author wrote
captions, labels and rules, so that says little. These nine captions were written afterwards as a probe.
Rules were then adjusted against some of them, so they no longer count as unseen.

| Caption | First result | After fix |
|---------|--------------|-----------|
| a guy in a hooded sweatshirt hanging around the entrance | nothing | person (no clothing, not loitering) |
| an F-150 in dark blue idles at the gate | F-150, no colour | unchanged |
| a courier leaves a parcel on the step | package only | person, package (no dropping action) |
| someone scaling the back wall | person, no action | person climbing |
| no doubt a man is climbing the fence | **nothing** (negation bug) | person climbing |
| a silver hatchback reverses out of the garage | nothing | silver hatchback leaving |
| a car park sign beside the empty lot | vehicle (false) | unchanged |
| two men and a red truck near the warehouse | truck only | truck, one person (two merged) |
| a parcel locker on the wall | package (false) | unchanged |

Known limits are left for the optional LLM detector.

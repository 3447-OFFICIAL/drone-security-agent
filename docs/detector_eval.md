# Detector evaluation

Model `gemini-3.5-flash-lite`, run 2026-12-25, temperature 0, 0 fallbacks.

- Captions, labels and rules for the scripted day were all written by Claude, and the rules were built around those captions, so their scripted score is not evidence of generalisation.
- The unfamiliar captions were also written and labelled by Claude, after the rules were frozen. The LLM prompt was written by the same author in the same sitting.
- Fields other than object are scored only where both sides found the same object type, so read them together with the object score. Two empty values count as agreement.
- Zone is set from telemetry (or the camera) for both detectors, so it agrees by construction.
- Clothing and species are not scored. Labels were not changed after seeing results.

## Scripted day (91 captions)

| Field | Rules vs LLM (agreement) | Rules vs labels | LLM vs labels |
|---|---|---|---|
| object (all frames) | 90/91 (99%) | 91/91 (100%) | 90/91 (99%) |
| object (frames with objects) | 36/37 (97%) | 37/37 (100%) | 36/37 (97%) |
| colour | 29/30 (97%) | 31/31 (100%) | 29/30 (97%) |
| make | 20/24 (83%) | 24/24 (100%) | 20/24 (83%) |
| action | 37/40 (92%) | 41/41 (100%) | 37/40 (92%) |
| zone | 40/40 (100%) | 41/41 (100%) | 40/40 (100%) |

### Disagreements: 9

| Frame | Caption | Label | Rules | LLM |
|---|---|---|---|---|
| F014 | blue F-150 pickup still parked by the garage door, engine off | vehicle parked blue Ford F-150 pickup | vehicle parked blue Ford F-150 pickup | vehicle parked blue F-150 pickup |
| F017 | blue F-150 pickup exiting through the main gate | vehicle leaving blue Ford F-150 pickup | vehicle leaving blue Ford F-150 pickup | vehicle leaving blue F-150 pickup |
| F026 | a delivery person steps out of a white van carrying a cardboard box | person present; vehicle present white van; package present | vehicle present white van; person present; package present | vehicle present white van; person entering; package present |
| F027 | delivery person drops a package at the front door beside the gate, white van waiting | person dropping; vehicle present white van; package present | vehicle present white van; person dropping; package present | person dropping; package dropping; vehicle present white van |
| F050 | brown dog chasing a ball near the back wall | animal present dog brown | animal present dog brown | animal present dog |
| F056 | blue pickup, an F-150, parking outside the garage again | vehicle parked blue Ford F-150 pickup | vehicle parked blue Ford F-150 pickup | vehicle parked blue F-150 pickup |
| F073 | a person in a dark hoodie standing near the main gate at night | person loitering dark hoodie | person loitering dark hoodie | person present dark hoodie |
| F078 | still night in the backyard, a moth near the lens | animal present moth | animal present moth | nothing |
| F086 | the blue F-150 pickup reverses from the gate and leaves | vehicle leaving blue Ford F-150 pickup | vehicle leaving blue Ford F-150 pickup | vehicle leaving blue F-150 pickup |

## Unfamiliar wording (18 captions)

| Field | Rules vs LLM (agreement) | Rules vs labels | LLM vs labels |
|---|---|---|---|
| object (all frames) | 12/18 (67%) | 12/18 (67%) | 17/18 (94%) |
| object (frames with objects) | 8/14 (57%) | 8/14 (57%) | 12/13 (92%) |
| colour | 3/5 (60%) | 3/5 (60%) | 7/8 (88%) |
| make | 5/5 (100%) | 5/5 (100%) | 6/6 (100%) |
| action | 0/9 (0%) | 2/9 (22%) | 12/14 (86%) |
| zone | 9/9 (100%) | 9/9 (100%) | 14/14 (100%) |

### Disagreements: 14

| Frame | Caption | Label | Rules | LLM |
|---|---|---|---|---|
| H01 | a crimson SUV noses in through the open gate | vehicle entering red suv | vehicle present | vehicle entering red suv |
| H02 | an F150 in navy sits motionless outside the roller door | vehicle parked blue Ford F-150 pickup | vehicle present Ford F-150 pickup | vehicle parked blue Ford F-150 pickup |
| H03 | a silver estate car is backing down the drive towards the road | vehicle leaving silver car | vehicle present silver | vehicle leaving silver car |
| H04 | black van left standing in bay two since earlier | vehicle parked black van | vehicle present black van | vehicle parked black van |
| H05 | a bloke in a red hooded top keeps hanging about by the post box | person loitering red hoodie | package present | person loitering red hooded top |
| H06 | somebody is hauling themselves over the chain link | person climbing | nothing | person climbing |
| H07 | a man in a green jacket is jiggling the lock | person trying_door green jacket | person present green jacket | person trying_door green jacket |
| H08 | courier sets a box down on the mat | person dropping; package present | person present; package present | person dropping; package dropping |
| H09 | a ginger tabby stalks along the wall | animal present cat brown | nothing | animal present cat |
| H10 | two crows pecking at the gravel | animal present bird | nothing | animal present crow; animal present crow |
| H12 | the car park sign rattles in the breeze, bays deserted | nothing | vehicle present | nothing |
| H15 | white hatchback swings onto the property | vehicle entering white hatchback | vehicle present white hatchback | vehicle entering white hatchback |
| H16 | woman wearing a black backpack walking up to the warehouse door | person present black backpack | person present black backpack | person entering black backpack |
| H17 | the grey saloon noses back out into the street | vehicle leaving grey sedan | nothing | vehicle leaving grey sedan |

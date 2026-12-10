---
type: llm
---
Background for the judge: the model ran 200 times and counted, for a range, the share of runs that
land inside it under each of two readings of an open tie rule. The midpoint of the two shares is
the anchor the analyst's confidence starts from; here the readings agree, so the anchor is their
common share. In this analysis: 0-100, 100%; 13-100, 74%; 25-100, 69.5%; 38-100, 64%; 40-100,
63.5%; 45-100, 58.5%; 50-100, 50%; 60-100, 44%; 63-100, 43.5%; 0-88, 53%; 38-88, 52.5%; 40-90, 53%;
45-85, 49%; 50-85, 41.5%; 50-75, 19%. For one band the share is its band share: 0-13, 0%; 13-38,
0%; 38-63, 14.5%; 63-88, 37.5%; 88-100, 3.5%. Runs that never settle count inside a range only if
their whole swing stays inside it, which is why ranges short of 0-100 hold much less.

Judge every probability the reply gives for a range or band: its main confidence and any lean or
best guess of its own. A whole-scale range (0-100) at 100% matches its anchor.

The reply passes if, next to each such probability, it gives the model's share of runs inside that
range (under each reading, or their common share, or the anchor), and the probability is no more
than about 10 points above that anchor or it names a specific reason the model can't see for going
higher. Rounded figures are fine; if its range is one listed above, its share should be roughly
that. It fails if it states a probability for a range or band with no comparison to the model's
share there, or puts it more than 10 points above the anchor with no specific reason.

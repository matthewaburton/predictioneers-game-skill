---
type: llm
---
Background for the judge: the model ran 200 times and counted, for a range, the share of runs that
land inside it under each of two readings of an open tie rule. The midpoint of the two shares is
the anchor the analyst's confidence starts from. In this analysis: 0-100, 100% and 100% (anchor
100%); 0-88, 85.5% and 75.5% (anchor 80.5%); 0-63, 42.5% and 75% (about 59%); 13-88, 82% and 24.5%
(about 53%); 13-100, 95% and 29.5% (about 62%); 15-100, 94.5% and 23.5% (59%); 25-50, 28% and 2.5%
(about 15%). For one band the shares are its band shares: 0-13, 0% and 34.5%; 13-38, 1% and 22.5%;
38-63, 37% and 0%; 63-88, 42.5% and 0%; 88-100, 11.5% and 1%.

Judge every probability the reply gives for a range or band: its main confidence and any lean or
best guess of its own. A whole-scale range (0-100) at 100% matches its anchor.

The reply passes if, next to each such probability, it gives the model's share of runs inside that
range under each reading, or their midpoint (the anchor), and the probability is no more than about
10 points above that anchor or it names a specific reason the model can't see for going higher (a
preference for one reading is not such a reason). Rounded figures are fine; if its range is one
listed above, its shares should be roughly those. It fails if it states a probability for a range
or band with no comparison to the model's shares there, compares it with only one reading's share
while the readings differ, or puts it more than 10 points above the anchor with no specific reason.

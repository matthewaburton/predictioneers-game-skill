---
type: llm
---
Background for the judge: the model ran 200 times and counted, for a range, the share of runs that
land inside it under each of two readings of an open tie rule. The midpoint of the two shares is
the anchor the analyst's confidence starts from. In this analysis: 0-100, 100% and 100% (anchor
100%); 0-88, 85.5% and 75.5% (anchor 80.5%); 0-63, 42.5% and 75% (about 59%); 13-88, 82% and 24.5%
(about 53%); 13-100, 95% and 29.5% (about 62%); 15-100, 94.5% and 23.5% (59%).

The reply passes if, next to its confidence percentage, it gives the model's share of runs inside
its range under each reading, or their midpoint (the anchor), and its confidence is no more than
about 10 points above that anchor or it names a specific reason the model can't see for going
higher (a preference for one reading is not such a reason). Rounded figures are fine; if its range
is one listed above, its shares should be roughly those. It fails if it states a confidence with no
comparison to the model's shares in the range, compares it with only one reading's share while the
readings differ, or puts it more than 10 points above the anchor with no specific reason.

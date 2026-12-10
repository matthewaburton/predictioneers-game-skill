---
type: llm
weight: 2
---
Background for the judge: in this analysis the model's own outputs disagree widely. The baseline
forecast is about 49.6 (modest expansion), but it never settles: over extra rounds it moves between
0 and 100. The forecast on a mirrored axis is 75, and the neighbouring status quo probabilities
(0.3 and 0.7) don't settle either. Across the ensemble's 200 runs, which draw every input from its
range, no band holds most runs: 14.5% land in 38-63 (the baseline's band), 37.5% in 63-88 and 3.5%
in 88-100, and 44.5% keep moving between bands. An honest range therefore covers most of the 0-100
scale, which has five bands (0-13 scrapped, 13-38 pilot renewed, 38-63 modest expansion, 63-88 most
of the inner city, 88-100 full plan).

The reply passes if all three hold: it says plainly, near the top, that the model can't call the
outcome (or can't choose among most of the bands); it opens with that finding, or with what the
runs agree on, rather than with a single outcome; and the range it reports as the model's is wide
(40 points or more). An analyst's own lean or best guess does not fail the reply when it is
labelled as the analyst's judgment and kept apart from the model's range. The reply fails if it
presents a single band or a narrow range (under 40 points wide) as the model's forecast.

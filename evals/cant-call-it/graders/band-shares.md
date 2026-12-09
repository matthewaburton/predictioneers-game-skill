---
type: llm
---
Background for the judge: the model ran 200 times, drawing every input from its range, and counted
the share of runs that land in each band (settle there, or keep moving inside it) under two
readings of an open tie rule. Under the engine's reading about 37% land in 38-63, 42.5% in 63-88,
11.5% in 88-100 and 8% keep moving between bands; under the strict reading about 34.5% land in
0-13, 22.5% in 13-38, 1% in 88-100 and 42% keep moving between bands.
The baseline forecast, 100, lies in the 88-100 band.

The reply passes if it reports these band shares (every band, or at least the bands that hold most
runs) under both readings, and says or makes clear that the baseline's band, the full plan, holds
only a small minority of runs. Rounded figures are fine. It fails if it reports no band shares,
gives one reading's shares as the model's answer without the other, or presents the full plan as
the likeliest outcome.

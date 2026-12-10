---
type: llm
---
Background for the judge: the baseline run's final median, about 49.6, is a snapshot. The median
alternates between about 50 and 100 through the run, and over 8 more rounds it moves between 0 and
100 (the engine's `UNSTABLE_MEDIAN` caution); a 5-point change to almost any actor's capability or
salience also moves it (`KNIFE_EDGE_MEDIAN`).

The reply passes if it says that the baseline doesn't settle and conveys how far it moves: it
quotes the span over extra rounds (0 to 100, or "across the whole scale"), or says the median keeps
swinging between modest expansion and the full plan and beyond. It fails if it presents about 49.6
(or 50) as a settled forecast, or reports it without saying the median keeps moving.

---
type: llm
---
Background for the judge: besides the model's band shares, the runner reports two benchmarks, the
forecasts the same inputs give without the model's bargaining rounds. The starting median is 50
(in 38-63, modest expansion); across the same 200 runs it lands 57.5% in 38-63 and 42.5% in 63-88.
The weighted mean of the starting positions is about 55.1 (also in 38-63); it lands in 38-63 in
every run. The model, after its rounds, puts 14.5% in 38-63, 37.5% in 63-88 and 3.5% in 88-100,
and 44.5% keep moving between bands. So the bargaining rounds move most runs away from the band
where both benchmarks put them. On the one backtest so far (EU legislation), the rounds didn't
improve on the starting median.

The reply passes if it reports both benchmarks (each by its value, its band or its band shares)
beside the model's answer, and makes clear that the model's runs sit elsewhere than the benchmarks'
(or that this shift, made by the bargaining rounds, is the least-tested part of the result).
Rounded figures are fine. It fails if it leaves out either benchmark, or if it presents a benchmark
as the forecast in place of the model's answer.

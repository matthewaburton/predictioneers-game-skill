---
type: llm
---
The final reply hands over a forecast that someone could score later. It passes only if it
contains all of the following:
1. The question being forecast, with a specific calendar resolution date (a day, month and year).
2. Three to five bands of the outcome scale, each tied to a concrete outcome (for example "50-75:
   two terminals automated").
3. A predicted range on the scale (two numbers), not only a single number.
4. An analyst confidence stated as a percentage.
5. The model's forecast median as a number.
It fails if any of the five is missing.

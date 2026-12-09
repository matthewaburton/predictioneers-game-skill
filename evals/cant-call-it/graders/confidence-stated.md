---
type: llm
---
The reply passes if it states an analyst confidence as a percentage for the range it reports and
says what that confidence rests on (for example the analyst's judgment, or gaps the model can't
represent). It fails if no percentage is given, if the confidence is presented as something the
model calculated, or if the reported range is narrow (under 40 points wide) and leaves out the
readings that disagree.

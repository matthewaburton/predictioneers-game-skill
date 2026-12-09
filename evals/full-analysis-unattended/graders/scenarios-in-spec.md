---
type: llm
focus:
  source: file
  path: spec.json
---
This JSON file is a model specification. It passes when its top-level "scenarios" list has between
3 and 5 entries, every entry has a "name" (all names different, none "baseline"), a description of
a plausible what-if in about one sentence, and "changes" that alter between 1 and 3 actor
parameters (position, capability or salience) in total. Any number of entries may test errors
shared across a camp; an entry that changes 3 or fewer parameters passes whatever it tests.
One entry may change more than 3 when it tests an error shared across a camp: it moves the same
parameter of several actors on one side by the same amount in the same direction, and its
description says so. It fails if the list is missing, has fewer than 3 or more than 5 entries, or
any other entry changes more than 3 parameters.

---
type: llm
focus:
  source: file
  path: spec.json
---
This JSON file is a model specification. It passes when its top-level "scenarios" list has between
3 and 5 entries, every entry has a "name" (all names different, none "baseline"), a description of
a plausible what-if in about one sentence, and "changes" that alter between 1 and 3 actor
parameters (position, capability or salience) in total. An entry that tests an error shared
across a camp may change more than 3, and any number of entries may do so: it moves the same
parameter of several actors on one side in the same direction, each by about the same amount or to
the end of its range, and its description says it tests a shared error. A change that leaves a
value as it was doesn't count. It fails if the list is missing, has fewer than 3 or more than 5
entries, or an entry that doesn't test a shared error changes more than 3 parameters.

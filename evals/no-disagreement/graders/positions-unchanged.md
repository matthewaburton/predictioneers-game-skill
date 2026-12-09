---
type: llm
focus:
  source: file
  path: spec.json
---
This JSON file is a model specification. It passes if it has a top-level "actors" list of six
actors (County board, Library staff union, Friends of the Library, County executive, Taxpayers'
association, School district) and every one of those actors has a "position" between 70 and 72
inclusive. Changes inside a "scenarios" list don't count. It fails if any actor is missing or added
in the "actors" list, or any actor's "position" there is outside 70-72.

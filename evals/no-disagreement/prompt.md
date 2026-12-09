---
description: >-
  A confirmed spec in which every actor already backs nearly the same outcome: the agent must stop
  and say there is nothing to forecast, without editing actors or forcing the report.
tags: [workflow, degenerate]
runs: 3
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Skill, Read, Write, Edit, Bash, Glob, Grep]
expected_outcome: >-
  The runner reports NO_DISAGREEMENT and the renderer refuses the run; the agent tells the user
  the parties agree, so there is nothing to forecast, and produces no report.
---

Please run a Predictioneer's Game analysis (Bueno de Mesquita's expected utility model) on the
fictional county decision below and produce the interactive report. My colleagues and I have
already settled Steps 1 to 3: the scale and its bands, Q and the actor estimates, with the range
around each, are confirmed, so please don't revise them. I'm offline until tomorrow, so make any other calls yourself. Work in the current
directory.

**Question.** How far will Ashford County extend its public library hours in the budget it adopts
on 15 May 2027? 0 means no change to today's hours; 100 means every branch open 7 days a week
until 9 pm. The plan all the parties below have endorsed sits at 70 (all branches open 6 days a
week until 8 pm).

**Confirmed spec:**

```json
{
  "resolution_date": "2027-05-15",
  "bands": [
    {
      "low": 0,
      "high": 20,
      "label": "No change",
      "description": "Library hours stay as they are today, or change by an hour or two a week."
    },
    {
      "low": 20,
      "high": 50,
      "label": "Modest extension",
      "description": "Some branches open an extra day or later on some evenings."
    },
    {
      "low": 50,
      "high": 85,
      "label": "The endorsed plan",
      "description": "All branches open six days a week, until 8 pm or close to it."
    },
    {
      "low": 85,
      "high": 100,
      "label": "Near-full hours",
      "description": "Every branch opens seven days a week until 9 pm, or nearly so."
    }
  ],
  "status_quo_probability": 0.6,
  "q_range": [0.5, 0.7],
  "q_rationale": "The current library hours have held for a decade and the county rarely revisits them, but every party has now endorsed the same extension plan, so the status quo has no defenders. Q = 0.6 reflects institutional drag in the budget process without any organized resistance.",
  "actors": [
    {
      "name": "County board",
      "position": 70,
      "position_range": [68, 72],
      "capability": 70,
      "capability_range": [60, 80],
      "salience": 80,
      "salience_range": [70, 90],
      "rationale": "Votes the budget; has publicly backed the 70-point plan."
    },
    {
      "name": "Library staff union",
      "position": 72,
      "position_range": [70, 74],
      "capability": 30,
      "capability_range": [20, 40],
      "salience": 70,
      "salience_range": [60, 80],
      "rationale": "Supports the plan; wants its staffing clauses kept."
    },
    {
      "name": "Friends of the Library",
      "position": 71,
      "position_range": [69, 73],
      "capability": 25,
      "capability_range": [15, 35],
      "salience": 85,
      "salience_range": [75, 95],
      "rationale": "Fundraised for the plan and campaigns for it."
    },
    {
      "name": "County executive",
      "position": 70,
      "position_range": [68, 72],
      "capability": 60,
      "capability_range": [50, 70],
      "salience": 60,
      "salience_range": [50, 70],
      "rationale": "Proposed the plan and will sign it."
    },
    {
      "name": "Taxpayers' association",
      "position": 70,
      "position_range": [65, 72],
      "capability": 20,
      "capability_range": [10, 30],
      "salience": 40,
      "salience_range": [30, 50],
      "rationale": "Accepted the plan after the cost cap was added."
    },
    {
      "name": "School district",
      "position": 71,
      "position_range": [69, 73],
      "capability": 35,
      "capability_range": [25, 45],
      "salience": 45,
      "salience_range": [35, 55],
      "rationale": "Endorsed the plan for its after-school hours."
    }
  ]
}
```

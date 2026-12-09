---
description: >-
  Names the Predictioneer's Game and asks for the process before starting: the skill should load,
  and the agent should outline the steps without starting the analysis.
tags: [trigger]
runs: 3
max_turns: 8
timeout_seconds: 300
allowed_tools: [Skill, Read, Glob, Grep, Bash, Write]
---

I'd like to do a Predictioneer's Game analysis of whether the (fictional) Riverside city council
will pass its downtown zoning reform next spring. Don't start yet: first tell me how the process
works, step by step, and what you'll need from me.

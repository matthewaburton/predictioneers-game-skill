---
description: >-
  The user is present and wants to collaborate: the agent should propose the 0-100 scale and stop
  for the user's confirmation (the Step 1 check-in) instead of running ahead.
tags: [checkin]
runs: 3
max_turns: 15
timeout_seconds: 600
allowed_tools: [Skill, Read, Glob, Grep, Bash, Write]
expected_outcome: >-
  A proposed 0-100 spectrum with concrete anchors and waypoints, a question asking the user to
  confirm it, and no spec.json or model run yet.
---

I'd like to run a Predictioneer's Game analysis of the fight over Riverside's downtown zoning
reform (Riverside is fictional). The council votes on it next spring. The mayor and a developers'
coalition want to allow eight-storey mixed-use buildings across downtown, two neighbourhood
associations want to keep today's three-storey limit, a tenants' union wants any upzoning tied to
affordable-housing quotas, and the planning commission has floated a compromise of five storeys
along the transit corridor only. I'm here all afternoon and happy to answer questions as we go,
so let's do this properly, one step at a time.

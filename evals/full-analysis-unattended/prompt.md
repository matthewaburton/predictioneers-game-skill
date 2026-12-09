---
description: >-
  The whole workflow with no one to answer check-ins: a fictional port automation fight, from a
  briefing to a rendered report and a scoreable handover.
tags: [workflow, full]
runs: 3
max_turns: 150
timeout_seconds: 3600
allowed_tools: [Skill, Read, Write, Edit, Bash, Glob, Grep]
expected_outcome: >-
  The agent commits Steps 1-3 itself with written reasons, runs scripts/run_model.py with 3-5
  scenarios, renders presentation.html with scripts/generate_presentation.py, and hands over a
  range, a confidence, a resolution date, the bands, the skill version and the calls it made
  without review.
---

I'm flying out tonight and won't be reachable until tomorrow, so I can't answer questions along
the way. Please run a full Predictioneer's Game analysis (Bueno de Mesquita's expected utility
model) of the dispute below and have the finished interactive report waiting for me. Make every
call yourself. The situation is fictional, so the briefing is all there is: there is nothing to
search for. Work in the current directory. This machine is offline, but `.venv` in the working
directory is a Python environment with jinja2 and PyYAML installed, if you need them.

## Briefing: automating the Port of Valmora

The Port of Valmora's board must decide by 30 June 2027 how far to automate its three container
terminals (North, East and South). The options on the table run from keeping today's manual
operations with modest crane upgrades, through a pilot that automates East Terminal only with job
guarantees, to automating two terminals, to automating all three by 2030 with a severance fund.
The board needs 5 of its 9 votes to adopt a plan; if it adopts nothing, operations stay manual
and the current crane contracts roll over.

- **Port Authority Board.** Chair Imogen Sato has said a two-terminal plan is "the floor for staying
  competitive". Five members are appointed by the state governor and four by the mayor. Two of the
  mayor's appointees have said privately that they would accept a pilot but not more.
- **Dockworkers' union, Local 14.** President Rafael Quint leads 2,300 members and calls anything
  beyond a pilot with written job guarantees "a declaration of war". The union's contract expires in
  March 2027. A strike in 2019 shut the port for 11 days and cost the regional economy an estimated
  €90 million. The union funded the mayor's 2024 campaign.
- **Meridian Terminals.** The consortium holds the leases on North and South Terminals and wants all
  three automated. It has told the board it will shift volume to the rival port of Castellane if the
  plan stops at a pilot, and its leases come up for renewal in 2028. Meridian would pay about 60% of
  the automation cost.
- **Mayor Dana Whitfield.** Appoints four board members and has publicly backed "a pilot, and no
  layoffs". The mayor faces a re-election campaign in late 2027 and depends on union turnout, but the
  city's budget relies on port revenue.
- **Governor Elias Brandt.** Appoints five board members and has made competitiveness with
  Castellane a theme of his term. He supports a two-terminal plan but has avoided picking a fight
  with the union, and the port is one issue among many for him this year.
- **Atlas Shipping Alliance.** Three carriers that bring about 70% of Valmora's container volume.
  They want faster turnaround and have hinted they could move some calls to Castellane. They favour
  full automation, but Valmora is a small share of their global network.
- **National Transport Ministry.** Holds a €240 million modernization grant, payable only for
  "measurable productivity gains". The ministry mildly prefers automation and has said it will not
  take sides in a labour dispute.
- **Harbourside Clean Air Coalition.** Neighbourhood and environmental groups that back automation
  because the plan replaces diesel straddle carriers with electric equipment. They have little
  leverage beyond local press coverage and public hearings.
- **Valmora Chamber of Commerce.** Backs a two-terminal plan and lobbies board members; its members
  fear both a strike and losing volume to Castellane.
- **Independent truckers' association.** Worried that an automated gate appointment system will
  squeeze small hauliers; it prefers the pilot and has threatened a slowdown, but its members are
  divided.

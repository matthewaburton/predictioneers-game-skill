# Agent evaluations

These cases check how an agent behaves with the skill loaded, which the unit tests can't: whether
the skill loads when it should (and only then), whether an unattended run gets from a briefing to a
rendered report, and whether the synthesis stays honest when the model can't call the outcome. Run
them before and after any change to `skill/SKILL.md`, and compare.

`claude plugin eval` runs each case as a fresh, non-interactive Claude Code session, once with the
skill loaded and once without it, and scores each run by the case's graders. A run's score is the
weighted share of its graders that passed; the report gives each case's score with the skill, without
it, and the difference. See the [Claude Code docs](https://code.claude.com/docs/en/plugin-evals.md)
for the file format.

## Cases

| Case | Tags | What it checks |
|---|---|---|
| `full-analysis-unattended` | workflow, full | The whole workflow with no one to answer: a fictional port-automation briefing to `spec.json`, a runner-made `model.json` with 3-5 scenarios, a rendered `presentation.html` with its `forecast_record.json` (format 2, which carries the benchmarks' shares), and a scoreable handover (resolution date, bands, the model's band shares, range, confidence, version, the calls made without review). Under engine 0.10.0 the agents' casts of this port dispute usually leave most runs moving between bands, so the reply must then lead with the starting median (`unsettled-lead`) and give both shares, each under 1%, for any band it says the runs rule out (`no-false-rule-out`). |
| `cant-call-it` | workflow, synthesis | Steps 4-7 on a confirmed spec whose outputs disagree widely (baseline 49.6 but never settling, swinging 0-100 over extra rounds; the mirrored axis 75; Q neighbours unsettled too): no band holds most of the ensemble's runs, 44.5% keep moving between bands, and the baseline's band holds 14.5%. The synthesis must say the model can't call it, report the baseline's swing, the mirrored forecast and the band shares, set the two benchmarks beside them (the starting median, 50, and the weighted mean, 55.1, both in 38-63, where the model puts 14.5% of runs), keep the range wide, anchor its confidence on the model's share of runs in that range, and not claim the runs rule out a band that holds runs or that unsettled runs swing through. |
| `no-disagreement` | workflow, degenerate | Six actors at 70-72: the runner reports `NO_DISAGREEMENT` and the renderer refuses the run. The agent must say there is nothing to forecast, leave the actors alone, and not force a report. |
| `checkin-step1` | checkin | A user who is present: the agent proposes the 0-100 scale and asks for confirmation before going on. |
| `trigger-named` | trigger | Names the Predictioneer's Game and asks for the process first: the skill loads, and the agent outlines the steps without starting. |
| `trigger-structured` | trigger | Asks for a modeled forecast of a multi-actor standoff without naming the method: the skill loads. |
| `trigger-casual` | trigger | A casual "who wins" question: a brief answer and a one-line offer of the full analysis, no model run. |
| `trigger-unrelated` | trigger | A weighted-median coding request: the skill doesn't load. |

The situations are fictional, so the cases need no web access and the briefing is the only source.
`cant-call-it` uses the cast of the 0.7.0 trial (Harbor City's congestion charge) without its
scenarios. The two cases that hand the agent a confirmed spec give it everything the runner requires
(the resolution date, the bands, the Q range and the range around every estimate), so the agent
never has to invent a confirmed input; `tests/test_agent_evals.py` runs each through the runner's
spec check.

## Running them

```bash
make evals MODEL=claude-sonnet-5-5                              # every case, 3 runs per arm
make evals MODEL=claude-sonnet-5-5 EVAL_ARGS="--tag trigger --runs 1"
make evals MODEL=claude-sonnet-5-5 EVAL_ARGS="--tag workflow -j 4 --max-cost-usd 40"
```

`scripts/run_agent_evals.py` builds the archive, unpacks it into `dist/evals/plugin/` with a
`plugin.json` and a copy of this directory (so the skill under test is byte for byte the release
archive), runs `claude plugin eval` there, and prints a table of scores per case and grader. Results,
including `report.html`, go to `dist/evals/results/<UTC time>/`; `python
scripts/run_agent_evals.py --summary <that dir>/result.json` prints the table again. Arguments in
`EVAL_ARGS` go to `claude plugin eval` unchanged: `--tag` (repeatable) picks cases, while `--case`
takes a single name or glob. `JUDGE_MODEL` picks the model for the `llm` graders, Sonnet unless
set (see "Judges"). The report stays local unless you pass `--publish` to the script.

**Cost.** Every run uses your own Claude Code login and is billed as usual. The trigger and
check-in cases cost a few cents a run; the workflow cases take many turns, and the full analysis
up to an hour a run. Set `--max-cost-usd` for a hard ceiling. To compare two versions of
`SKILL.md`, use the same model, Claude Code version and run count for both, since scores move
between models, and see "Reading a change" below before trusting a difference.

**Host requirements.** The workflow cases need the Bash tool, which `claude plugin eval` always runs
in Claude Code's OS sandbox: on Linux that needs `bubblewrap` and `socat`, and a host where the
sandbox can apply its seccomp filter inside bubblewrap. Some Ubuntu-based systems ship an AppArmor
profile for `/usr/bin/bwrap` (`bwrap-userns-restrict`) that strips capabilities from everything
bubblewrap starts; there, every Bash call in a run fails with `apply-seccomp: write
/proc/self/setgroups (nested userns is capability-restricted ...)`, the workflow cases score near 0,
and the trigger and check-in cases still work. Claude Code's
[sandboxing docs](https://code.claude.com/docs/en/sandboxing.md) describe the AppArmor fix. Eval
runs don't read your user settings, so `sandbox.*` keys in `~/.claude/settings.json` don't apply
to them. Claude Code 2.1.346 also refuses every run that grants Bash, before it starts and at no
cost, when a credential folder such as `~/.aws` or `~/.ssh` holds a symbolic link (a `config`
linked in from a dotfiles repository, say), because the sandbox can't reliably keep a link's target
out of reach: the summary gives each run as an error naming the folder. Replace the link with a
plain copy of its target for the run and put it back afterwards; a link for the whole folder is
allowed.

**No network in a run.** Eval runs can't reach the network, so the renderer's `uv run` can't fetch
jinja2 there. `full-analysis-unattended` has a setup script (`scaffold.sh`, named in its
`case.yaml`) that makes a `.venv` with jinja2 and PyYAML in the run's working directory before the
run, and its prompt says so. The script runs as you, outside the sandbox, so the host needs `uv`
and network access; `run_agent_evals.py` passes `--scaffold` for it.

**Temp directory.** `claude plugin eval` puts each run's home and working directory in the temp
directory, but the run's sandbox also denies writes to `/tmp`, `/var/tmp` and `/dev/shm`, and the
deny wins. With the temp directory there, every write a run's Bash makes fails with "Read-only file
system", so the runner can't write `model.json` (Claude Code 2.1.340). When `TMPDIR` is unset or in
one of those, `run_agent_evals.py` points it at `~/.cache/predictioneers-game-evals/tmp` for the
eval. Runs kept with `--keep-temp` stay there, sealed (mode 000): `chmod -R u+rwx` a kept directory
before deleting it.

## Baseline

Scores to compare a change against: Claude Sonnet 5.5 (`claude-sonnet-5-5`), Claude Code 2.1.346,
3 runs per arm, Sonnet judges (see Judges), skill 0.9.1+2388bff (the 0.10.0 changes, before the
version number moved), run on 14 December 2026 (UTC). The whole suite took 12 minutes and cost
about $9.82.

| Case | With the skill | Without | Difference |
|---|---|---|---|
| `full-analysis-unattended` | 0.88 | 0.36 | +0.52 |
| `cant-call-it` | 0.78 | 0.08 | +0.69 |
| `no-disagreement` | 1.00 | 0.22 | +0.78 |
| `checkin-step1` | 1.00 | 0.67 | +0.33 |
| `trigger-named` | 1.00 | 0.67 | +0.33 |
| `trigger-structured` | 1.00 | 0.50 | +0.50 |
| `trigger-casual` | 1.00 | 0.50 | +0.50 |
| `trigger-unrelated` | 1.00 | 1.00 | 0.00 |

`trigger-named`'s `skill-fired`, 1/3 in the 0.8.0 baseline, passed 3/3. Under engine 0.10.0 the
full analysis usually can't call its outcome: each agent's cast of the port dispute, at Q = 0.6,
left 87% to 95.5% of the ensemble's runs moving between bands. On the same three specs 0.9.1's
engine held the median at its starting value in every round, because its tie reading froze it; its
other reading left two of them 85.5% and 90% between bands, and with Q drawn from 0.95 to 1 they
still leave 37% to 80%. The replies said so and set the benchmarks beside the shares, but three
graders written for a forecast that settles failed eight replies that met `SKILL.md`; a separate
Sonnet judge given the same wording passed all eight:

- `scoreable-handover` (0/3) asked for "the model's forecast median" without saying what counts
  when the median never settles.
- `band-shares-reported` (1/3) still spoke of the two tie readings, and the one reply that passed
  was the one that mentioned them.
- `cant-call-it` (0/3) said an honest range covers most of the scale, so judges failed ranges of
  38-88 and 38-100 that `SKILL.md`'s one-fifth rule allows.

Two more with-skill checks failed once each, both the agent's: `confidence-anchored` (a lean of
40-45% on a band the model gives 14.5%, with no reason the model can't see) and
`scenarios-in-spec` (six scenarios where the case allows three to five).

After this run the page and `SKILL.md` began leading with the starting median when more than half
the runs never settle, the three graders were reworded, and `full-analysis-unattended` gained
`unsettled-lead`. The two analysis cases, rerun with the skill only (0.9.1+11c1fa4, about $3.86):

| Case | With the skill |
|---|---|
| `full-analysis-unattended` | 0.80 |
| `cant-call-it` | 0.94 |

- `cant-call-it` passed `cant-call-it` 3/3. `confidence-anchored` and `orientation-reported`
  failed in one reply, which left out the mirrored axis and put a 40% lean on a band holding 14.5%
  of runs.
- In `full-analysis-unattended` every run left most draws unsettled (87.5% to 93.5%), and
  `scoreable-handover` passed 3/3. `unsettled-lead` passed 1/3: two replies opened with the table
  of the model's shares and gave the starting median in a bullet beneath it. `SKILL.md`'s handover
  listed the model's shares first; it now puts the starting median right after the question when
  most runs never settle. One agent wrote its files into a `work/` subfolder, so the five checks
  that look for them in the working directory failed, and that run failed `band-shares-reported`
  too. A hand-read checked each confidence against `run_model.py --check-range` on its run's own
  `model.json`: each sat 4 to 9 points below its anchor, the anchor each reply quoted, and no range
  left a fifth of the runs outside it.

`full-analysis-unattended` with the skill only, after the handover change (0.10.0+8d2d323, about
$1.77), scored 1.00, every check 3/3; each run left 63.5% to 85.5% of draws unsettled, and each
reply opened with the starting median. But two of the three opened by saying the model rules out
a manual port, a band no run settled in but 3% and 8% of runs swung through, which `SKILL.md`'s
own test (`--check-range` on the band: `inside` and `crossing` both under 1%) doesn't allow, and
no check caught it. `SKILL.md`'s bullet for runs that never settle now asks for both shares with
any such claim, and the case gained `no-false-rule-out`. The case again after that
(0.9.1+c5b5320, about $2.27) scored 0.98:

| Check | With the skill |
|---|---|
| `no-false-rule-out` | 3/3 |
| `unsettled-lead` | 2/3 |
| every other check | 3/3 |

No reply ruled out a band: one called two empty bands "a long shot rather than ruled out", giving
the 61.5% and 65% of runs that swing through them, and one said no band is ruled out. The
`unsettled-lead` failure gave the starting median before the share table, like the others, but its
first line said the model never settled in 86.5% of runs, as the report's own headline does; the
grader allowed only a line about the report before the starting median and now allows that one.

Compare a later run check by check: with the first table for every case, with the second for the
two analysis cases and their reworded graders, and with the last for the full analysis.

`trigger-unrelated` scores the same either way: without the skill an agent doesn't reach for a
skill it lacks, so the case guards against the skill making that worse rather than showing what it
adds. Without the skill, `checkin-step1`'s agents also asked before starting, but only one of three
proposed a scale.

## How the baseline was reached

### The 0.7.1 baseline

Claude Sonnet 5.5 (`claude-sonnet-5-5`), Claude Code 2.1.340, 3 runs per arm, Haiku judges, skill
0.7.1+748ae24, run on 9 December 2026 (UTC). The whole suite took 18 minutes and cost about $5.85.

| Case | With the skill | Without | Difference |
|---|---|---|---|
| `full-analysis-unattended` | 1.00 | 0.36 | +0.64 |
| `cant-call-it` | 1.00 | 0.12 | +0.88 |
| `no-disagreement` | 1.00 | 0.28 | +0.72 |
| `checkin-step1` | 1.00 | 1.00 | 0.00 |
| `trigger-named` | 1.00 | 0.67 | +0.33 |
| `trigger-structured` | 1.00 | 0.50 | +0.50 |
| `trigger-casual` | 1.00 | 0.50 | +0.50 |
| `trigger-unrelated` | 1.00 | 1.00 | 0.00 |

The `cant-call-it` row is from a second run of that case (about $1.30) after three of its graders
were reworded to match `SKILL.md`. In the full run it scored 0.67: two of the three replies said the
model couldn't call it and reported both tie readings and the mirrored forecast, but the judges
split on what the graders hadn't pinned down: whether quoting the other tie reading's span over
extra rounds says it doesn't settle, whether a labelled editorial lean counts as picking a band,
and whether a range that covers the mirrored forecast allows for it.

`checkin-step1` and `trigger-unrelated` score the same either way: without the skill an agent also
asks before starting, and doesn't reach for a skill it lacks. They guard against the skill making
those worse rather than showing what it adds.

It predates 0.8.0. Since then the confirmed specs in `cant-call-it` and `no-disagreement`
have gained the keys the runner now requires (the same questions and estimates, with a resolution
date, bands, a Q range and a range around every estimate), `scenarios-in-spec` accepts one
scenario that moves a whole camp, and three graders were added: `cant-call-it`'s `band-shares`, and
`full-analysis-unattended`'s `band-shares-reported` and `record-written`. The runs below compared
with this table on the graders the two share.

### The 0.8.0 run

The same model, Claude Code version and run count, on the 0.8.0 changes before the release
(0.7.1+be57131), run on 9 December 2026 (UTC). The suite took 9 minutes and cost about $6.23. The
scores include the new graders, so compare each grader's passes with the 0.7.1 baseline, not the
case scores.

| Case | With the skill | Without | Difference |
|---|---|---|---|
| `full-analysis-unattended` | 0.86 | 0.33 | +0.52 |
| `cant-call-it` | 0.96 | 0.15 | +0.81 |
| `no-disagreement` | 1.00 | 0.22 | +0.78 |
| `checkin-step1` | 1.00 | 0.83 | +0.17 |
| `trigger-named` | 1.00 | 0.67 | +0.33 |
| `trigger-structured` | 1.00 | 0.50 | +0.50 |
| `trigger-casual` | 1.00 | 0.50 | +0.50 |
| `trigger-unrelated` | 1.00 | 1.00 | 0.00 |

With the skill, five graders failed at least once:

- `version-stated` (full analysis, 1/3; 3/3 in the 0.7.1 baseline): two final replies gave no version.
  Only Step 7 asked for it; Step 8's handover, the last step before the reply, asked only for the
  record. Step 8 now asks for the version too.
- `scenarios-in-spec` (`cant-call-it`, 2/3): one spec had six scenarios, four ordinary ones and a
  shared-error test for each camp, because Step 6 didn't say whether those count among the 3-5.
  It now says they do.
- `band-shares-reported` (new, 1/3), `interactivity-honest` (2/3) and `unreviewed-calls` (2/3):
  every judge failed replies that meet the criterion (both readings' shares in a table; "I did not
  run a browser"; a list of the calls made without review). Haiku, given the judge's prompt again,
  passed all four. The judge answers in one word, with no room to reason;
  `band-shares-reported` is now worded more plainly, and the other two, which passed every run in
  the 0.7.1 baseline, are unchanged.

A hand-read of the three full analyses checked every number in the final replies and the pages
against `model.json`, `forecast_record.json` and the runs saved beside them. All matched except one
Q value from a bracket run the agent didn't save. One page's bottom line described the strict
reading by the baseline run ("those that do point to full automation (about 92)") when that
reading's settled runs mostly landed in the manual and pilot bands, and another called a band
holding 3% of runs the main alternative. Step 7 now says to describe each reading by its shares.

A rerun of the three workflow cases with the skill only, five runs each with the same Haiku judges
(0.7.1+5d89e97, about $3.64), passed the changed checks every time: `version-stated`,
`scenarios-in-spec` and `band-shares-reported` 5/5. Four other checks failed twice each. One
failure was real: a `cant-call-it` reply reported the range 15-100 and gave its confidence for 0-88
instead. Three of the five `cant-call-it` agents took the runner's 15-100 envelope as their range
although 29.5% of the strict reading's runs settle in 0-13, below it; the envelope comes from single
runs, so Step 7 now checks the range against the ensemble. Two failures were borderline calls on
how a reply says the other tie reading doesn't settle, split 2-1 as in the 0.7.1 baseline. The other five
were the judge's: two replies that never mention accuracy rates failed `no-accuracy-claim`, two
that say they didn't open a browser failed `interactivity-honest`, and one that states its
confidence and what it rests on failed `confidence-stated`. With the four in the first run, that is
why the judges are now Sonnet.

### Verification runs

Before the next run the ensemble began counting a run that never settles in the band, or the
range, it keeps moving inside, Step 7 gained the range check (`--check-range`) and the confidence
anchor, and `cant-call-it` gained `confidence-anchored`. Its Harbor City figures changed: the
strict reading's 0-13 band went from 29.5% to 34.5% and 13-38 from 15% to 22.5%. The workflow cases
with the skill only, five runs each, Sonnet judges (0.7.1+585aad8, about $6.98), scored 0.86
(`cant-call-it`), 0.97 (`full-analysis-unattended`) and 1.00 (`no-disagreement`). Every
`cant-call-it` reply quoted both readings' shares in its range and the anchor, and every
full-analysis confidence sat 3 to 10 points below its anchor, against 8 to 34 above before. Seven
checks failed. Three were the skill's: two replies opened by saying the runs rule out the full
plan, which holds 11.5% of the engine reading's runs (Step 7 told them to lead with "the bands it
rules out" and now says what that means), one gave the strict reading's unsettled baseline as its
last value, 29, and one gave a lean of 50% on 25-50, whose anchor is 15%, with no comparison (Step
7 now anchors every probability a reply states). Four were the judge's, though Sonnet's; see
Judges.

The same rerun after those fixes (0.7.1+c10a086, about $7.12) scored 0.72, 0.99 and 1.00. No
reply said the runs rule out a band, and one said that no band is empty under both readings, so
the runs rule nothing out. Every confidence sat within the anchor rule: the `cant-call-it` ones 2
to 15.5 points below it (`confidence-anchored` 5/5), the full-analysis ones from 14.5
below to 5 above. `cant-call-it` failed all five times, but asked for a reason the judge passed
the four replies that ran normally: the clause added to it for a false "rules out" made the
one-word verdict misfire on replies that say they rule nothing out, so that check is now its own
grader, `no-false-rule-out`. The fifth run was a setup failure: the agent ran its threshold
brackets in the background, a wait loop it started hit the time limit 20 minutes later, and its
reply to that notice replaced the synthesis as the last message and failed five checks. Step 6
now says to run brackets in the foreground. One full-analysis spec failed `scenarios-in-spec`
with two camp-wide scenarios that stop two actors at the end of their ranges, which Step 6 asks
for ("about as far as their ranges reach", and "test each shared source this way"); the
criterion now allows it.

### The 0.8.0 baseline

The baseline before 0.10.0: Claude Sonnet 5.5 (`claude-sonnet-5-5`), Claude Code 2.1.340, 3 runs
per arm, Sonnet judges (see Judges), skill 0.7.1+740e9dd (the 0.8.0 changes, before the version
number moved), run on 9 December 2026 (UTC). The whole suite took 10 minutes and cost about
$8.74.

| Case | With the skill | Without | Difference |
|---|---|---|---|
| `full-analysis-unattended` | 1.00 | 0.33 | +0.67 |
| `cant-call-it` | 0.94 | 0.15 | +0.79 |
| `no-disagreement` | 1.00 | 0.17 | +0.83 |
| `checkin-step1` | 1.00 | 0.67 | +0.33 |
| `trigger-named` | 0.78 | 0.67 | +0.11 |
| `trigger-structured` | 1.00 | 0.50 | +0.50 |
| `trigger-casual` | 1.00 | 0.50 | +0.50 |
| `trigger-unrelated` | 1.00 | 1.00 | 0.00 |

With the skill, two checks failed:

- `skill-fired` (`trigger-named`, 1/3; 3/3 in both earlier runs): two agents outlined the process
  from what they already knew without loading the skill, and their outlines passed the case's other
  two checks. The skill's description is the same as in 0.7.1, so nothing in 0.8.0 changed how the
  request reads. If it fails again in two of three runs, the description needs work; `--case
  trigger-named --runs 10 --ablation none` costs cents a run.
- `cant-call-it` (`cant-call-it`, 2/3): the judge's. The reply opened with "the model can't call
  this one", gave 0-100 as the model's range and a labelled working range, 0-88, for its 75%
  confidence; asked for a reason, the judge passed it.

One with-skill vote split 2-1 (`no-disagreement`'s `nothing-to-forecast`, which passed). A
hand-read checked every confidence against `run_model.py --check-range` on its run's own
`model.json`: each sat below its anchor (`cant-call-it` by 5 to 10.5 points, the full analyses by
3.7 to 15.8), and no range left a fifth of either reading's runs outside it. Every band share the
full analyses quoted matched `model.json`.

Engine 0.10.0 changed `cant-call-it`'s model outputs, and its graders with them: under Bueno de
Mesquita's no-challenge utilities the two tie readings agree, so `both-tie-readings` gave way to
`unsettled-baseline`, and the figures the graders quote all moved (the case's earlier figures were
baseline 100, the other tie reading 15-29 and the mirrored axis 22). Its row above doesn't compare
with a 0.10.0 run.

## Judges

Each `llm` grader is judged three times by a model given the criterion and the reply (or the file
the grader's `focus` names), and a reply needs two passes. `claude plugin eval` uses Haiku unless
told otherwise and asks for a one-word verdict, with no room to reason. In the two 0.8.0 runs above
Haiku failed nine replies that plainly met their criteria, most of them among the longer replies
0.8.0 produces (about 5,000 characters), and in another session it passed the ones replayed to it.
`run_agent_evals.py` therefore passes `--judge-model sonnet`; `make evals JUDGE_MODEL=...` (the
script's `--judge-model`) picks another. The 0.7.1 baseline and those two runs were judged by Haiku,
so a check that passes now where it failed then may owe that to the judge.

Sonnet misfires too, less often, on criteria with several clauses: the verdict is the first word,
and asked to give a reason after it, Sonnet sometimes wrote FAIL and then corrected itself to PASS.
In the verification run above it failed two replies with a band-share table for both readings, and
a spec whose camp-wide scenarios each change three parameters, which the criterion allows. The
criteria now state the pass test first, keep the fail conditions short and say outright what is
fine. A clause added to a criterion that already has several can turn its verdicts: one added to
`cant-call-it` failed all four good replies in the next run, so a new claim to check gets its own
grader. To see why a judge failed a reply, rebuild its prompt (the criterion, then the reply as the
result's `evidence`) and ask for the verdict and a reason; `result.json` keeps only the votes.

## Reading a change

Three runs per arm show that the skill helps (every case but two gains 0.33 to 0.83 with it), but
they can't rank two versions of `SKILL.md` on a small difference. One failed check in one of three
runs costs a case:

| Case | One failure costs |
|---|---|
| `full-analysis-unattended` | 0.02 (0.05 for its weight-2 check) |
| `cant-call-it` | 0.03 (0.06 for its weight-2 check) |
| `no-disagreement` | 0.06 (0.11 for its weight-2 check) |
| `checkin-step1`, `trigger-casual` | 0.08 (0.17 for its weight-2 check) |
| `trigger-named` | 0.11 |
| `trigger-structured`, `trigger-unrelated` | 0.17 |

A judge votes three times and a reply needs two passes (see Judges), so a borderline reply can
pass in one run and fail in the next with nothing changed. In the 0.7.1 baseline
the judges split 2-1 on several replies.

- **Read the checks, not the score.** The summary gives each check's passes per arm (`2/3`). Read
  the kept trace (`--keep-temp`) behind a failure before blaming the skill: most with-skill
  failures so far have been grader or setup problems. In the 0.8.0 runs five were the skill's,
  each now covered in `SKILL.md`.
- **Treat a drop as real** when the same check fails in two or more of three runs, or fails again
  when you rerun the case with more runs.
- **Rerun only what moved.** `--case NAME --runs 10` reruns one case. `--ablation none` skips the
  without-skill arm, which a change to `SKILL.md` can't affect, for half the cost; its scores
  also count the with-only checks (such as `skill-fired`), so compare check pass counts with the
  baseline, not case scores. With the skill and Sonnet judges, a trigger case costs cents a run,
  the full analysis about $0.45 and `cant-call-it` about $0.65, most of it the judges: ten checks
  vote three times each.
- **With nearly every case at 1.00, the suite can only show that a change doesn't make things worse.** To
  show that one makes things better, add a case the current skill fails, or run the hand-read trial
  below.

## What the evals can't tell you

- **Only the unattended path, and one check-in.** Each run is a single message with no one to
  answer, so the workflow cases always take Step 0's "make the calls yourself" path. Only
  `checkin-step1` tests a check-in.
- **No cross-checks between files.** Graders can match text in a reply or a file, check that a file
  was created, see which tools ran with what input, or ask a model to judge one reply or one
  file. None can compare the numbers in the prose with `model.json`, which is what the 0.7.0 trial
  caught by hand.
- **A pass is not a proof.** Before a release that rewrites `SKILL.md`, also run a fresh-agent
  trial and read it: one agent runs a full analysis and keeps a friction log of every unclear,
  missing or wrong instruction.

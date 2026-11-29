## Change

<!-- What does this pull request change and why? Reference the incident (e.g. OPS-201). -->

## Evidence (Day 3)

- [ ] `python -m pytest`: ___ passed, ___ expected lab failures, **0 regressions**
- [ ] Local quality gate (`python scripts/run_quality_gate_locally.py --base upstream/main --head HEAD --out var/ci-local/ops-201`): PASS / BLOCK
- [ ] Lab tasks solved (Gate C): ops201 __/7 · lab_d3_s2 __/6 · lab_d3_s3 __/13 · lab_d3_s4 __/6
- [ ] Secret scan: no secret value added (findings, if any, are reported by rule, location and fingerprint only)
- [ ] Dependencies: unchanged / changed (explain below)

## AI review (advisory)

- Report: `reports/day3/ai-review.json` · mode: mock / live
- The AI review does not decide PASS/BLOCK. The `quality-gate` check does.

## Risks and open items

<!-- Unsolved lab tasks, known limitations, anything a reviewer should look at first. -->

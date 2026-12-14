<!-- hive:builder vVERSION -->
**Builder: opened this pull request for #45.**

**Summary.** Adds fail_under = 80.

**Acceptance criteria** (the Builder's claim; CI and review are the check)
- [x] CI fails below 80% (met: fail_under in pyproject.toml)

<details>
<summary>Tests and self-review</summary>

**Tests.** mise run test: 70 passed

**Self-review** (one panel review round)
- Addressed: Reworded the CLAUDE.md line.
- Declined: Add --cov to addopts (Out of scope.)

</details>

Closes #45

<sub>[Workflow run](https://github.com/o/r/actions/runs/1)</sub>

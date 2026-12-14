<!-- hive:inspector vVERSION -->
**Inspector: changes requested.**

**Action needed (Builder).** Address the blocking and major findings below. The hive's `rework` starts.

**Summary.** Adds a bounded log capture.

**Key points**
- **blocking** `src/pkg/client.py` line 12: Handler ignores the level. Filter is applied late.
- **minor** `src/pkg/client.py` line 12: Handler ignores the level. Filter is applied late.
- Only a person merges this: it touches `uv.lock` (`human-merge`).

<details>
<summary>Acceptance criteria</summary>

- [x] Bounded capture (met: Tested.)

</details>

<sub>[Workflow run](https://github.com/o/r/actions/runs/1)</sub>

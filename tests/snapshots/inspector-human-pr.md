<!-- hive:inspector vVERSION -->
**Inspector: would request changes.**

**Action needed (author).** Consider the findings below. This is advice on a pull request a person opened and merges; it neither approves nor blocks.

**Summary.** Adds a bounded log capture.

**Key points**
- **major** `src/pkg/client.py` line 12: Handler ignores the level. Filter is applied late.

<details>
<summary>Claims</summary>

- [x] Bounded capture (met: Tested.)

</details>

<sub>[Workflow run](https://github.com/o/r/actions/runs/1)</sub>

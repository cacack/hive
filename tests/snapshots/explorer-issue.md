**Explorer: recommends a test.**

**Summary.** The error path has no test. A regression would drop input silently.

- **Kind:** `untested-code`, code with no test.
- **File:** `src/parse_1.py`
- **Test to add:** Feed a truncated file and check the error names the line.

Opened by the hive Explorer on a schedule. The Planner triages it like any
other issue, and only a maintainer decides whether it is built.

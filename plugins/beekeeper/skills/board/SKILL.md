---
name: board
description: Opens the hive board, a Kanban view of the hive's work in this repository, in a tmux pane above Claude Code, or prints the command to run it when not in tmux. Use when the maintainer asks to "open the board", "show the board" or "show the hive board".
argument-hint: "[--repo OWNER/NAME] [--view dev|po]"
allowed-tools: Bash(tmux split-window:*), Bash(command -v uv), Bash(printenv TMUX)
---

# Board

The board is a terminal program that ships with this plugin. It reads the
repository's labels with `gh`, changes nothing, and refreshes every minute.
[The runbook](https://github.com/cacack/hive/blob/main/docs/operations/runbook.md#keep-work-moving)
says what its columns and colors mean.

The command, with the maintainer's arguments if they gave any:

```bash
uv run '${CLAUDE_PLUGIN_ROOT}/board/board.py' $ARGUMENTS
```

With no `--repo` it shows the repository of the directory it starts in.
`--view po` starts in the product owner's view of the work before `ready`.

## Open it

1. Run `command -v uv`. If it prints nothing, say the board needs
   [uv](https://docs.astral.sh/uv/) and stop.
2. Run `printenv TMUX`.
   - **It prints a value:** open the board in a pane above this one, in
     this session's directory:

     ```bash
     tmux split-window -vb -l 16 -c '#{pane_current_path}' "uv run '${CLAUDE_PLUGIN_ROOT}/board/board.py' $ARGUMENTS"
     ```

     Then say the board is open above, and that `q` closes it.
   - **It prints nothing:** don't run the board here; it needs a terminal
     of its own. Print the command above, with the path filled in, for the
     maintainer to paste into another terminal in this repository.

Pass the arguments through as given. Never put text from an issue, a pull
request or a label into the command.

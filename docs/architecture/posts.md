# Posts: the shape of what the hive writes

Decision [0021](../decisions/0021-posts-standard-and-shape.md) sets one
shape for every post. A script writes the frame; the model writes only the
summary, key points and its question or directions. Part 1 of
[#103](https://github.com/cacack/hive/issues/103) covers the Judge.

## The shape

1. **Marker:** hidden, first line, unchanged.
2. **Headline:** one bold line from the frame: role, then outcome in words.
3. **Action needed:** only when someone must act. It says who and what,
   with the choices.
4. **Summary:** one to three sentences from the model.
5. **Key points:** a short list.
6. **Details:** collapsed with `<details>`. Only the frame writes that
   HTML, never on a line with model text.
7. **Footer:** one short line with the run link.

Frame-written HTML (the footer's `<sub>`, a details block) always sits on
a line of its own, so the per-line plain-text checks see what renders.

## Judge posts

The Judge has no details section. Its summary is the ruling's `reasons`,
and its key points are the `directions`.

| Post | Headline | Action needed |
| --- | --- | --- |
| Ruling: merge, merged | Judge: merged. | None. |
| Ruling: merge, held for a person | Judge: merge held for a person. | A maintainer should review and merge. It names why the scripted checks held the merge, and adds the Judge's `question` if there is one. |
| Ruling: rework | Judge: rework needed. | None from a person: the Builder addresses the directions. It adds the `question` if there is one. |
| Ruling: a person decides | Judge: a person decides. | A maintainer decides. It carries the Judge's `question`. |
| Rejection (the ruling failed validation) | Judge: could not rule. | A maintainer should look: remove `needs-human` to retry, or decide the pull request. The reason follows as the summary. |

## Other roles

To do, tracked in [#103](https://github.com/cacack/hive/issues/103):

- Planner posts: to do.
- Builder posts: to do.
- Inspector posts: to do.

## Gallery

[`tests/snapshots/`](../../tests/snapshots/) holds one rendered sample of
each Judge post. A test fails when a render differs from its snapshot; the
test file says how to regenerate them.

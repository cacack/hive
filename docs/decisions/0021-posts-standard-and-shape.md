# 0021: One writing standard for the content of posts; one shape, in code, for their frame

Status: accepted, 2026-12-14. Answers cacack/hive#102 and cacack/hive#103.

## Context

Every post the hive makes has two parts. A script writes the frame: the
marker, the heading, the section names, the labels and links
([0002](0002-think-act.md)). The model writes the content: the summary,
the criteria evidence, the findings, the reasons, into fields its schema
defines. Both parts make the posts hard to read today.

- **The frame doesn't say what matters first.** Every post starts the
  same way, with the role, a parenthetical disclaimer, then a summary,
  whether it is an approval or a question for the maintainer. On #96 the
  Judge's question came last, under "For the maintainer", after a dense
  paragraph.
- **The content has no standard.** Each charter has a length or two
  ("two to four sentences") and the plain-text rule, which is about
  safety, not readability. The model writes for itself: function names,
  line numbers, several claims in one paragraph, the criterion restated
  before its evidence.

Both kinds of reader suffer. A maintainer has to read a whole post to
learn whether anything is needed from them. A role that reads another
role's post (the Judge reads the Builder's claims and the Inspector's
review) gets the same dense prose.

## Decision

**The standard governs the content; the shape governs the frame.** They
are separate on purpose. The frame is code, so it can't be prompt
injected and it can be tested. The content is the model's, so it can
only be guided.

### The writing standard (#102)

- One file under `plugin/`, `plugin/standards/writing.md`, holds the rules
  for every model-written field. No charter repeats them. Each charter
  keeps only its fields' definitions (what each is for, and who reads it)
  and the plain-text safety rule.
- Every role's session receives that one file, delivered by its workflow.
  The read-only roles have no Skill tool, so the standard reaches them as
  instructions, not as a skill. This fits
  [0020](0020-shared-skills.md): a standard, not orchestration.
- The rules, in short:
  - lead with the outcome;
  - say what's needed, from whom, with the choices;
  - plain English: short sentences, common words, active voice,
    American English;
  - one point per sentence or bullet;
  - be specific and name things;
  - write for the reader, not the code;
  - no hedging, and "Unverified:" once where it applies;
  - don't repeat what the frame shows;
  - keep evidence to one short clause.

  The file has the full text.

### The post shape (#103)

Every post, from every role, has the same shape:

1. **Marker:** hidden, first line, unchanged.
2. **Headline:** one bold line from the frame: role, then outcome in
   words.
3. **Action needed:** only when someone must act. It says who and what,
   with the choices. The frame's own facts (labels, retry steps, why a
   merge was held) and the model's question or directions both go here.
4. **Summary:** one to three sentences from the model.
5. **Key points:** a short list of criteria, findings, and paths.
6. **Details:** collapsed. Only the frame writes the HTML for it, and
   never on a line with model text.
7. **Footer:** one short line, with the run link.

- `docs/architecture/posts.md` specifies each post type.
  `tests/snapshots/` holds one rendered sample of each. A test fails when
  a render function's output changes, so a change to a post's shape is
  reviewed as text.
- The Builder's and Inspector's outputs gain a `question` field for the
  maintainer, as the Judge's has, so "Action needed" can carry the
  model's ask. It is empty when nothing is needed.

## Consequences

- A reader learns the outcome and any action needed from the first two
  lines of any post. The rest is there for those who want it.
- All role prose follows one standard, kept in one file. A change to it
  reaches every role at the next release and pin move, like the charters
  ([0004](0004-pinned-checkout.md)).
- Post shapes become reviewable: a pull request that changes one shows a
  snapshot diff.
- The plain-text floor is unchanged. Frame-written HTML and model text
  never share a line, so the per-line checks
  (cacack/hive#85) still see exactly what renders.
- The standard can only guide the model, not enforce it. The schema's
  field purposes and lengths, and the Inspector's and Judge's reading of
  each other's posts, are what keep it honest.

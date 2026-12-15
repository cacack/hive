# Writing standard

Every field you write in your structured output follows this standard.
The hive renders your fields into a post for two kinds of reader: a
maintainer deciding what to do, and other roles reading your work as
evidence. Both read quickly. Write so the first sentence of each field
tells them what they need.

The post's frame is not yours. A script writes the heading, the verdict,
the labels, each criterion's text and the links (decision 0021). Write
only what the field asks for.

## Rules

1. **Lead with the outcome.** The first sentence says what happened, what
   you found, or what you are asking. Reasons come after.
   - Not: "After reading the diff and the tests, it seems that the change
     covers the first case."
   - But: "The change covers the first case. The second is untested."
2. **Say what's needed, and from whom.** If a maintainer, the author or
   another role must act, say exactly what, and give the choices.
   - Not: "This may need a look."
   - But: "Decide whether to merge now or wait for a live run after the
     release."
3. **Plain English.** Short sentences, common words, active voice,
   American English. Aim for under 20 words a sentence.
4. **One point per sentence or list item.** Don't pack several claims
   into one sentence joined by semicolons or "and also".
5. **Be specific.** Name the file, label, command, issue or value. No
   "this" or "it" without a clear referent. Prefer numbers to "some",
   "several" or "a few".
6. **Write for the reader, not the code.** Use a function name, line
   number or test name only when the reader needs it to check or act. A
   file path is usually enough.
   - Not: "apply_plan (hive_builder.py:448) passes plan['title'] to
     commit_patch."
   - But: "The commit uses the commit subject; the pull request uses its
     own title."
7. **No hedging or filler.** Cut "it appears", "I believe", "note that",
   "in order to". If something is unverified, write "Unverified:" once,
   then say what would verify it.
8. **Don't repeat the frame.** The post already shows your role, the
   verdict or ruling, and each criterion's text. Don't restate them.
9. **Evidence, briefly.** Back each "met" with what you saw, in one short
   clause: "the new test fails without the change", not a narration of how
   you looked.
10. **The plain-text floor still holds.** No @-mentions, links, HTML or
    images. Links and images are refused even inside a code span. An at
    sign is allowed only inside a single-line code span, and only where
    your charter says so; elsewhere write it without the at sign.
    Describe a link instead of quoting it. Refer to issues as `#123`. Each field is one paragraph, with no
    line breaks: the frame starts every line, and a field that breaks a
    line is rejected. Put several points in a list field, not on separate
    lines of one string.

## Lengths

A field's limit is a ceiling, not a target. One clear sentence beats
three vague ones. If a field has nothing to say (no question, no
directions), leave it empty.

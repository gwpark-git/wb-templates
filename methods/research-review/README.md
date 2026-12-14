# Where did I leave my question?

[AI-generated text](#ai-assistance)

Keep the question in your own words in the research record you already use.
Give it a stable heading or identifier. If you want help with only part of
the work, identify that part separately. A short working instruction can
serve a different purpose from the question that motivated it.

Use these three small Org tables to return to a point you left open.
They have no scientific content. You can keep them beside the original,
edit them by hand and use them without any software.

## Choose a question and your own criteria

Copy [the example](example.org) or use Python 3.11 or later from this
folder. This command prints a blank form for a question you identify
as `Q1`. Copy the output into your own case. Keep the original question,
its revision and the meaning of your local identifiers there.

```sh
python3 -B review.py --new Q1 r1 preparation private
```

Add only the criteria you want. For instance, if you have chosen **notation**
and **weak formulation** as two separate matters to inspect, add
`--criterion notation --criterion weak-formulation`. You may instead choose
one, neither or an entirely different criterion.

| Possible heading | What to keep there if you choose it |
|---|---|
| Physical quantity | Your question about the identity or definition of a quantity |
| Mathematical notation | Your question about the notation used |
| Weak formulation | Your question about the form of a weak formulation |
| Theoretical reasoning | Your account of the argument or assumptions you want to examine |
| Numerical technique | Your identification of a technique, such as FEM |
| Implementation | The edition and location of the code you selected |
| Verification | References to the checks and limits you chose to inspect |

These are separate questions. Recording a technique leaves the theoretical
argument open. No field supplies an answer to another. The worksheet
requires no sequence and assigns no preferred criterion.

## Keep the evidence and the stopping point

* **review_case** names the exact question, its edition, the intended
  use and the local scope. Use a separate excerpt when the question,
  audience or purpose changes. Keep the earlier case with its owner.
* **review_steps** gives each entry the next consecutive number. Append
  a row for the criterion you worked on. Choose `open`, `deferred`,
  `recorded`, `reopened` or `set-aside`. A deferral needs a return point.
  A recorded or set-aside step needs the identifier of your note.
  A dash in an optional note or return field means no pointer supplied.
  Keep your words, uncertainty and reasons in the note. A recorded step
  means only that a pointer was entered.
* **review_inputs** holds the source identifier, exact edition and locator
  you chose for one criterion. Use `requires` for a prerequisite, `limits`
  for a qualification, `objections` for a challenge or `context` for
  background. A source may serve different purposes. Keep its references
  separate. Leave this table empty when you have chosen none.

Keep any scientific links you enter directly at their authoritative source.
Show only the specific relationship you entered, in its stated direction
and scope. Neither these tables nor a review of two sources creates a link.
The [reader](review.py) has no scientific link input or output. It does
not interpret your question, select research material or launch work.

## Return after an interruption

Try the supplied **editorial** example. The owner paused layout at page
four and recorded a separate note about delivery. Read the tables, then
identify an edition change and an unavailable objection. The last two
checks deliberately return status 3.

```sh
python3 -B review.py < example.org
python3 -B review.py --only layout --current draft=v2 < example.org
python3 -B review.py --current draft=v3 < example.org
python3 -B review.py --absent review < example.org
```

The layout step still says deferred. Its objection stays visible even if
the referenced source is unavailable. The delivery entry stays as recorded.
Append this row at the end of the steps table in your copy to mark a return.

```org
| 5 | layout | reopened | n3 | rev-2 |
```

Supply `--question-edition r2` to flag a change to the original question.
Check actual access and versions with your source owner before supplying
any observations. `--current` is repeatable for different sources. An
unreported edition stays unchecked. A matching identifier alone verifies
neither contents nor access. A changed pointer calls for inspection. You
decide whether the work is affected.

### Input, privacy and recovery

Pass only the three labelled tables through standard input. The reader
accepts one excerpt up to 128 KiB and 80 selected criteria. Use short
identifiers starting with an ASCII letter or digit and containing letters,
digits, dots, underscores or hyphens, at most 96 characters. Full SHA-256
values fit. Retain the original language, paths and locators with the
owner. Use a short local key for a longer label. Tables use one row per
line with the header shown in the example.

The script opens no referenced files, writes no records, uses no network
and calls no model. Keep the output with the same audience as the excerpt.
A filter changes the display only. In particular, `--absent` describes
a missing source. It does not conceal an identifier or enforce access.
Never include pointers the reader may no longer see. Inspect the earlier
entry only within the current authorization.

Status 0 means the selected view has no reported change or loss. Unknowns
may remain. Status 3 flags a reported change or loss in that view. Other
nonzero statuses indicate invalid input or invocation. Restore the original
excerpt after a mistaken edit. Recheck the authorized source and repeat the
read with its actual edition. Use `--json` for a structured reading.
Run `python3 -B -m unittest -v test_review` to replay the [tests](test_review.py).

## Author and project information

Gunwoo Park directed Agentic Workbench and the separation between
assistance with the work and authorship of scientific connections.

### AI assistance

OpenAI Codex prepared the form, helper, tests and guide under his direction.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| Research review worksheet | Gunwoo Park, wb-templates. Record the revision used. Retain the [MIT license](LICENSE) when copying the folder. |
| Runtime | Python standard library. Retain the PSF and bundled notices for an interpreter you redistribute. |

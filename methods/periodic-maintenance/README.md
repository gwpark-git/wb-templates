# Did a shelf rename hide a box?

[AI-generated text](#ai-generation-details)

A reading room displays three boxes. Each box has a permanent identity and a
shelf name. One day two shelves receive the same name. The archive still has
three boxes. The reader sees only two entries.

The catalogue says only the locator depends on shelf names. The display is
supposed to count boxes by ID. Checking the display independently reveals the
missing dependency. Decide whether to correct the display, revise the mapping
or investigate the requirement with its owner.

## Replay the example

Copy this directory, including its license. Select a trusted copy of
`wb-periodic-audit` 0.2.0 and Python 3.11 or later. From the copied directory
pass the actual path of the comparison program.

```sh
python3 -IB replay.py /path/to/wb-periodic-audit/scripts/maintenance.py
```

[The sample](archive.json) has three `boxes` with `box` IDs and `shelf`
names. The `terms` govern the entire reading. The retained `reviewed`
digest identifies the initial frame built in [the exercise](replay.py).
Keep that approval record outside changeable inputs in a real project.
Only the explicitly selected Python program is run. The example uses
standard input and output and needs no service, database or private files.

| Step | What you can see | Decision |
|---|---|---|
| Initial | Three box IDs and three visible entries | No routine trigger in the sample. |
| Duplicate | Three IDs and two visible entries | The recorded dependencies select `locate` alone. |
| Observed | The reading room reports the count discrepancy | Also inspect `display`. Its failure lies outside the recorded paths. |
| Governance | The access terms cannot be verified | Withhold both uses even if the labels look right. |
| Restored | The same three entries and comparison digest return | The original reading is reproducible. The display defect still needs its own decision. |

The comprehensive comparison selects both uses in every step. That is the
start of an inquiry into whether distinct shelves should be the display key.
The exercise neither changes a real archive nor starts an audit.

## Can another reader use the same rule?

A local rule lists column names. A caption editor uses a separate label.
The owner reviewed that rule for one reader. Predict what needs a new check
if the caption changes, a second reader asks to use the rule, or the review
disappears. For this optional exercise, use the same Python environment with
reviewed copies of Periodic Audit 0.2.0 and Security Intake 0.3.0.

```sh
python3 -IB review_use.py /path/to/maintenance.py /path/to/security_intake.py
```

[The exercise](review_use.py) sends synthetic facts to the two programs.
Each row starts from the original case. `inspect` shows which recorded uses
Routine Maintenance selects. `current_reader` gives Intake's advice on the
one proposed use. The comparison digest identifies the inputs for that row.

| Change | What to expect |
|---|---|
| Edit only the caption | Check the caption. The reader can consider reusing the local finding within its limits. |
| Change the recipient | Reopen the reader decision even though the rule has the same bytes. |
| Lose the review | Hold reuse of the reader decision. Check the original evidence. |
| Lose the shared access condition | Withhold both uses until their governing condition is resolved. |
| Observe an unlisted rule | `new_inputs` flags an addition. The current reader's result says nothing about adopting the new rule. |

All outputs leave `authority_granted` false. The example changes no actual
grant or installation. Its record identifiers are synthetic. For a real
decision recover the old record independently, check the current grant and
verify the use at the destination. The first archive exercise still works
without Security Intake.


## Adapt the method

1. Name the decision, the receiving owner and one outcome you could disprove.
   Choose a stable identity for each input. A document title alone can change.
2. Build the frame from inspected originals. Look at `uses`, `evidence`
   and `limits` separately. Use `controls` only for conditions governing
   every reading. Keep a partial review open. Keep the approved frame and
   digest at their owner.
3. Observe actual current membership independently. Start with one change,
   predict the affected route, and use a separate original or recipient to
   test a route outside the prediction. Keep the evidence for a failed check.
4. After the owner decides, test the correction, the adverse case and
   restoration. Document which finding led to the next version. Never add a
   scientific relationship by analogy with these operational records.

A project using an ontology can obtain the incidence from its own model.
Retain the original directions, assumptions, alternatives and unexamined
areas there. A project with only a hand-reviewed table can use the same
comparison. For the input fields and exit statuses read
`references/maintenance.org` in the selected Plugin. Org headings `*`
and `**` play the same role as Markdown `#` and `##`.

## Author and project information

Gunwoo Park directs Agentic Workbench (wb). This is a synthetic teaching
example. The archive and its evidence do not describe an actual collection.

## AI generation details

OpenAI Codex assisted with the examples, checks and documentation under
Gunwoo Park's direction.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| wb archive exercise | Gunwoo Park. Keep [the MIT license](LICENSE) with the sample and script. Record the selected revision and reviewed frame when reporting a run. |
| wb Periodic Audit 0.2.0 | The separate comparison program uses the Plugin's MIT license and scope notice. Retain both with copies. |
| Python | Python Software Foundation and contributors. The exercise prints the actual interpreter version. See the selected distribution's license and bundled notices. |
| wb Security Intake 0.3.0 | The optional exercise compares the new use with a previous decision. Keep the Plugin’s MIT notice with copies. |

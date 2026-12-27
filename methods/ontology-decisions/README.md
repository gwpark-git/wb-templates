# Which records can we afford to lose?

**An introduction to ontology and change impact** · Gunwoo Park, Agentic Workbench [Worksheet source](report.qmd) · [Run the example](#reproduce-the-reading) · [Authorship](#documentation-provenance)

A colleague converts dates in a register. Both copies contain 800 rows. One entry reads **03/04**. Did the conversion preserve 3 April or 4 March?

The number and the date illustrate the problem. The [example records](../../ontology/reference/records.json) describe what an editor could check. They contain no actual register. A count can reveal a missing row. Even a perfect count leaves the date convention open. We need to ask two questions separately.

1. Can another person **check this conversion**?
2. Can they **use the same interpretation in a second register**?

## Start with one sentence

“The conversion uses the incoming register.” In this sentence, a procedure acts on a material. The word *uses* tells us which way to read the arrow. Reversing it would say the register uses a procedure. Our [definition](../../ontology/reference/template.json) allows the first statement. The editor must still establish that it happened.

An **ontology** is the shared vocabulary and the rules for using it. It tells us which things we can name, what a relationship means and which kinds of things it can connect. A **map** draws the statements we have recorded. A **matrix** arranges selected evidence so we can compare cases. For instance, take the four saved questions as rows and the evidence they use as columns. A cell can tell us *why* something matters.

| Question | Latest count | Parser log | Column rule | Date objection |
|---|---|---|---|---|
| Check conversion | One option | Other option | Required | — |
| Reuse dates | Via the check | Via the check | Required | Remains open |
| Identify intake key | — | — | Required | — |
| Identify review key | — | — | Required | — |

This small table combines direct uses and the one dependency marked “via”. The program returns individual rows. A dash means no use here was recorded. It says nothing about a question we forgot to ask. The last two questions concern the spelling of a column at two stages. The editor allows comparison of those labels and has left their identity open.

## Predict a failure before running the tool

For the first question keep the input and output statements, including the materials they name, and the rule about permitted columns. Add either the corrected hand count (`log`) or a log from a program that read the rows. The older count explains a correction. Advice from the records desk helps a reader and cannot authorize a transfer.

Use the saved question as written for this exercise. A separate history table records when the corrected count became known and when the owner withdrew it. At knowledge step 5 the withdrawal applies from step 4. A historical inquiry needs both cutoffs. The loss trials below do not silently change either cutoff or apply that later withdrawal.

| Withhold just these records | Questions reached | Status labels changed | Can someone check the conversion? |
|---|---:|---:|---|
| Nothing | 0 | 0 | Yes, two routes |
| Latest count | 2 | 0 | Yes, parser only |
| Count and parser log | 2 | 1 | No route remains |
| Column rule | 4 | 3 | No. Both checks remain, but the permitted use is unknown |
| Date objection | 1 | 0 | Yes. Reuse remains disputed |

*Reached* means there is a declared path from the missing record to a question. The second row loses one option. The status still says `review`, which means there is enough material to inspect. A person must perform the check. The second question stays in `conflict` in every row. Removing the record of a disagreement cannot settle it.

Why count both columns? The hand count appears as an endpoint of **two** of the five recorded statements. The column rule appears in **none**. Yet all four questions rely on that rule. Counting neighbours on this particular map would give the editor a poor backup priority.

## What becomes difficult as a project grows?

- **Finding a missing link.** If one type of arrow could join any two different items, 10 items allow 10 × 9 = 90 ordered pairs. At 100 items the ceiling is 9,900. Types and owners narrow the search. Most pairs may have no connection. Keep a reason and a source for the ones you use.
- **Following a change.** A naming correction in one group may change another group's interpretation. Write down who supplied the name, when it applied and whether the receiver agreed to the same meaning. A shared label alone gives you a question to ask.
- **Recognizing a common dependency.** Two teams may store different checks beside the same original. Losing that original defeats both. Trace the conditions shared by the alternatives.
- **Choosing what to test.** Ten separately removable inputs give ten single-loss tests, 45 pairs and 1,024 subsets including the intact case. Start with shared conditions and plausible joint failures. Record which combinations you left out. These counts describe possible tests. Observed links, failure rates and execution times require separate evidence.

For a short task one sentence and a checklist may suffice. Keep a structured record when later decisions must distinguish versions, shared prerequisites, objections or alternatives. Retire a view that no longer informs a decision. Retain the evidence needed to explain earlier decisions.

## A small optimization you can solve by hand

The editor wants to **keep as few of the two check records as possible**. Count each retained record once. The original, conversion, output and column rule are held fixed. Assume that losing a record leaves the other one intact. This is a planning exercise. All saved evidence stays intact.

| Kept | Number | Ordinary review | If the count is lost | If the parser log is lost |
|---|---:|---|---|---|
| Neither | 0 | No | No | No |
| Count | 1 | Yes | No | Yes |
| Parser log | 1 | Yes | Yes | No |
| Both | 2 | Yes | Yes | Yes |

For ordinary review either single record minimizes the count. If review must survive the loss of either one, only keeping both qualifies. Require review after loss of the column rule as well and **none** of the four choices qualifies. Protecting that rule is a different proposal to test.

This conclusion depends on the objective, the four allowed choices and the failure cases. Both methods could share an error. If the goal is saving time, measure collection, review and recovery time on comparable cases. Repeat the checks under the proposed workflow. A smaller file count does not measure those costs or prove the conversion correct.

## Reproduce the reading

Read the tables without software. In the complete distribution, open `methods/ontology-decisions/views/report.html` locally. It links to the short slide presentation. The controls select saved observations. In a source checkout, use the rebuild steps below. To reproduce them from the source, use Python 3.11 or later on POSIX and a trusted copy of **wb-ontology 0.1.1**. From the wb-templates collection root with wb-plugins beside it, run the following in one shell. Adjust only the Plugin path for a different layout. No installation or active Session Profile is required.

```sh
plugin="$(cd ../wb-plugins/wb-ontology && pwd -P)"
tool="$plugin/scripts/ontology.py"
work=$(mktemp -d)
python3 -IB "$tool" init ontology/reference/template.json "$work/register" --records ontology/reference/records.json
python3 -IB "$tool" matrix "$work/register" relations
python3 -IB "$tool" impact "$work/register" --without log
python3 -IB "$tool" show "$work/register" repeat --without terms
python3 -IB "$tool" ask "$work/register" ontology/reference/question.json
python3 -IB methods/ontology-decisions/replay.py --plugin "$plugin"
```

The [saved worksheet](observations.json) and its report record the original 0.1.0 run. The replay accepts the current 0.1.1 reader or the original 0.1.0 reader. It checks the original file digest and requires every observation and input digest to match. Only the reader version can differ. To save a new comparison with the actual reader version, add `--save "$work/current.json"` to the last command. Choose an unused path.

For the missing hand count, `result.reached` lists **six records**, including the missing record and three statements. Only **two questions** appear as keys in `result.changes`. For `repeat`, `altered` is true because the manual route has gone. Compare the `before.status` and `after.status` fields for each question. **Zero status labels change.** The parser route still permits review.

With the column rule absent, `result.assessment.available_routes` still lists `manual` and `parser`, while `evidence_complete` is false. The last question was never stored. It lacks `need:receipt` and inherits the objection. [The check](replay.py) compares independent predictions with 32 choices of missing inputs and four policies under three goals, then confirms the original reading. It checks the [saved observations](observations.json) byte for byte. An input change calls for review. Keep the older results.

Use [the seven views](../../ontology/METHOD.org) to inspect which statements, reasons, changes or proposed transfers were recorded. [The archive](../../ontology/README.md#try-a-different-ontology) counts storage slots with a different vocabulary. [Adopt a method](../../ontology/ADOPTION.org) when you can name one decision, its owner, the audience and an example that would change the outcome. A project may choose its own method.

## How to apply this to a research note

Start with “Could a colleague recover the figure I reviewed?” Name the figure, data edition, procedure, settings and stated limits. Ask what would remain if the data file were replaced. A plot can remain viewable when a rerun is impossible. Keep separate questions for seeing the plot, reproducing it and accepting its interpretation.

The researcher decides whether any scientific relationship belongs in the record and enters it directly. Matching notation, a common numerical method or agreement between two computed values cannot supply that decision. The operational example makes no scientific link.

## Rebuild the worksheet

Use a complete, trusted collection and Quarto 1.8.26. After replaying the checks above, run the following from the same directory. The renderer uses the existing comparison style and a fresh output directory.

```sh
python3 -IB methods/ontology-decisions/render.py --quarto "$(command -v quarto)" --output "$work/worksheet"
```

Open the new `report.html` and its linked `slides.html` offline. [Report source](report.qmd) · [Slide source](slides.qmd) · [Display code](panel.js) · [Style](worksheet.css). The renderer validates the recorded input digests and builds a display from saved results. Replay is a separate operation.

## Documentation provenance

Gunwoo Park directed the work and set the scientific authorship boundary. OpenAI Codex assisted with the lesson, code and checks. The case is fictional.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| Worked example and review method | Gunwoo Park, wb-templates. Retain the [MIT grant](LICENSE), [Template notice](../../ontology/NOTICE.md) and the input versions. The worksheet lists full SHA-256 values. |
| wb-ontology 0.1.0 | Gunwoo Park, wb-plugins. Retain the Plugin's own MIT license and NOTICE.md if copying its code. |
| Tools | Python uses the PSF license. Quarto 1.8.26 uses MIT for its own code. Keep upstream terms for any runtime you redistribute. The [comparison style](../../documentation/examples/quarto-comparison/README.md) has its own MIT grant and notices. |

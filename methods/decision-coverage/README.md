# Which decision did we leave out?

[AI-generated text](#ai-assistance)

You checked every step of showing a table on screen. Can a colleague
send the same table elsewhere? First check what the study actually covered.

## Try it on paper

An owner identified six uses for one internal review. Both columns
describe decisions under review. Nothing leaves the review.

| Source | View the table | Export the table |
|---|---|---|
| Table | Required input | Required input |
| Legend | Bounds the interpretation | No role examined |
| Style | Optional context | No role examined |
| Notice | No role examined | Bounds the permitted use |
| Unsettled rights | No role examined | Objection to export |

Checking only required inputs finds two uses. Checking all three roles
in the first column still misses the export decision. Replacing the
objection with a second copy of the notice gives six rows again. The
number alone cannot expose the omission.

## Replay the omissions

From a copy of this folder with Python 3.11 or later, run

```sh
python3 -B check.py
python3 -B -m unittest -v test_check
```

[The worksheet](check.py) compares triples of source, decision and role.
An independently specified owner list supplies the expected uses. Try
the six cases. Only the restored case has all rows, with no extras or
duplicates. Even then, the objection remains. The full answer explains
why the export must wait. A blank cell records no assessment.

For your own use, keep the same authorized scope and cutoff on both
sides. Use separate input lists. Change one direction or one role
and examine both the missing and extra rows. Restore the original
triples, then check whether the evidence behind each decision is still
current. The [tests](test_check.py) cover all six cases and malformed
owner rows. The example uses no plugins, services or private data.

**Limit.** This exercise checks membership. It cannot certify the
owner list, assess the adequacy of the evidence or authorize an action.
A change of audience or of the question needs a fresh review.

## Can a technique fill a missing argument?

Run `python3 -B calculations.py` for a test of record types. One blank
form reserves distinct places for the question, theoretical reasoning,
mathematical formulation, numerical treatment, implementation, observation
and verification. Only the numerical field is filled. FEM is a numerical
technique. See what happens if a program copies it into the reasoning
field. Even a complete set of rows can contain a misplaced entry.

[The example](calculations.py) uses the triple check to identify this
substitution and then restores the original blank. A missing entry stays
unknown. Restoring the form says nothing about the underlying research.
Only the researcher can supply a scientific connection. The worksheet
neither pairs studies nor recommends related material.

## Author and project information

Gunwoo Park directed Agentic Workbench (wb).

### AI assistance

OpenAI Codex assisted with the synthetic worksheet, tests and guide.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| Example | Gunwoo Park, wb-templates, decision coverage. Keep the [MIT license](LICENSE) with copies. Cite the revision of the worksheet you used. |
| Runtime | Python standard library. Retain the PSF and bundled notices for the interpreter if redistributed. |

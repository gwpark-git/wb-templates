# Ontology and relationship analysis

[AI-generated text](#documentation-provenance)

**Gunwoo Park · Agentic Workbench**
Template collection 1.0.0 · English · Two independent working examples

A colleague wants to check a data conversion. The latest hand count is
missing, but a parser log survives. Is the check still possible? And can the
same conversion be reused for a different register? These are two different
questions. The first can retain a complete route while the second remains
disputed.

![Two checks share a purpose. Either log can support the conversion check. A separate objection about date order remains for reuse.](reference/reading.svg)

An **ontology** defines what can be named and what a recorded connection
means. A **matrix** shows one selection of those records as rows. **Relevance**
is the job a particular input does for a particular question. Here the
earlier count explains a correction, while a field restriction is essential.

Choose [review](reference/template.json) to trace evidence or
[archive](archive/template.json) to locate a recording and count storage.
Both are editable data files. The archive has no question roles, argument
rules or review matrices. It uses typed storage locations and counts.
Neither example requires a live service, an agent or an existing project.

## Run the review example

Use Python 3.11 or later on POSIX and a trusted copy of **wb-ontology 0.1.0**
from wb-plugins. Its local entrypoint is `scripts/ontology.py`. Keep the
whole Plugin directory. Native skill installation is optional. From this
Template directory set `plugin` to that directory's absolute physical path.
Keep the shell for subsequent examples.

```sh
tool="$plugin/scripts/ontology.py"
work=$(mktemp -d)
python3 -IB "$tool" init reference/template.json "$work/register" --records reference/records.json
python3 -IB "$tool" matrix "$work/register" impact --without log
python3 -IB "$tool" show "$work/register" release --without caution
python3 -IB "$tool" ask "$work/register" reference/question.json
```

Look at `repeat` in the first result after initialization. The `parser`
route survives. Withdrawing `caution` in the second result leaves a conflict.
In the last result the new question lacks `need:receipt` and inherits the
objection about date order. No one has approved reuse. See the [review method](METHOD.org)
for the seven views, timing, directed comparisons and an exercise by hand.

## Try a different ontology

```sh
python3 -IB "$tool" init archive/template.json "$work/storage" --records archive/records.json
python3 -IB "$tool" walk "$work/storage" r1 --depth 2
python3 -IB "$tool" matrix "$work/storage" occupancy
```

The two slips connect reel `r1` to carton `c1` and that carton to the east
bay. The second round assigns three slots in the east and four in the west.
The first round remains in the source. Changing the round in a new view
changes the population. The calculation does not prove that the slips or
allocations match the physical contents.

## Begin your project

```sh
python3 -IB "$tool" init reference/template.json "$work/start" --project study --audience "study team"
python3 -m json.tool "$work/start/records.json" "$work/draft.json"
python3 -IB "$tool" check "$work/start"
```

The new edition contains zero entries. Edit only the draft. The
[adoption guide](ADOPTION.org) shows the first item, a later correction,
a migration beside older files and a separate definition built from
scratch. You can also read that guide and the JSON by hand without the
Plugin. Never install code from project records.

For a repeatable check run `python3 -IB check.py --plugin "$plugin"`.
The [verification guide](VERIFICATION.org) explains the invented projects,
expected refusals and limits. Keep the [worksheet](practice.md) with your
own observations. Only copy records your intended audience may inspect.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| Ontology Template collection | Gunwoo Park, 1.0.0. The review method 1.0 and archive method 1 ship under the [MIT license](LICENSE). Retain [NOTICE.md](NOTICE.md) and the edition digest of your selected inputs. |
| wb-ontology and Python | Record the Plugin version, its own MIT notice and the actual Python version. Check the interpreter license and bundled notices when distributing it. Your project records keep their own terms. |

## Reading the guides

Open an Org file as plain text in any editor. A line beginning with
`#+title:` is metadata. One or two leading stars mark a heading or
subheading. A link such as `[[file:README.md][Introduction]]` names a
file and a label. A source block shows an example and does not execute
when read as text.

## Author and project information

Gunwoo Park directs Agentic Workbench. The collection demonstrates how
a researcher can choose a representation and preserve the conditions
under which a record is useful.

## Documentation provenance

OpenAI Codex assisted with the documentation, illustrative diagram, invented
records and checks under Gunwoo Park's direction. All names, events, counts
and outcomes in the two examples are instructional fixtures.

## Can I reuse an existing definition?

Try one real question against a small reviewed record. Select a compatible definition only if the kinds, directed statements and evidence roles preserve the meaning of that question.

<!-- wb:diagram ontology -->
```mermaid
flowchart TD
    accTitle: Can I reuse an existing definition?
    n_need["One question and its source"]
    n_match{"Does the definition fit?"}
    n_custom["Keep a distinct definition"]
    n_draft["Record the evidence and its limits"]
    n_valid["Validate references and directions"]
    n_out["Inspect the answer and a missing source"]
    n_need --> n_match
    n_match -->|No| n_custom
    n_custom --> n_draft
    n_match -->|Yes| n_draft
    n_draft --> n_valid
    n_valid --> n_out
```
<!-- /wb:diagram -->

Keep separate vocabularies when necessary. A comparison between scopes needs an explicit basis and direction. Review any inference with the source owner.

[Mermaid source](diagrams/ontology.mmd) · [Diagram provenance](#documentation-provenance)

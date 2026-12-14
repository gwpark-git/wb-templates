# Can I still follow this reference?

[AI-generated text](#ai-generation-details)

An index points to a note defining when a timer starts. A colleague edits
the note to exclude loading. The index still points to the same file.
Would you use that file to explain an earlier run?

This small example from Agentic Workbench (wb) lets you compare the **declared
relationship** with the **edition you can verify**. All data are invented.
There is no simulation, real run, account, agent or need for a server.

## Try it by hand

Read [the index](index.org), [the clock definition](clock.org) and the
[selection](selection.json). Org is plain text. Its `*` and `**` headings
correspond to Markdown `#` and `##`. The selection fixes the source IDs,
relative paths, owner, raw SHA-256 digests and outgoing `related` IDs.
The index and the clock refer to each other. A cycle supplies no second
observation. Check one direction at a time.

| Moment | What changed | What the index declares | Target you can verify |
|---|---|---|---|
| Original | The selected bytes are present | clock | clock |
| Edited | The clock starts later | clock | None in this reading |
| Restored | The exact earlier bytes return | clock | clock |

The counterfactual is important. A different start event changes what
the number means, even if a particular pair of runs has the same duration.
The test can locate the definition. It cannot certify that anyone used
that clock or saved time.

## Check the selected file

From this directory with Python 3.11 or later, compare the full digest with
the `clock` row. Use a disposable copy if you want to test an edit. Restore
from your original. Preserve the expected digest throughout the exercise.

```sh
python3 -B -c 'from pathlib import Path; import hashlib; print(hashlib.sha256(Path("clock.org").read_bytes()).hexdigest())'
```

With a reviewed copy of wb Project Knowledge 0.1.3 on POSIX, set
`PK` to its package directory. The first command shows the selected
descriptor. The second returns `checked_related` with the matching target.
A changed origin refuses the query. A changed target disappears from the
second answer. An empty list leaves other possible evidence unknown.

```sh
python3 -B "$PK/scripts/resolve_knowledge.py" --root . --selection selection.json --source index --mode related
python3 -B "$PK/scripts/resolve_knowledge.py" --root . --selection selection.json --source index --mode checked-related
```

The [question and controls](questions.json) define this exercise. Schema
`wb.relationship-exercise.v1` identifies the example, `question`, `purpose`
and `audience` define the reading, and each ordered case has a unique
`id`, a `kind` and the expected list of selected target IDs. The resolver
owns the actual selection and retrieval contract. To adapt this exercise,
start with your own decision, source owners and independently specified
counterexample. Keep access rules outside the example.

## Replay the change and recovery

On Linux with Python 3.11+, set `PK` and `AD` to **reviewed local package
directories** for wb Project Knowledge 0.1.3 and wb Active Development
0.2.12. This step executes code from those directories. A version match
alone cannot verify its origin. You can also follow the table by hand.

```sh
python3 -B replay.py --knowledge "$PK" --development "$AD"
```

[The replay](replay.py) changes a temporary copy, probes the descriptor
and target separately, repeats the check via the one-hop query and
restores the original bytes. At each revision it compares the three
temporary files (`index.org`, `clock.org` and `selection.json`) before,
between and after the two routes. These observations cannot rule out
intermediate writes or changes elsewhere. The last call runs
the companion's offline `compare` command with the observations and
the expectations in the worksheet. The JSON contains the input
`packet`, the resolver script's `resolver_sha256` and the resulting
`comparison`. To verify `comparison.packet_sha256`, load the JSON
as `result` in Python and hash the bytes of
`json.dumps(result["packet"], sort_keys=True).encode()` with SHA-256.
There is no trailing newline in that input. The two plugin guides own the
[selection](selection.json) and comparison contracts. See
`references/checked-links.org` in PK and
`references/logical-refactoring.org` in AD.

Expect three matches, six individual resolver calls and three one-hop
calls. The byte counts measure resolver stdout including newlines.
They exclude the comparison command and say nothing about model costs
or wall time. The empty effects lists cover only the three file comparisons.
Exit 3 means at least one observation differs or cannot be matched.
Inspect the named case and both target lists. Exit 2 means the example
could not run. Check the original files and package editions.

Try a contrary expectation in a separate disposable copy. In
`questions.json`, put `["clock"]` in the edited case. The command should
return 3 and flag **both** routes. Restore the empty list before replay.
The example's expected answers are an illustrated review decision.
A real application needs its own independent evidence.

## Author and project information

Gunwoo Park is the author and Project Director of wb.

## AI generation details

OpenAI Codex assisted with the synthetic example and checks.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| **Exercise** | Gunwoo Park's wb-templates example uses the two synthetic Org files identified by [selection.json](selection.json). Keep the [MIT notice](LICENSE) with copies. |
| **Source lookup** | Gunwoo Park's wb Project Knowledge 0.1.3 verifies the selected bytes. Preserve its MIT license with that package. Python supplies the standard library. See the license bundled with your interpreter. |
| **Route comparison** | Gunwoo Park’s wb Active Development 0.2.12 compares the observations. Retain its MIT license. The result identifies the exact comparison script. |

# Which operation owns the result?

Project direction by Gunwoo Park · [AI assistance](#ai-assistance)

You lost a reply. Two entries in the activity view show the same result.
Can you use the newer one to finish the original task?

## Read three short notes

Start with the [request](REQUEST.org), locate the original record in
[the receipt table](RECEIPT.org) and check [who may read it now](SCOPE.org).
All names and actions in this exercise are invented.

| Question | Required evidence | What could defeat that answer? |
|---|---|---|
| Did the displayed answers agree? | Both visible, correctly paired records and their output | A closed view or a swapped receipt |
| Can I recover the original? | Intended action A, its own receipt, the same receiver and generation, and current permission | A receipt for B, even when both answers read “two” |

Looking up A from First or First from A preserves the statement “First
records A”. A second look at First provides no independent evidence of a
second effect. If First becomes unavailable, leave the question open.
Restoring the original record and read permission makes inspection
possible again. No step in this worksheet sends a request.

## Replay the changes

Copy this folder with its license. From that copy, using Python 3.11 or later, run

```sh
python3 -B check.py
python3 -B -m unittest -v test_check
```

The [worked table](check.py) expresses the three notes by hand in Python.
After editing a note, compare the intended action and current permission
with the two Python records and the expected answers. Then run the
[controls](test_check.py) again. They compare the receipt table with both
records and check the original intent, generation, lost access, a reversed
arrow and a mismatched receipt. The wording checks cannot establish meaning.
In a real application the receiver must establish the scope and perform
the read again. An example boolean cannot enforce permissions.

## AI assistance

OpenAI Codex assisted with the worksheet, implementation and tests.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| Operation recovery | Gunwoo Park, wb methods. Retain the [MIT notice](LICENSE) and record the edition used. |
| Python | The standard library uses PSF and bundled terms. Record the interpreter version printed by the exercise. |

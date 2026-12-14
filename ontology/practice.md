# Compare two ways of organizing knowledge

Dry worksheet. Rendering only displays planned actions and reference material. Every outcome below is blank.

## Check both routes

`handoff`
**Mode** `offline` · Work with local reference material or fixtures without a live runtime.
**Planned evidence kind** `fixture`

### Prerequisites

~~~text
Use the trusted wb-ontology 0.1.0 CLI and the same working shell as README.md.
~~~

### Action

~~~text
Use the review project from README.md. Withdraw the hand count alone, then remove the parser log as well.
~~~

### Reference input or prompt

~~~text
python3 -IB "$tool" impact "$work/register" --without log --without rerun
~~~

### Expected observation and pass criterion

~~~text
The first loss leaves the parser route. The joint loss takes both routes. A disputed use stays disputed.
~~~

### Refusal or recovery

~~~text
Remove the simulated losses and inspect the original record.
~~~

### Record after a run or review

- Status (PASS, FAIL, ERROR, TIMEOUT, INCOMPLETE, NOT_RUN or SKIP) ____________________
- Tester and time ____________________
- Runtime and source edition ____________________
- Observed result ____________________
- Evidence location ____________________

## Read a new vocabulary

`archive`
**Mode** `offline` · Work with local reference material or fixtures without a live runtime.
**Planned evidence kind** `fixture`

### Prerequisites

~~~text
Use the trusted wb-ontology 0.1.0 CLI and the same working shell as README.md.
~~~

### Action

~~~text
Use the archive example from README.md. Check the allocation against the three entries for the second round.
~~~

### Reference input or prompt

~~~text
python3 -IB "$tool" matrix "$work/storage" occupancy
~~~

### Expected observation and pass criterion

~~~text
The east bay has three slots in two cartons. The west bay has four in one.
~~~

### Refusal or recovery

~~~text
An absent claims view is refused. Use check to list the supplied views.
~~~

### Record after a run or review

- Status (PASS, FAIL, ERROR, TIMEOUT, INCOMPLETE, NOT_RUN or SKIP) ____________________
- Tester and time ____________________
- Runtime and source edition ____________________
- Observed result ____________________
- Evidence location ____________________

# Read one measurement table from three perspectives

Can a decaying correlation identify a physical mechanism? Open the [task](TASK.org) and the [eight synthetic observations](measurement.csv). Two preparations supply repeated frames at two lag times. One response is missing and the instrument definition is incomplete. Make a prediction before looking at the worked answers.

From the collection root, run the following command with Python 3 and its standard library. The helper opens its sibling CSV and prints group means. It needs no SDK, service or credentials.

```sh
python3 -B examples/affiliated-agents/inspect_measurement.py
```

Find the row `A 4 1 1 0.40`. It counts one observed response, one missing response and an available-frame mean of 0.40. A zero inserted for the missing frame would halve that mean. If the CSV is missing, restore it beside the helper from the same edition. Copy the complete example directory to repeat this exercise elsewhere. [Worked observations](expected-observations.md)

| Read this role definition | What to decide from the same data |
|---|---|
| [Colloidal Scientist](roles/colloidal-scientist.json) | Name the observable and time regime. Which additional measurement would distinguish tagged motion from density fluctuations? |
| [Applied Mathematician](roles/applied-mathematician.json) | Transform coordinates, then construct two latent configurations compatible with the same observation. Which features can be recovered? |
| [Data Scientist](roles/data-scientist.json) | Choose an estimand, group frames by preparation, and report how missingness affects uncertainty. Which units can be held out independently? |

Each JSON file is a human-editable **persona** for the Agent Profiles master's `create --persona-file` interface. It contains a purpose, responsibilities, verification principles and limits. At explicit master creation the owner supplies a separate shallow name, for example `--name P-ExampleColloidalScientist`. The JSON filename is independent of that name. Copying or editing it changes a file. There are zero live memberships created by this exercise.

## Where a configured installation enters

A **Session Profile** groups a workspace's work and recovery records. An **Agent Profile** defines a role. A source owner enrolls a versioned **individual** and controls its **affiliation**, including where it is eligible to work. A task assignment binds the individual to a task, a permitted context and a recipient. Tool access follows the recipient's own configuration. Neither the files here nor an earlier answer establish that access. The SDK and trusted Session Protocols and Agent Profiles installations supply the separate operating interfaces. [SDK entry](../../wb-python/README.md) · [Visit interface](../../wb-python/docs/AGENT_VISITS.org)

```text
role definition → source enrolls individual → eligible membership
  ├─ existing managed Sub assignment → recipient input → authorized parent
  └─ admitted host visit → attributable answer at host
                        └─ explicit return → cleared account at source
```

For an **existing managed Sub**, its owner checks task and membership scope, then uses the Agent Profiles owner's `assign(access, key, individual, task)`. Inspect the actual task/role delivered at the recipient. The managed Sub's handoff has a designated parent and a separate intake step. A process ending or proposal to use a specialist does not prove receipt. [Managed studies](../../wb-python/docs/MANAGED_STUDIES.org)

For a **host visit**, the registered originating Thread starts with `wb-agent-visit discover`. In an admitted deployment, give `invite` a new operation ID, eligible individuals and a question from the task. Save the original operation and per-individual handles. After a lost reply, read `status` for the original operation before considering another request. A follow-up `ask` targets one visitor. Explicitly `return` another with the audience-cleared experience and context. The first can continue. The host can recover its permitted result, and the source can recover the cleared return. Withdrawal or a missing grant limits further exposure. A returned observation becomes a reusable method only through the source owner's review. The SDK guide owns the exact fields and commissioning requirements. [Visit operations](../../wb-python/docs/AGENT_VISITS.org)

An empty roster means no individual is visible to that caller at that time. A refused operation calls for checking the original operation, source release and current host configuration with the owner. The three analysis questions and their numerical answers above are reproducible without those services.

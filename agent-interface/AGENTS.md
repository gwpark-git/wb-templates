# wb agent-interface entry

Read README.md and docs/ARCHITECTURE.org before changing this template. This
child owns client-neutral contracts, bounded adapters and recipe validation.
Applications own notebooks/display; scientific cores retain independent owners.
Do not add request-controlled Python, shell, filesystem or network execution.
Never treat a same-UID worker or a container label as a proven security boundary.
Keep private task stores, logs and validation evidence outside this source.
Run tests that exercise real lifecycle and failure boundaries after changes.
Preserve source attribution and distinguish generated text from executed work.

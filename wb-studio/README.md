# Create a wb-studio workspace

On POSIX with Python 3.11+, run `python3 create_workspace.py --workspace /path/to/NEW_DIRECTORY` from the kit. The parent directory must already exist. Use `--id` and `--label` to choose identifiers. The generator validates the inputs, refuses existing or symlinked destinations, and writes private regular files. A write failure after creation can leave partial output. Keep it for inspection and retry in a fresh directory.

Open `WORKSPACE.org`, then `config.json` for the registered documents, synthetic metadata and passive presentation. Five presentation templates live in `workspace-templates.json`. The local recipe pins every other generated file with SHA-256. Run `python3 -B tests/test_generator.py` from the kit to verify deterministic pins and refusal paths. A saved Profile row here is illustrative data. The generator opens no socket, starts no service and grants no active affiliation.

The complete collection includes three offline role perspectives (`examples/affiliated-agents/README.md` from the collection root) and a function reference (`documentation/collection-guide/_reference.md` from the collection root). The independently exported kit needs only its local source, catalog and Python.

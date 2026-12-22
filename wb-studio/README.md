# Create a wb-studio workspace

[AI-generated text](#diagram-credit) · Project direction by **Gunwoo Park**

On POSIX with Python 3.11+, run `python3 create_workspace.py --workspace /path/to/NEW_DIRECTORY` from the kit. The parent directory must already exist. Use `--id` and `--label` to choose identifiers. The generator validates the inputs, refuses existing or symlinked destinations, and writes private regular files. A write failure after creation can leave partial output. Keep it for inspection and retry in a fresh directory.

Open `WORKSPACE.org`, then `config.json` for the registered documents, synthetic metadata and passive presentation. Five presentation templates live in `workspace-templates.json`. The local recipe pins every other generated file with SHA-256. Run `python3 -B tests/test_generator.py` from the kit to verify deterministic pins and refusal paths. A saved Profile row here is illustrative data. The generator opens no socket, starts no service and grants no active affiliation.

The complete collection includes three offline role perspectives (`examples/affiliated-agents/README.md` from the collection root) and a function reference (`documentation/collection-guide/_reference.md` from the collection root). The independently exported kit needs only its local source, catalog and Python.

## How do I start with the Studio workspace template?

Choose a declarative workspace template. Prepare a new directory and synthetic inputs. Inspect the configuration before opening it with a separately selected Studio application.

<!-- wb:diagram wb-studio -->
```mermaid
flowchart TD
    accTitle: How do I start with the Studio workspace template?
    n_t["Selected workspace template"]
    n_dst["Choose a new destination"]
    n_ok{"Fresh path inside the permitted location?"}
    n_no["Preserve the existing location"]
    n_make["Create synthetic inputs and configuration"]
    n_out["Review before opening in Studio"]
    n_t --> n_dst
    n_dst --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_make
    n_make --> n_out
```
<!-- /wb:diagram -->

This package supplies only the workspace generator. The kit creates the starting files. The application owns the live workspace. Existing destinations and links that escape the approved path must be rejected.

[Mermaid source](diagrams/wb-studio.mmd)

## Diagram credit

OpenAI Codex (GPT-6) assisted with the English decision guide and drawing on 22 December 2026. Preserve the component license and the notices for any tools you redistribute. GitHub selects its Mermaid renderer.

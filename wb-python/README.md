# wb-python 0.10.0

[AI-generated text](#ai-assistance)

Gunwoo Park directs the Agentic Workbench project. This Python 3.11+ SDK validates a research request offline and reads the result of an authorized operation by its original receipt.

From the exported SDK directory, install with `python3 -m pip install .` in a fresh environment. Run `python3 -I examples/selected_request.py`. The output includes a normalized request, its digest and `native_work_submitted: false`. Use `wb-python validate` with a JSON object on standard input to validate your own message. A missing message returns an error before any workspace access. Base runtime dependencies are the Python standard library on POSIX. An offline build needs a local copy of the build backend declared in pyproject.toml.

[Installation, route selection and recovery](docs/SDK.org) · [Reader guide](docs/READER_GUIDE.org) · [API](docs/API.org) · [Security](docs/SECURITY.org) · [Validation](docs/VALIDATION.org)

A configured deployment adds an authenticated operator, scoped source and host, pinned helpers and a compatible native runtime. Keep public and other editions in separate environments as they share the import name `wb_python`. The source archive includes the guides, examples and fixtures. The wheel supplies the library, commands and license notices.

In the complete collection, open three role perspectives (`examples/affiliated-agents/README.md` from the collection root) or the function index (`documentation/collection-guide/_reference.md` from the collection root). These exercises are optional for an independently exported SDK.

## Recover a linked reply

When a cell and a passage must travel together, a trusted operator can configure [ApplicationLink](docs/API.org#application-link) with a separate wb-client 0.2.5. Keep the original action ID after interruption. Check that the source edition, reader and grant still match before interpreting the result. The ordinary offline example needs none of these services.

## AI assistance

[Documentation provenance and project credit](documentation/provenance.json)

## Which Python interface do I need?

Use the base SDK to validate a request offline. For work in a Profile, choose its existing owner and a compatible runtime. For managed studies, use an enrolled service and the actual assignment.

<!-- wb:diagram wb-python -->
```mermaid
flowchart TD
    accTitle: Which Python interface do I need?
    n_q["Python caller"]
    n_route{"What should happen?"}
    n_text["Validate explicit text offline"]
    n_profile["Resolve the bound Profile"]
    n_managed["Resolve the enrolled investigation"]
    n_grant{"Correct runtime and current grant?"}
    n_deny["Retain the request locally"]
    n_send["Submit once and keep the operation ID"]
    n_q --> n_route
    n_route -->|Validate| n_text
    n_route -->|Local work| n_profile
    n_route -->|Managed study| n_managed
    n_profile --> n_grant
    n_managed --> n_grant
    n_grant -->|No| n_deny
    n_grant -->|Yes| n_send
```
<!-- /wb:diagram -->

The SDK consumes existing authority. A local validation leaves all services idle. For an uncertain submission preserve the original operation and inspect its status before acting again.

[Mermaid source](diagrams/wb-python.mmd) · [Diagram provenance](#ai-assistance)

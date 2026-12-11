# wb-python 0.9.0

Gunwoo Park directs the Agentic Workbench project. This Python 3.11+ SDK validates a research request offline and reads the result of an authorized operation by its original receipt.

From the exported SDK directory, install with `python3 -m pip install .` in a fresh environment. Run `python3 -I examples/selected_request.py`. The output includes a normalized request, its digest and `native_work_submitted: false`. Use `wb-python validate` with a JSON object on standard input to validate your own message. A missing message returns an error before any workspace access. Base runtime dependencies are the Python standard library on POSIX. An offline build needs a local copy of the build backend declared in pyproject.toml.

[Installation, route selection and recovery](docs/SDK.org) · [Reader guide](docs/READER_GUIDE.org) · [API](docs/API.org) · [Security](docs/SECURITY.org) · [Validation](docs/VALIDATION.org)

A configured deployment adds an authenticated operator, scoped source and host, pinned helpers and a compatible native runtime. Keep public and other editions in separate environments as they share the import name `wb_python`. The source archive includes the guides, examples and fixtures. The wheel supplies the library, commands and license notices.

In the complete collection, open three role perspectives (`examples/affiliated-agents/README.md` from the collection root) or the function index (`documentation/collection-guide/_reference.md` from the collection root). These exercises are optional for an independently exported SDK.

## AI assistance

[Documentation provenance and project credit](documentation/provenance.json)

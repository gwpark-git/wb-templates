"""Pure ordinary-Python demonstration: no workspace, Codex or Jupyter needed."""
import json
from wb_python import build_request, resolve_session_reference

thread = "00000000-0000-4000-8000-000000000001"
session = resolve_session_reference(
    "synthetic", thread, "/synthetic/workspace",
    {"profile": "synthetic", "confirmation": "Synthetic fixture, never a real user choice"},
    {"state": "READY", "profile": "synthetic", "thread_id": thread},
    {"id": thread, "sessionId": thread, "cwd": "/synthetic/workspace"},
)
request = build_request({"message": "Return an inert reusable analysis function.",
                         "context": ["Synthetic interface: a sequence of finite numbers."]})
print(json.dumps({"session": session.as_dict(), "selected_request": request.as_dict(),
                  "request_sha256": request.sha256, "native_work_submitted": False}, indent=2))

"""Run provider-free SDK diagnostics with the selected public plugin checkout."""
import argparse
from contextlib import contextmanager
from types import SimpleNamespace
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile

from wb_python import WorkbenchError
from wb_python.api_workbench import ApiWorkbench
from wb_python.api_runtime import Budget


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def pin(root, path):
    return {"path": path, "sha256": sha256((root / path).read_bytes()).hexdigest()}



class Message(dict):
    def model_dump(self, **kwargs):
        return dict(self)


class ScriptedClient:
    """Supply one deterministic completed Responses stream without network I/O."""

    def __init__(self):
        self.responses = self
        self.requests = []

    @contextmanager
    def create(self, **kwargs):
        self.requests.append(kwargs)
        text = "Two independent preparations."
        item = Message(type="message", id="msg", role="assistant",
                       content=[{"type":"output_text", "text":text, "annotations":[]}])
        response = SimpleNamespace(id="fixture-response", status="completed", model="fixture-model",
            output=[item], output_text=text, usage=SimpleNamespace(input_tokens=8, output_tokens=4,
            total_tokens=12, output_tokens_details=SimpleNamespace(reasoning_tokens=0)))
        yield iter([SimpleNamespace(type="response.output_text.delta", delta=text),
                    SimpleNamespace(type="response.completed", response=response)])


def exercise(root, plugins):
    # The operator chooses a reviewed release. Stage only these self-contained
    # public packages so every helper path remains relative to the fixture root.
    for package in ("wb-session-protocols", "wb-agent-profiles", "wb-user-profile"):
        shutil.copytree(plugins / package, root / package)
    (root / "work").mkdir()
    (root / "notes").mkdir()
    put(root / ".codex/session-protocols.json", {
        "schema": "agent-plugins.session-protocols.config.v1", "registry": "profiles/registry.json",
        "bindings": "profiles/bindings.json", "profiles_root": "profiles",
        "state_root": "state", "runtime_work_root": "work", "excluded_paths": ["withheld"]})
    helper_names = {"session": "wb-session-protocols/scripts/session_protocols.py",
                    "activity": "wb-session-protocols/scripts/profile_activity.py",
                    "agent": "wb-agent-profiles/scripts/agent_profiles.py"}
    config = {"agent_root": "agents", "helpers": {k: pin(root,v) for k,v in helper_names.items()}}
    wb = ApiWorkbench(root, config)
    wb.session_helper("new", "--thread", "fixture-thread", "--profile", "demo", "--confirmation", "Create demo")
    (root / "handoff.org").write_text("* Synthetic checkpoint\nA reader checked the units.\n")
    wb.session_helper("save", "--thread", "fixture-thread", "--body-file", "handoff.org", "--title", "Fixture")
    wb.agent_helper("init")
    put(root / "role.json", {"purpose": "inspect units", "limits": ["read only"]})
    wb.agent_helper("create", "--name", "P-Units", "--persona-file", str(root / "role.json"))
    (root / "authority.txt").write_text("Synthetic owner permits the fixture diagnosis.")
    source = pin(root, "authority.txt")["sha256"]
    user = json.loads((root / "wb-user-profile/assets/initial-profile.example.json").read_bytes())
    user["bootstrap"].update(confirmed=True, source_ref="authority.txt", source_sha256=source)
    put(root / "human.json", user)
    governance = {"schema": "wb.environment-governance.v1", "project_id": "example-project",
                  "user_profile": "human.json",
                  "authority": {"user_id": user["account"]["user_id"], "source": "authority.txt", "sha256": source},
                  "primary": {"environment": "fixture-local", "runtime": "wb-agent-runtime"}, "subordinates": []}
    put(root / "governance.json", governance)
    put(root / "scope.json", {"schema":"wb.agent-runtime.scope.v1", "environment":"fixture-local",
        "session_profile":"demo", "governance":"governance.json", "read_roots":["notes"],
        "proposal_targets":[], "inventory_packages":{},
        "helpers":{"user_profile":pin(root, "wb-user-profile/scripts/user_profile.py")}})
    def diagnose():
        return wb.diagnose("demo", "P-Units", environment="fixture-local", scope="scope.json")
    report = diagnose()
    assert report["runtime"]["implementation"] == "wb-python"
    assert report["runtime"]["name"] == "wb-agent-runtime"
    client = ScriptedClient()
    session = wb.open_session("demo", "demo", environment="fixture-local")
    conversation = session.activate_agent("P-Units", client=client, model="fixture-model",
                    budget=Budget("1", "2", "8"), workbench_scope="scope.json")
    answer = conversation.turn("Count independent preparations A and B.")
    assert answer == "Two independent preparations." and len(client.requests) == 1
    assert client.requests[0]["store"] is False
    conversation.park("Confirmed two synthetic preparations.")
    governance["primary"]["runtime"] = "different-runtime"
    put(root / "governance.json", governance)
    try:
        diagnose()
    except WorkbenchError as error:
        assert error.code == "environment_unassigned", error
    else:
        raise AssertionError("Mismatched runtime identity accepted")
    return {"runtime":report["runtime"], "checks": report["checks"],
            "denied":"environment_unassigned", "live_provider_calls":0, "scripted_responses":len(client.requests), "scripted_answer":answer}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugins", type=Path, required=True)
    with tempfile.TemporaryDirectory() as temporary:
        print(json.dumps(exercise(Path(temporary), parser.parse_args().plugins.resolve()), indent=2))

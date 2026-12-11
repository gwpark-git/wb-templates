"""Commission two synthetic Profiles and exercise local native visits without credentials."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from native_fixture import Provider, configure_roles, digest, key, put
from wb_python.agent_visits import VisitRuntime
from wb_python.profiles import pinned_module


def last_question(body):
    messages = body["input"]
    index = max(i for i, msg in enumerate(messages) if msg.get("role") == "user")
    return json.loads(messages[index]["content"][0]["text"]), messages[index + 1:]


class VisitProvider(Provider):
    """Deterministic peer. Exercise actual tool calls, worker continuation and disclosure."""
    def do_POST(self):
        raw = self.rfile.read(int(self.headers["content-length"]))
        body = json.loads(raw)
        question, later = last_question(body)
        if question["question"] == "Hold one member." and question["individual"] == self.server.hold_member:
            self.server.waiting.set()
            self.server.release.wait(timeout=20)
        outputs = [m for m in later if m["type"] == "function_call_output"]
        tool = self.next_tool(question, outputs)
        if tool is None:
            stream = self.rfile
            try:
                self.rfile = io.BytesIO(raw)
                try:
                    return super().do_POST()
                except (BrokenPipeError, ConnectionResetError):
                    return
            finally:
                self.rfile = stream
        self.server.calls.append(body)
        name, args = tool
        token = key()
        call = dict(type="function_call", id="fc_" + token, call_id="call_" + token,
                    status="completed", name=name, arguments=json.dumps(args))
        response = dict(id="resp_" + token, object="response", status="completed", output=[call],
                        model="study-model", created_at=int(time.time()),
                        usage=dict(input_tokens=8, output_tokens=4, total_tokens=12))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in (
            dict(type="response.created", response={**response, "output": [], "status": "in_progress"}),
            dict(type="response.output_item.added", output_index=0, item={**call, "arguments": "", "status": "in_progress"}),
            dict(type="response.function_call_arguments.delta", output_index=0, item_id=call["id"], delta=call["arguments"]),
            dict(type="response.output_item.done", output_index=0, item=call),
            dict(type="response.completed", response=response),
        ):
            self.wfile.write(("event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()

    def next_tool(self, question, outputs):
        if question["question"] != "Compute and save." or len(outputs) >= 2:
            return None
        if outputs:
            return "wb_visit_artifact", {"action": "save", "name": "calculation.txt", "content": outputs[0]["output"]}
        return "wb_visit_calculate", {"operation": "dot", "values": [2, 3], "second": [4, 5]}

    def response_text(self, body):
        question, _ = last_question(body)
        return "Response for " + question["individual"] + " in " + question["execution_profile"]


def pin(path):
    return {"path": str(path), "sha256": digest(path)}


@contextmanager
def as_thread(thread):
    with patch.dict(os.environ, {"CODEX_THREAD_ID": thread, "CODEX_SESSION_ID": thread}):
        yield


def park_fixture(session_owner, root, cfg, thread, document):
    with as_thread(thread):
        saved = session_owner.save(root, cfg, thread, document, "Synthetic checkpoint")
        assert (root / saved["handoff_path"]).exists()
        checks = ["owner_links_checked", "task_jobs_accounted_for", "startup_guide_available"]
        check_file = "checks-" + thread + ".json"
        put(root / check_file, dict(verification=dict.fromkeys(checks, True), evidence_paths=[saved["handoff_path"]],
                                    blocking_issues=[], ui_closure_requested=True))
        return session_owner.park(root, cfg, thread, saved["receipt"], check_file)


def replace_main(session_owner, root, cfg, profile, receipt):
    replacement = key()
    with as_thread(replacement):
        session_owner.component("main_authority").designate(session_owner._api(), root, cfg, profile, replacement,
                "Adopt after verified fixture Parking", key(), 1, receipt, True)
    return replacement


def commission(root, plugins, binary, port, *, source="study", host="field"):
    scripts = plugins / "wb-agent-profiles/scripts"
    session = plugins / "wb-session-protocols/scripts/session_protocols.py"
    first, second, third = key(), key(), key()
    session_cfg = dict(schema="agent-plugins.session-protocols.config.v1", registry="profiles.json",
                       bindings="bindings.json", profiles_root="profiles", state_root="state",
                       single_main=True, excluded_paths=["withheld"])
    (root / ".codex").mkdir()
    put(root / ".codex/session-protocols.json", session_cfg)
    api = pinned_module(session, digest(session), "_visit_fixture_session")
    api.bind(root, session_cfg, first, host, "Create synthetic host", True)
    api.bind(root, session_cfg, second, source, "Create synthetic source", True)
    api.bind(root, session_cfg, third, "secondField", "Create synthetic second host", True)
    role = dict(principal="researcher", endpoint="example", caller=second)
    units = configure_roles(root, role, scripts / "agent_profiles.py", scripts / "affiliations.py", profile=source)
    affinity = pinned_module(scripts / "affiliations.py", digest(scripts / "affiliations.py"), "_fixture_affinity")
    source_file = root / "method.org"
    source_file.write_text("A synthetic source method separates units from counts.")
    record = dict(resource={"path": str(source_file), "edition": "1"}, pin={
        "ref": "method", "edition": "1", "digest": affinity.digest({"text": source_file.read_text()})})
    members = {}
    with affinity.affiliated_session(root / "affiliations.json", workspace=str(root), profile=source,
            activation=1, sub=second, caller=second, destination=role["endpoint"], principal=role["principal"]) as (store, access):
        count = store.create(access, key(), "P-Count", 1, "Sample count", "Synthetic counts", "fixture")["individual"]
        store.membership(access, key(), count, True, 0, "enrol second individual")
        for individual in (units, count):
            edition = store._current(store._individual(individual))
            members[individual] = dict(hosts=[host, "secondField"], experience_routes={host: ["secondField"]}, providers=["study"], membership_revision=1, individual_edition=1,
                    foundation_sha256=json.loads(edition["foundation"])[2], sections=[record],
                    actions=["visit", "episode-write", "account-write", "experience-reuse", "recall"])
    release = root / "release.json"
    put(release, dict(schema="wb.agent-visit-release.v1", root=str(root / "agents"), workspace=str(root),
                      catalogue="fixture", excluded=[str(root / "withheld")],
                      sources={source: {"profile_id": source, "individuals": members}}))
    release.with_suffix(".json.lock").touch(mode=0o600)
    host_file = root / "samples.org"
    host_file.write_text("Host samples are independent.")
    home = root / "native"
    home.mkdir(mode=0o700)
    (home / "config.toml").write_text(f'''model="study-model"
model_provider="study"
model_reasoning_effort="high"
approval_policy="never"
web_search="disabled"
[model_providers.study]
name="Offline visit fixture"
base_url="http://127.0.0.1:{port}/v1"
wire_api="responses"
supports_websockets=false
''')
    settings = dict(model="study-model", provider="study", effort="high")
    hosts = {name: dict(settings=settings, allowed_settings=[settings], sources={}, context=[]) for name in (source, host, "secondField")}
    hosts[host].update(sources={source: list(members)}, context=[pin(host_file)], concurrency=2,
                       tools=["artifact", "calculate"], wait_seconds=20)
    hosts["secondField"].update(sources={source: list(members)}, cross_host_experience={source: [host]})
    work_roots = {}
    for name in hosts:
        path = root / (name + "-workers")
        path.mkdir(mode=0o700)
        work_roots[name] = str(path)
    config = root / "visiting.json"
    put(config, dict(schema="wb.agent-visits.runtime.v1", workspace=str(root), principal=role["principal"],
            session_helper=pin(session), binding_helper=pin(scripts / "visit_binding.py"),
            affiliation_helper={**pin(scripts / "affiliations.py"), "global_sha256": digest(scripts / "agent_profiles.py")},
            visit_helper=pin(scripts / "agent_visits.py"), release_policy=str(release), state_root=str(root / "visits"),
            work_roots=work_roots, hosts=hosts, episode_roots={source: str(root / "episodes")},
            account_roots={source: str(root / "accounts")}, native=dict(executable=str(binary), sha256=digest(binary),
            home=str(home), config_sha256=digest(home / "config.toml"))))
    return config, first, second, third, list(members)


def verify(config, host, source, third, individuals, server):
    rt = VisitRuntime(config)
    execute = rt.execute
    _, session_cfg = rt.session.configuration(config.parent)
    parked_source = park_fixture(rt.session, config.parent, session_cfg, source, "method.org")
    with as_thread(source):
        try:
            execute("recall", {})
        except PermissionError:
            pass
        else:
            raise AssertionError("Parked source retained active access")
    request = dict(operation=key(), source="study", individuals=individuals, question="Compute and save.",
                   context="Our notebook discussion separates unit checks and sample counts.")
    with as_thread(host):
        assert len(execute("discover", {})["agents"]) == 2
        group = execute("invite", request)
        members = group["visits"]
        assert all(m.get("run", {}).get("state") == "completed" for m in members), members
        assert len({m["run"]["worker"]["thread"] for m in members}) == 2
        assert len(server.calls) == 6
        for m in members:
            assert json.loads((Path(m["run"]["worker"]["cwd"]) / "artifacts/calculation.txt").read_text()) == {"dot": 23}
        before = len(server.calls)
        assert execute("invite", request) == group
        assert execute("status", {"operation": request["operation"]})["group"] == group["group"]
        assert len(server.calls) == before
        follow = dict(visit=members[0]["visit"], operation=key(), question="Compare our conclusions.")
        response = execute("ask", follow)
        assert response["run"]["worker"] == members[0]["run"]["worker"]
        assert execute("status", {"visit": members[0]["visit"]})["latest_operation"] == follow["operation"]
        assert len(server.calls) == before + 1
        continued, _ = last_question(server.calls[-1])
        assert "source_background" not in continued and "host_context" not in continued
        assert continued["continuation"]["turn"] == members[0]["run"]["result"]["turn"]
        full, _ = last_question(server.calls[0])
        from wb_python.contracts import encoded
        hypothetical = dict(full, question=follow["question"], thread_context="")
        full_bytes, continuation_bytes = len(encoded(hypothetical)), len(encoded(continued))
        assert continuation_bytes < full_bytes
        assert execute("ask", follow) == response
        visits = [m["visit"] for m in members]
        accounts = {m["visit"]: dict(experience="Experience for " + m["individual"],
                                      context="Joint investigation by " + m["individual"]) for m in members}
        accounts[visits[0]]["experience_hosts"] = ["field", "secondField"]
        assert execute("return", dict(visits=visits[:1], accounts={visits[0]: accounts[visits[0]]},
                               operation=key()))["visits"][0]["state"] == "returned"
        assert execute("status", {"visit": visits[1]})["state"] == "open"
        returns = execute("return", dict(visits=visits, accounts=accounts, operation=key()))
        assert [r["state"] for r in returns["visits"]] == ["returned", "returned"]
        again = execute("invite", dict(request, operation=key(), question="Use the previous experience."))
        assert all(m["run"]["state"] == "completed" for m in again["visits"])
        packets = [last_question(call)[0] for call in server.calls[-2:]]
        for packet in packets:
            assert [e["episode"] for e in packet["prior_experiences"]] == ["Experience for " + packet["individual"]]
            assert packet["thread_context"] == request["context"]
            assert packet["host_context"][0]["text"] == "Host samples are independent."
            assert "separates units from counts" in packet["source_background"]["sections"][0]["body"]["text"]
        before = len(server.calls)
        field = config.parent / "samples.org"
        field.write_text("Unreleased replacement")
        try:
            execute("ask", dict(follow, visit=again["visits"][0]["visit"], operation=key()))
        except ValueError:
            pass
        else:
            raise AssertionError("Changed host snapshot accepted")
        assert len(server.calls) == before
        field.write_text("Host samples are independent.")
    with as_thread(third):
        remote = execute("invite", dict(request, operation=key(), question="Use authorized experience in a new host."))
        assert all(m["run"]["state"] == "completed" for m in remote["visits"]), remote
        observed = {q["individual"]: q["prior_experiences"] for q, _ in map(last_question, server.calls[-2:])}
        assert [x["host"] for x in observed[individuals[0]]] == ["field"]
        assert observed[individuals[1]] == []
    with as_thread(host):
        with ThreadPoolExecutor(max_workers=1) as active:
            held = dict(request, operation=key(), question="Hold one member.")
            server.hold_member = individuals[0]
            job = active.submit(execute, "invite", held)
            try:
                assert server.waiting.wait(timeout=12)
                groups = execute("status", {"operation": held["operation"]})
                first = next(m for m in groups["visits"] if m["individual"] == individuals[0])
                cancel = dict(visit=first["visit"], operation=first["run"]["operation"])
                assert execute("cancel", cancel)["state"] == "cancel_requested"
                done = job.result(timeout=12)["visits"]
                cancelled = {m["individual"]: m["run"]["result"]["disposition"] for m in done}
                assert cancelled == {individuals[0]: "interrupted", individuals[1]: "completed"}, cancelled
                assert execute("cancel", cancel)["run"]["state"] == "failed"
            finally:
                server.release.set()
    verify_reassignment(config, host, again["visits"][0], server)
    execute = VisitRuntime(config).execute
    source = replace_main(rt.session, config.parent, session_cfg, "study", parked_source["receipt"])
    with as_thread(source):
        assert all(len(execute("recall", {"individual": p})["episodes"]) == 1 for p in individuals)
        [account] = execute("recall", {})["accounts"]
        assert account["group"] == group["group"] and len(account["participants"]) == 2
        try:
            execute("status", {"visit": visits[0]})
        except KeyError:
            pass
        else:
            raise AssertionError("Another Profile read host visit")
    print(json.dumps({"visitors": len(individuals), "model_requests": len(server.calls), "return_receipts": 4,
                      "source_accounts": 1, "individual_episodes": 2, "native_tools": ["artifact", "calculate"],
                      "source_parked_during_visits": True, "adopted_generation": 2,
                      "cross_host_experiences": 1, "full_context_bytes": full_bytes, "continuation_bytes": continuation_bytes,
                      "member_cancel": "interrupted", "sibling_disposition": "completed", "native_version": "0.175.0", "provider": "credential-free loopback"}))


def verify_reassignment(config, previous, visit, server):
    rt = VisitRuntime(config)
    root = config.parent
    api = rt.session
    _, session_cfg = api.configuration(root)

    def effective(thread):
        with as_thread(thread), rt.bindings.binding(str(root), principal=rt.config["principal"], session_owner=api) as origin:
            return dict(origin, principal=rt.config["principal"])

    old_origin = effective(previous)
    with as_thread(previous):
        assert rt.execute("status", {"visit": visit["visit"]})["state"] == "open"
    parked = park_fixture(api, root, session_cfg, previous, "samples.org")
    replacement = replace_main(api, root, session_cfg, "field", parked["receipt"])
    with as_thread(replacement):
        adopt = dict(operation=key(), visit=visit["visit"])
        try:
            rt.execute("reassign", adopt)
        except PermissionError:
            pass
        else:
            raise AssertionError("Reassignment without exact decision")
        new_origin = effective(replacement)
        policy = json.loads(config.read_bytes())
        checkpoint = "Continue independently from the approved synthetic checkpoint."
        policy["reassignments"] = {adopt["operation"]: dict(host="field", source="study", individual=visit["individual"],
                visit=visit["visit"], expected_origin=old_origin, new_origin=new_origin, expected_generation=1,
                checkpoint=checkpoint)}
        put(config, policy)
        rt = VisitRuntime(config)
        outcome = rt.execute("reassign", adopt)
        assert outcome["generation"] == 2 and outcome == rt.execute("reassign", adopt)
        result = rt.execute("ask", dict(visit=visit["visit"], operation=key(), question="Continue from checkpoint."))
        worker = result["run"]["worker"]
        assert worker["thread"] != visit["run"]["worker"]["thread"] and worker["cwd"].endswith(".g2")
        packet, _ = last_question(server.calls[-1])
        assert packet["adopted_checkpoint"] == checkpoint and packet["requesting_thread"] == replacement
        try:
            rt.execute("status", dict(visit=visit["visit"], operation=visit["operation"]))
        except KeyError:
            pass
        else:
            raise AssertionError("New origin read prior generation answer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugins", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), VisitProvider) as server, tempfile.TemporaryDirectory() as td:
        server.calls = []
        server.waiting = threading.Event()
        server.release = threading.Event()
        server.hold_member = None
        service = threading.Thread(target=server.serve_forever, daemon=True)
        service.start()
        try:
            config, host, source, third, members = commission(Path(td), args.plugins.resolve(), args.native.resolve(), server.server_port)
            verify(config, host, source, third, members, server)
        finally:
            server.shutdown()
            service.join()


if __name__ == "__main__":
    main()

"""Verify notebook context through managed and visiting native workers with a local deterministic provider."""
import argparse
import json
from pathlib import Path
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

from native_fixture import Provider, key, put, run
from visit_fixture import VisitProvider, commission, last_question
from wb_python.agent_visits import VisitRuntime
from wb_python.contracts import encoded
from wb_python.errors import WorkbenchError
from wb_python.managed import ManagedStudies
from wb_python.managed_broker import dispatch
from wb_python.notebook_rules import digest, rule_rows
from wb_python.visit_gateway import NotebookVisitGateway


class OrdinaryProvider(Provider):
    def response_text(self, body):
        messages = [m for m in body["input"] if m.get("role") == "user"]
        for item in messages[-1]["content"]:
            text = item.get("text", "").removeprefix("Explicitly selected context:\n")
            if text.startswith("{"):
                packet = json.loads(text)
                if packet.get("schema") == "wb.notebook-rules.v1":
                    return estimate(packet, list(packet.get("documents", {}).values()))
        return super().response_text(body)


def estimate(packet, documents):
    if not packet["rules"]:
        return "No standing convention."
    assert any("Pair by ID" in row["text"] for row in packet["rules"])
    left, right = {"a": 1, "b": 4, "c": 8}, {"c": 12, "a": 3, "d": 90}
    pairs = [right[i] - left[i] for i in left.keys() & right.keys()]
    method = " ".join(documents)
    assert ("right minus left" in method) != ("left minus right" in method), method
    sign = 1 if "right minus left" in method else -1
    return f"{len(pairs)} pairs, mean {sign * sum(pairs) / len(pairs):+g}"


class VisitingProvider(VisitProvider):
    def next_tool(self, question, outputs):
        refs = question["notebook_rules"]["references"]
        if refs and not outputs:
            return "wb_notebook_read", {"id": refs[0]["id"], "first_line": 2, "count": 1}
        return None

    def response_text(self, body):
        question, later = last_question(body)
        outputs = [m["output"] for m in later if m["type"] == "function_call_output"]
        return estimate(question["notebook_rules"], outputs)


def qualify(policy, workspace, route, provider, plugins, binary):
    note = workspace / "pairs.ipynb"
    doc = workspace / "Paired measurements.org"
    def save(state):
        cell = {"id": "method", "cell_type": "markdown", "metadata": {"wb": {"rule": {"version": 1, "state": state}}},
                "source": 'Pair by ID and report the count.\nwb-ref "Paired measurements.org"'}
        put(note, {"nbformat": 4, "nbformat_minor": 5, "metadata": {}, "cells": [cell]})
        return {"path": note.name, "revision": digest(encoded(rule_rows([cell])))}

    def audience(recipient):
        return {"profile": "study", "recipient": recipient, "model": "study-model", "provider": "study",
                "files": {doc.name: "current"}}

    origin = save("active")
    def method(direction):
        doc.write_text("A synthetic method\n" + direction + "\nUNREQUESTED-TAIL\n" * 1000)
    method("right minus left")
    rules = dict(id="fixture-notebook", path=note.name, root=str(workspace), max_bytes=200000,
                 audiences=[audience("ordinary")])
    second_book = dict(rules, id="second-fixture", path="second.ipynb")
    (workspace / second_book["path"]).write_bytes(note.read_bytes())
    second_origin = {**origin, "path": second_book["path"]}
    route["notebook_rules"] = {"study": [rules, second_book]}
    put(policy, route)
    with ManagedStudies.from_policy(policy) as studies:
        opened = studies.open("study", 1, key(), "Notebook fixture")
        target = {k: opened[k] for k in ("activation", "thread", "session")}
        target["profile"] = "study"
        def ask(origin, expected):
            data = dict(target, operation=key(), message="Estimate the paired change.", notebook=origin)
            ack = dispatch(studies, "submit", data, notebook_cells=True)
            for _ in range(120):
                result = dispatch(studies, "result", dict(target, operation=data["operation"], notebook=origin), notebook_cells=True)
                if result["state"] == "completed":
                    break
                time.sleep(0.1)
            assert result["input_evidence"]["state"] == "native_input_verified", result
            assert result["messages"][-1]["text"] == expected, result
            records = dispatch(studies, "records", dict(target, notebook=origin), notebook_cells=True)["records"]
            assert any(row["operation"] == data["operation"] and row["state"] == "SETTLED" for row in records), records
            count = len(provider.calls)
            retry = dispatch(studies, "submit", data, notebook_cells=True)
            assert retry["execution_thread"] == ack["execution_thread"] and count == len(provider.calls)
            return ack["execution_thread"]
        first = ask(origin, "2 pairs, mean +3")
        assert ask(origin, "2 pairs, mean +3") == first
        assert ask(second_origin, "2 pairs, mean +3") != first
        method("left minus right")
        assert ask(origin, "2 pairs, mean -3") != first
        assert ask(save("inactive"), "No standing convention.") != first
        origin = save("active")
    with tempfile.TemporaryDirectory() as td, ThreadingHTTPServer(("127.0.0.1", 0), VisitingProvider) as peer:
        peer.calls = []
        server_thread = threading.Thread(target=peer.serve_forever)
        server_thread.start()
        try:
            config, _, _, _, people = commission(Path(td), plugins, binary, peer.server_port, source="methods", host="study")
            cfg = json.loads(config.read_bytes())
            rules["audiences"] = [audience("methods/" + p) for p in people]
            cfg["workspace"] = str(workspace)
            cfg["hosts"]["study"]["context"] = []
            second_book["audiences"] = rules["audiences"]
            cfg["hosts"]["study"]["notebook_rules"] = {route["endpoint"]: [rules, second_book]}
            put(config, cfg)
            gateway = NotebookVisitGateway(VisitRuntime(config), principal=route["principal"],
                                          endpoint=route["endpoint"], origin=target)
            data = dict(source="methods", individuals=people, operation=key(), question="Estimate the change.", notebook=origin)
            def visit(action, data):
                return gateway.handle(dict(target, action=action, data=data))
            # A denied member must prevent all model delivery for a new group.
            denied_data = dict(data, operation=key(), individuals=[people[0], "A-9999"])
            try:
                visit("invite", denied_data)
            except WorkbenchError as error:
                assert error.code == "notebook_preflight" and "A-9999" in error.message
            else:
                raise AssertionError("A partially eligible group was dispatched")
            assert not peer.calls
            answers = visit("invite", data)["visits"]
            assert len(answers) == 2 and all(r.get("run", {}).get("result", {}).get("answer") == "2 pairs, mean -3" for r in answers), answers
            for row in answers:
                reads = row["run"]["result"].get("notebook_reads", [])
                assert len(reads) == 1 and reads[0]["first_line"] == 2 and reads[0]["lines"] == 1, row
            assert "UNREQUESTED-TAIL" not in json.dumps(peer.calls)
            try:
                visit("status", {"visit": answers[0]["visit"], "notebook": second_origin})
            except (PermissionError, WorkbenchError):
                pass
            else:
                raise AssertionError("A second notebook could read the first notebook's visit")
            count = len(peer.calls)
            assert visit("invite", data)["visits"] == answers and len(peer.calls) == count
            method("right minus left")
            follow = visit("ask", dict(visit=answers[0]["visit"], operation=key(), question="Check again.", notebook=origin))
            assert follow["run"]["result"]["answer"] == "2 pairs, mean +3", follow
            no_rule = visit("ask", dict(visit=answers[0]["visit"], operation=key(), question="Check again.", notebook=save("inactive")))
            assert no_rule["run"]["result"]["answer"] == "No standing convention.", no_rule
            return {"managed": "verified native input, same-edition reuse, original replay, document change and deactivation",
                    "visiting": "two native workers, range retrieval, original replay, two generation changes",
                    "provider": "local deterministic scientific oracle", "visiting_provider_calls": len(peer.calls)}
        finally:
            peer.shutdown()
            server_thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugins", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    args = parser.parse_args()
    binary, plugins = args.native.resolve(), args.plugins.resolve()
    with tempfile.TemporaryDirectory() as td, ThreadingHTTPServer(("127.0.0.1", 0), OrdinaryProvider) as peer:
        peer.calls = []
        peer.waiting, peer.release = threading.Event(), threading.Event()
        th = threading.Thread(target=peer.serve_forever)
        th.start()
        try:
            print(json.dumps(run(binary, plugins / "wb-session-protocols/scripts/session_protocols.py", Path(td), peer,
                                 main_exercise=lambda *a: qualify(*a, plugins, binary)), indent=2))
        finally:
            peer.shutdown()
            th.join()


if __name__ == "__main__":
    main()

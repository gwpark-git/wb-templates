"""Qualify retirement and parent intake at a real, credential-free native provider boundary."""
import argparse
import json
from pathlib import Path
import tempfile
import threading
import time
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from native_fixture import Provider, await_result, key, put, run
from wb_python._main_session import MainSession
from wb_python.contracts import encoded
from wb_python.errors import WorkbenchError
from wb_python.managed_broker import dispatch
from wb_python.notebook_rules import digest
from wb_python.managed import ManagedStudies


CHILD_FINDING = "The child measured four samples in block K17."


class HandoffProvider(Provider):
    def response_text(self, body):
        question = [item for item in body["input"] if item.get("role") == "user"][-1]
        if question["content"][0].get("text") == "Count the samples.":
            return CHILD_FINDING
        return super().response_text(body)


def exercise(policy, workspace, route, peer):
    owner = workspace / "policy.json"
    cfg = json.loads(owner.read_bytes())
    cfg["profiles"]["study"]["parent_intake"] = "managed-main-v1"
    cfg["profiles"]["study"]["grants"][route["principal"]]["main_dialogue_recipients"] = ["ordinary"]
    put(owner, cfg)
    route.pop("profile_context", None)
    put(policy, route)
    with ManagedStudies.from_policy(policy) as studies:
        main = MainSession(studies, "study")
        main.resume()
        def main_turn(question):
            operation = key()
            sent = main.submit(operation, question)
            for _ in range(120):
                result = main.result(operation)
                if result["state"] == "completed":
                    break
                time.sleep(0.1)
            assert result["state"] == "completed" and result["turn"] == sent["turn"], result
            return result
        main_turn("Use paired estimates for the initial comparison.")
        child = studies.open("study", 1, key(), "Check a synthetic counting result")
        scope = (1, child["thread"], child["session"])
        source = key()
        studies.submit("study", *scope, source, {"message": "Count the samples."})
        assert await_result(studies, scope, source)["messages"]
        assert "paired estimates" in json.dumps(peer.calls[-1]["input"])
        main_turn("Report the sign of the paired change.")
        follow = key()
        studies.submit("study", *scope, follow, {"message": "Update the result."})
        await_result(studies, scope, follow)
        current = [m for m in peer.calls[-1]["input"] if m.get("role") == "user"][-1]
        assert "sign of the paired change" in json.dumps(current) and "initial comparison" not in json.dumps(current)
        retirement = key()
        def close():
            return studies.retire("study", *scope, retirement, "Independent count checked.")
        busy = key()
        main.submit(busy, "HELD-MAIN-CONTROL Keep this request open.")
        assert peer.waiting.wait(timeout=5)
        before = len(peer.calls)
        assert close()["state"] == close()["state"] == "AWAITING_PARENT"
        assert len(peer.calls) == before
        def inspect():
            return studies.inspect_return("study", 1, main.thread, main.session, retirement)
        frozen = inspect()
        assert frozen["recognition"] is None
        assert frozen["packet"]["excerpts"][0]["text"] == CHILD_FINDING
        try:
            studies.inspect_return("study", *scope, retirement)
        except WorkbenchError:
            pass
        else:
            raise AssertionError("A Sub obtained the private Main return")
        assert CHILD_FINDING not in json.dumps(peer.calls[-1]["input"])
        assert "wb.sub-return.v1" not in json.dumps(peer.calls[-1]["input"])
        peer.release.set()
        for _ in range(120):
            if main.result(busy)["state"] == "completed":
                break
            time.sleep(0.1)
        operation = key()
        worker = studies._worker()
        native_send = worker.begin_turn
        def lose_reply(*args):
            native_send(*args)
            raise WorkbenchError("acceptance_unknown", "Simulated loss after native acceptance.", acceptance_unknown=True)
        with patch.object(worker, "begin_turn", side_effect=lose_reply):
            sent = main.submit(operation, "Continue the investigation.")
        assert sent["state"] == "EXECUTING" and sent["acceptance_unknown"]
        for _ in range(120):
            receipt = main.result(operation)
            if receipt["state"] == "completed":
                break
            time.sleep(0.1)
        assert receipt["state"] == "completed"
        current = [m for m in peer.calls[-1]["input"] if m.get("role") == "user"][-1]
        packets = [p["text"] for p in current["content"] if "wb.sub-return.v1" in p.get("text", "")]
        assert len(packets) == 1
        assert json.loads(packets[0].removeprefix("Explicitly selected context:\n")) == frozen["packet"]
        acknowledged = inspect()
        assert acknowledged["recognition"]["turn"] == receipt["turn"]
        assert acknowledged["recognition"]["packet"] == frozen["sha256"]
        assert close()["state"] == "RETIRED"
        assert await_result(studies, scope, source)["messages"][0]["text"] == CHILD_FINDING
        main_turn("Continue once more.")
        current = [m for m in peer.calls[-1]["input"] if m.get("role") == "user"][-1]
        assert "wb.sub-return.v1" not in json.dumps(current)
        notebook_policy = policy.with_name("notebook-policy.json")
        book = {"id": "test-notebook", "path": "test.ipynb", "root": str(workspace / "unmounted-drive"),
                "max_bytes": 100000, "audiences": [{"profile": "study", "recipient": "ordinary",
                "model": route["model"], "provider": route["provider"], "files": {}}]}
        other = dict(book, id="other-book", path="other.ipynb")
        put(notebook_policy, dict(route, origin="notebook", authenticated_rule_rows=True,
                                  notebook_rules={"study": [book, other]}))
        with ManagedStudies.from_policy(notebook_policy) as notebook:
            rule_child = notebook.open("study", 1, key(), "Notebook continuation")
            target = {k: rule_child[k] for k in ("activation", "thread", "session")}
            rows = [["method", "active", "Only this notebook uses paired-rank-315."]]
            origin = {"path": book["path"], "revision": digest(encoded(rows))}
            send = dict(profile="study", **target, operation=key(), message="Apply the current method.")
            def send_rows(locator):
                return dispatch(notebook, "submit", dict(send, notebook=locator), notebook_cells=True)
            try:
                send_rows(dict(origin, saved_rule_rows=[]))
            except WorkbenchError:
                pass
            else:
                raise AssertionError("Mismatched saved revision accepted")
            confirmed = send_rows(dict(origin, saved_rule_rows=rows))
            assert confirmed["execution_thread"] == target["thread"]
            # Close before reading the completed answer. Retirement itself reconciles the turn.
            report_id = key()
            for _ in range(120):
                report = notebook.retire("study", **target, operation=report_id, summary="Notebook method applied.")
                if report["state"] == "AWAITING_PARENT":
                    break
                time.sleep(0.1)
            assert report["state"] == "AWAITING_PARENT"
            assert "paired-rank-315" in json.dumps(peer.calls[-1]["input"])
            for release in (None, dict(origin, path=other["path"])):
                try:
                    notebook.result("study", **target, operation=send["operation"], notebook=release)
                except WorkbenchError:
                    pass
                else:
                    raise AssertionError("Wrong notebook read the native result")
            main_turn("Continue with the notebook report.")
            current = [m for m in peer.calls[-1]["input"] if m.get("role") == "user"][-1]
            assert "Notebook method applied." in json.dumps(current) and "paired-rank-315" not in json.dumps(current)
            packet = studies.inspect_return("study", 1, main.thread, main.session, report_id)["packet"]
            assert packet["excerpts"] == [] and packet["cutoff"] == send["operation"]
            retained = notebook.result("study", **target, operation=send["operation"], notebook=origin)
            assert retained["state"] == "completed"
        if "affiliations" in route:
            partner = next(row["individual"] for row in studies.partners("study") if row.get("individual"))
            cfg["profiles"]["study"]["grants"][route["principal"]]["main_dialogue_recipients"].append(partner)
            put(owner, cfg)
            member = studies.open("study", 1, key(), "Verify units", partner=partner)
            member_scope = (1, member["thread"], member["session"])
            investigation = key()
            studies.submit("study", *member_scope, investigation, {"message": "Count the sample labels."})
            answer = await_result(studies, member_scope, investigation)
            kinds = [row["kind"] for row in answer["input_evidence"]["sources"]]
            assert "affiliation_packet" in kinds and "main_dialogue" in kinds
            close_member = key()
            assert studies.retire("study", *member_scope, close_member, "The unit check agrees.")["state"] == "AWAITING_PARENT"
            main_turn("Continue with the unit check.")
            member_return = studies.inspect_return("study", 1, main.thread, main.session, close_member)
            assert member_return["state"] == "RETIRED" and member_return["packet"]["excerpts"] == []
            assert member_return["packet"]["summary"] == "The unit check agrees."
            assert studies.result("study", *member_scope, investigation)["messages"] == answer["messages"]
        empty = studies.open("study", 1, key(), "An instance with no accepted work")
        empty_scope = (1, empty["thread"], empty["session"])
        shutdown = key()
        studies._action("study", "park-begin", operation=shutdown, activation=1, thread=main.thread,
                        confirmation="Park this fixture", ui_closure_requested=False)
        inventory = studies._action("study", "inventory", operation=shutdown)
        studies._action("study", "consent", operation=shutdown, revision=inventory["revision"],
                        children=[empty["operation"]], approved=True, confirmation="Close this instance")
        final = key()
        for _ in range(120):
            parked = studies.retire("study", *empty_scope, final, "No work requested.", shutdown=shutdown)
            if parked["state"] == "RETIRED":
                break
            time.sleep(0.1)
        assert parked["state"] == "RETIRED"
        inventory = studies._action("study", "inventory", operation=shutdown)
        assert not inventory["inventory"]["children"] and not inventory["inventory"]["outstanding"], inventory
        return {"source_operation": source, "retirement": retirement,
                "parent_receipt": acknowledged["recognition"],
                "affiliated_sub_return": "affiliations" in route, "busy_parent_and_lost_ack": True, "saved_rows_and_scoped_result": True, "coordinated_parking_intake": True, "main_baseline_and_increment": True, "actual_parent_input": True, "separate_lookup_required": False,
                "same_retirement_replayed": True, "archived_result_read": True,
                "second_main_input_appended_again": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helper", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--affiliations", type=Path, help="Also qualify a registered Affiliated Agent")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as td, ThreadingHTTPServer(("127.0.0.1", 0), HandoffProvider) as peer:
        peer.calls = []
        peer.waiting, peer.release = threading.Event(), threading.Event()
        th = threading.Thread(target=peer.serve_forever)
        th.start()
        try:
            print(json.dumps(run(args.native.resolve(), args.helper.resolve(), Path(td), peer, args.affiliations and args.affiliations.resolve(),
                                 main_exercise=exercise), indent=2))
        finally:
            peer.shutdown()
            th.join()

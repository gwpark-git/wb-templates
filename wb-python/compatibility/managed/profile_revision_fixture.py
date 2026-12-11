"""Exercise the shared study route with a real, disposable native worker."""

import argparse
import json
import os
from pathlib import Path
import tempfile
import threading
from http.server import ThreadingHTTPServer

from native_fixture import Provider, await_result, digest, key, put, run
from wb_python.errors import WorkbenchError
from wb_python.managed import ManagedStudies
from wb_python.managed_broker import dispatch


def exercise(policy, workspace, route, provider):
    scope_file = workspace / "policy.json"
    scope = json.loads(scope_file.read_text())
    scope["profiles"]["study"]["grants"][route["principal"]]["actions"].append("manage-affiliations")
    put(scope_file, scope)
    affiliation_file = Path(route["affiliations"]["policy"])
    affiliation_policy = json.loads(affiliation_file.read_text())
    affiliation_policy["subjects"][0]["grants"].extend(
        {"action": action, "match": {}}
        for action in ("membership-revision", "affiliation-preferences", "set-affiliation-preferences")
    )
    put(affiliation_file, affiliation_policy)
    route = dict(route, refresh_profile_context=["study"],
                 study_settings={"models": {"study-model": ["medium"], "study-alt": ["high"],
                                            "study-wide": ["medium", "high"]},
                                 "default_effort": "medium"})
    put(policy, route)

    with ManagedStudies.from_policy(policy, expected_principal=route["principal"]) as study:
        caps = dispatch(study, "capabilities", {"profile": "study"}, notebook_cells=True)
        assert caps["can_start"] and caps["roles"]["manage_affiliations"]
        assert caps["settings"]["choices"] == route["study_settings"]["models"]
        try:
            study.capabilities("another-profile")
        except WorkbenchError as error:
            assert error.code == "profile_not_authorized"
        else:
            raise AssertionError("A foreign Profile reached discovery")

        local = dict(profile="study", activation=caps["activation"])
        register = dict(local, operation=key(), foundation="P-Units", foundation_version=1,
                        topic="Check the requested units", description="A disposable study partner",
                        decision="Admit this synthetic individual in this Profile")
        created = dispatch(study, "register-affiliated", register)
        assert created["state"] == "ENROLLED" and dispatch(study, "register-affiliated", register) == created
        individual = created["individual"]
        assert any(row["individual"] == individual and row["revision"] == 1
                   for row in dispatch(study, "affiliations", local)["affiliations"])
        preferences = dict(local, operation=key(), expected=0, default=individual,
                           labels={individual: "Local unit reviewer"}, decision="Use the scoped preference")
        pref = dispatch(study, "set-affiliation-preferences", preferences)
        assert pref["revision"] == 1 and dispatch(study, "set-affiliation-preferences", preferences) == pref
        assert any(row["individual"] == individual and row["local_label"] == "Local unit reviewer"
                   for row in study.partners("study"))

        start = dict(local, operation=key(), purpose="Read the expanded selection", partner="profile-default",
                     settings={"model": "study-alt", "effort": "high"})
        first = dispatch(study, "open", start)
        assert dispatch(study, "open", start) == first
        assert first["settings"]["observed_at_start"] == {"model": "study-alt", "effort": "high", "provider": "study"}
        for requested in ({"model": "other"}, {"model": "study-wide"}, {"model": "study-alt", "effort": "medium"}):
            try:
                dispatch(study, "open", dict(start, operation=key(), settings=requested))
            except WorkbenchError as error:
                assert error.code == "unsupported_setting"
            else:
                raise AssertionError("An unadmitted model or effort reached an allocation")

        target = dict(local, thread=first["thread"], session=first["session"])
        selection = "length / nm\n" * 2200 + "END-OF-SYNTHETIC-SELECTION"
        request = dict(target, operation=key(), message="Check the synthetic units.", cell_context=selection)
        receipt = dispatch(study, "submit", request, notebook_cells=True)
        assert receipt["state"] == "ACCEPTED"
        assert dispatch(study, "submit", request, notebook_cells=True) == receipt
        destination = (target["activation"], target["thread"], target["session"])
        result = await_result(study, destination, request["operation"])
        assert result["input_evidence"]["state"] == "native_input_verified"
        assert {source["kind"] for source in result["input_evidence"]["sources"]} == {
            "instruction", "selected_context", "affiliation_packet", "profile_context"
        }
        assert "END-OF-SYNTHETIC-SELECTION" in json.dumps(provider.calls[-1])
        assert provider.calls[-1]["model"] == "study-alt" and provider.calls[-1]["reasoning"]["effort"] == "high"
        context = workspace / "context.org"
        context.write_text("* Sample notation\nUse the updated synthetic correction.\n")
        route["profile_context"]["study"][0].update(source_sha256=digest(context), section_sha256=digest(context))
        put(policy, route)
        with ManagedStudies.from_policy(policy, expected_principal=route["principal"]) as continued:
            assert continued.attach("study", *destination)["thread"] == first["thread"]
            new_operation = key()
            continued.submit("study", *destination, new_operation, {"message": "Check the revised notation."})
            renewed = await_result(continued, destination, new_operation)
            assert "Use the updated synthetic correction." in json.dumps(provider.calls[-1])
            assert renewed["input_evidence"]["native_input_sha256"] != result["input_evidence"]["native_input_sha256"]
            assert continued.result("study", *destination, request["operation"]) == result
            narrowed = dict(route, study_settings={"models": {"study-model": ["medium"]}, "default_effort": "medium"})
            put(policy, narrowed)
            delivered = len(provider.calls)
            with ManagedStudies.from_policy(policy, expected_principal=route["principal"]) as restricted:
                try:
                    restricted.submit("study", *destination, key(), {"message": "Use the withdrawn model."})
                except WorkbenchError as error:
                    assert error.code == "unsupported_setting"
                else:
                    raise AssertionError("A withdrawn model accepted a new study Turn")
                assert restricted.result("study", *destination, request["operation"]) == result
            assert len(provider.calls) == delivered
            put(policy, route)
            assert continued.retire("study", *destination, key(), "Synthetic study finished")["state"] == "RETIRED"
            assert continued.result("study", *destination, request["operation"]) == result
            removed = dispatch(continued, "set-membership", dict(local, operation=key(), individual=individual,
                            active=False, expected=1, decision="Finish synthetic membership"))
            assert removed["revision"] == 2 and removed["active"] is False
            assert individual not in {row.get("individual") for row in continued.partners("study")}
            try:
                dispatch(continued, "open", dict(start, operation=key()))
            except WorkbenchError as error:
                assert error.code == "partner_unavailable"
            else:
                raise AssertionError("A withdrawn Profile default silently started an ordinary study")
        return {"start": first["settings"], "input_evidence": result["input_evidence"], "membership_revision": 2,
                "foreign_profile_refused": True, "unadmitted_model_refused": True, "exact_operation_replayed": True,
                "unadmitted_effort_refused": True, "withdrawn_model_refused": True,
                "updated_profile_context_on_same_sub": True, "original_result_read_after_retirement": True,
                "local_preferences_replayed": True, "withdrawn_profile_default_refused": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("binary", "helper", "affiliations"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("The fixture starts a disposable native worker under a separate UID.")
    with tempfile.TemporaryDirectory(prefix="wb-profile-revision-") as temp, ThreadingHTTPServer(
        ("127.0.0.1", 0), Provider
    ) as provider:
        provider.calls = []
        provider.waiting = threading.Event()
        provider.release = threading.Event()
        thread = threading.Thread(target=provider.serve_forever)
        thread.start()
        observed = {}

        def verify(policy, workspace, route):
            observed.update(exercise(policy, workspace, route, provider))

        try:
            baseline = run(args.binary.resolve(), args.helper.resolve(), Path(temp), provider,
                           args.affiliations.resolve(), exercise=verify)
            print(json.dumps({"native": baseline["native"], "revision": observed}, indent=2))
        finally:
            provider.shutdown()
            thread.join()


if __name__ == "__main__":
    main()

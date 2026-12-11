"""Read-only projection and delivery evidence at the local managed boundary."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from wb_python import WorkbenchError, build_request
from wb_python.managed import ManagedStudies
from wb_python._managed_native import ManagedNative


class ManagedStudyTests(unittest.TestCase):
    def test_affiliated_owner_ids_do_not_fall_back_to_path_or_display_name(self):
        identities = {"activation": 2, "thread": "sub", "workspace_id": "ws-one",
                      "profile_id": "stable-study"}
        route = {"principal": "reader", "caller": "notebook", "endpoint": "native",
                 "affiliations": {"policy": "settings", "identity_mode": "session-owner"}}
        study = ManagedStudies(None, route, Mock(workspace=Path("/another/path")))
        with patch("wb_python.managed._affiliation_module") as loader:
            owner = loader.return_value
            study._member("display_name", identities)
            call = owner.affiliated_session.call_args.kwargs
            self.assertEqual((call["workspace"], call["profile"]), ("ws-one", "stable-study"))
            with self.assertRaises(WorkbenchError):
                study._member("display_name", dict(identities, profile_id=None))
            self.assertEqual(owner.affiliated_session.call_count, 1)
            del route["affiliations"]["identity_mode"]
            study._member("display_name", identities)
            call = owner.affiliated_session.call_args.kwargs
            self.assertEqual((call["workspace"], call["profile"]), ("/another/path", "display_name"))

    def test_one_unavailable_profile_preserves_other_visible_results(self):
        studies = ManagedStudies(None, {"principal": "local"}, None)
        studies.profiles = lambda: ["first", "broken", "withdrawn"]
        studies._owner = lambda name, profile: profile != "withdrawn"

        def status(profile):
            if profile == "first":
                return {"profile": profile, "phase": "OPEN"}
            raise WorkbenchError("managed_unavailable", "Unavailable")

        studies.status = status
        first, broken = studies.overview()
        self.assertEqual(first, {"profile": "first", "phase": "OPEN"})
        self.assertEqual(
            (broken["profile"], broken["phase"], broken["activities"]),
            ("broken", "UNKNOWN", []),
        )

    def test_unavailable_affiliation_roster_does_not_hide_an_admitted_global_role(self):
        from contextlib import nullcontext

        studies = ManagedStudies(
            None,
            {
                "principal": "test",
                "caller": "caller",
                "affiliations": {"policy": "private"},
                "global_guests": {"profiles": {"study": {"P-Count": {}}}},
            },
            None,
        )
        studies._owner = Mock(
            return_value={"valid_main": True, "phase": "OPEN", "activation": 1}
        )
        studies._check_policy = Mock()
        studies._member = Mock(
            side_effect=ValueError("No current Affiliated roster grant")
        )
        guest = {
            "kind": "global",
            "guest": "P-Count",
            "foundation": "P-Count",
            "version": 1,
        }
        owner = Mock()
        owner.roster.return_value = [guest]
        with patch(
            "wb_python.managed._global_guest.GlobalGuest",
            return_value=nullcontext((owner, owner)),
        ):
            self.assertEqual(studies.partners("study"), [guest])
        studies._check_policy.assert_called_with("study")

    def test_lost_ack_changed_request_cannot_mark_matching_guest_context_as_delivered(
        self,
    ):
        from contextlib import nullcontext
        from wb_python.contracts import encoded
        import uuid

        studies = ManagedStudies(None, {"principal": "test"}, None)
        operation, thread, session, turn = (str(uuid.uuid4()) for _ in range(4))
        packet = {"kind": "global", "digest": "test"}
        native = build_request(
            {"message": "different text", "context": [encoded(packet).decode()]}
        )
        studies._worker = Mock()
        studies._pages = Mock(
            return_value=[
                dict(
                    turnId=turn,
                    item=dict(
                        type="userMessage",
                        clientId=operation,
                        content=native.native_input(),
                    ),
                )
            ]
        )
        studies._assignment = Mock(
            return_value=dict(assignment="P-Count/000001", generation=1)
        )
        owner = Mock()
        owner.context.return_value = packet
        owner.status.return_value = dict(state="SUBMITTING")
        studies._member = Mock(return_value=nullcontext((owner, owner)))
        with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(
            WorkbenchError, "selected request digest differs"
        ):
            studies._freeze_result(
                dict(payload_sha256=build_request({"message": "original text"}).sha256),
                dict(thread=thread, session=session, activation=1),
                dict(profile="study"),
                Path(temp),
                Path(temp),
                operation,
            )
        owner.observe.assert_not_called()

    def test_delivery_waits_for_the_exact_input_when_history_is_not_yet_readable(self):
        studies = ManagedStudies(None, {"principal": "local"}, None)
        selected = build_request({"message": "count"})
        row = {
            "turnId": "t",
            "item": {
                "type": "userMessage",
                "clientId": "original",
                "content": selected.native_input(),
            },
        }
        studies._pages = Mock(
            side_effect=[
                WorkbenchError("native_rejected", "Read not available yet"),
                [],
                [row],
            ]
        )
        with patch("wb_python.managed.time.sleep"):
            studies._check_input({"thread": "s", "turn": "t"}, "original", selected)
        self.assertEqual(studies._pages.call_count, 3)

    def test_input_with_matching_operation_but_changed_text_is_refused(self):
        studies = ManagedStudies(None, {"principal": "local"}, None)
        studies._pages = lambda *args: [
            {
                "turnId": "t",
                "item": {"type": "userMessage", "clientId": "k", "content": []},
            }
        ]
        with self.assertRaisesRegex(WorkbenchError, "Exact submitted"):
            studies._check_input(
                {"thread": "s", "turn": "t"}, "k", build_request({"message": "count"})
            )

    def test_ordinary_study_context_excludes_nested_and_adjacent_headings(self):
        from types import SimpleNamespace
        from wb_python import _study_context as context

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            approved = "* Required\nUse the selected units.\n"
            source = root / "study.org"
            source.write_text(
                approved
                + "** Child\nprivate child material\n* Next\nprivate sibling material\n"
            )
            profiles = SimpleNamespace(
                workspace=root,
                _config={},
                _helper=SimpleNamespace(local=lambda base, p, c: base / p),
            )
            pin = dict(
                id="units",
                path="study.org",
                heading="* Required",
                source_sha256=context.digest(source.read_bytes()),
                section_sha256=context.digest(approved.encode()),
            )
            context.validate_context({"study": [pin]}, ["study"])
            packet = context.select(profiles, [pin])
            self.assertIn("Use the selected units.", packet)
            self.assertNotIn("private", packet)
            self.assertIsNone(context.select(profiles, []))
            source.write_text(approved + "* Different new edition\n")
            with self.assertRaisesRegex(WorkbenchError, "edition changed"):
                context.select(profiles, [pin])

    def test_older_affiliation_owner_cannot_offer_a_partner_before_creation(self):
        from types import SimpleNamespace
        from wb_python.managed import _affiliation_module

        old = SimpleNamespace(AffiliationStore=type("OldAffiliationStore", (), {}))
        with patch(
            "wb_python.managed.pinned_module", side_effect=[SimpleNamespace(), old]
        ):
            with self.assertRaisesRegex(WorkbenchError, "Agent Profiles 0.4.2"):
                _affiliation_module(
                    {
                        "path": "/private/affiliations.py",
                        "sha256": "a" * 64,
                        "global_sha256": "b" * 64,
                    }
                )

    def test_new_runtime_tool_feature_cannot_be_enabled_by_pinning_a_changed_config(
        self,
    ):
        import hashlib

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.toml"
            path.write_text(
                'web_search="disabled"\n[permissions.wb-study.filesystem]\n":workspace_roots"="write"\n'
                "[permissions.wb-study.network]\nenabled=false\n[features]\nshell_tool=false\nmulti_agent=false\n"
                "goals=false\nview_image=false\nimage_generation=false\ndefault_mode_request_user_input=false\n"
            )
            worker = ManagedNative.__new__(ManagedNative)
            worker.route = {
                "runtime_home": temp,
                "config_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            worker._check_config()
            with path.open("a") as f:
                f.write("multi_agent_v2=true\n")
            worker.route["config_sha256"] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            with self.assertRaisesRegex(WorkbenchError, "confined"):
                worker._check_config()

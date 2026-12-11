"""Private operator Main admission and disclosure checks on a synthetic native link."""

from contextlib import contextmanager, nullcontext
import unittest
from unittest.mock import Mock
from uuid import uuid4

from wb_python._main_session import MainSession
from wb_python._managed_native import ManagedNative
from wb_python.errors import WorkbenchError
from wb_python.managed import ManagedStudies
from wb_python.managed_broker import ACTIONS


def key():
    return str(uuid4())


class MainSessionTests(unittest.TestCase):
    def setUp(self):
        self.target = {"thread": key(), "session": key(), "cwd": "/fixture/main"}
        self.route = dict(
            principal="owner",
            endpoint="local",
            worker_uid=111,
            main_targets={"study": self.target},
        )
        self.studies = ManagedStudies(None, self.route, None)
        self.studies._check_policy = Mock()
        self.studies._worker = Mock()
        self.studies._worker().archived.return_value = False
        self.rights = {"connect", "submit"}
        self.binding = dict(
            role="Main",
            principal="owner",
            activation=2,
            endpoint="local",
            profile_id="p",
            thread=self.target["thread"],
            session=self.target["session"],
        )
        self.status = dict(
            phase="OPEN",
            valid_main=True,
            activation=2,
            profile_id="p",
            activities=[self.binding],
        )
        self.studies._owner = self.owner

    def owner(self, kind, profile, *args):
        if kind == "status":
            return self.status
        if kind == "route_uid":
            return True
        if kind == "bound_guard":

            @contextmanager
            def guard():
                scope, right = args
                if self.status["phase"] != "OPEN" or right not in self.rights:
                    raise ValueError("closed")
                if any(self.binding[k] != v for k, v in scope.items()):
                    raise ValueError("stale")
                yield self.binding

            return guard()
        raise AssertionError(kind)

    def test_operator_requires_exact_role_principal_and_selected_native_pair(self):
        for field in ("role", "principal", "thread", "session"):
            with self.subTest(field=field):
                original = self.binding[field]
                self.binding[field] = "Sub" if field == "role" else key()
                with self.assertRaises(WorkbenchError):
                    MainSession(self.studies, "study")
                self.binding[field] = original
        self.route["origin"] = "notebook"
        with self.assertRaises(WorkbenchError):
            MainSession(self.studies, "study")
        self.assertNotIn("main_result", ACTIONS)
        self.studies._worker().begin_turn.assert_not_called()

    def test_revocation_or_parking_prevents_further_history_and_stale_submission(self):
        selected = MainSession(self.studies, "study")
        self.rights.remove("submit")
        for effect in (
            selected.authorize_view,
            selected.resume,
            lambda: selected.read(True),
            lambda: selected.submit(key(), "withheld"),
        ):
            with self.assertRaises(WorkbenchError):
                effect()
        self.rights.add("submit")
        self.status["phase"] = "QUIESCING"
        with self.assertRaises(WorkbenchError):
            MainSession(self.studies, "study")
        with self.assertRaises(WorkbenchError):
            selected.authorize_view()
        self.studies._worker().selected_thread.assert_not_called()
        self.studies._worker().begin_turn.assert_not_called()

    def test_unloaded_metadata_removes_history_and_pages_require_a_live_main(self):
        selected = MainSession(self.studies, "study")
        worker = self.studies._worker()
        worker.verify_main_entry.return_value = {
            "id": selected.thread,
            "sessionId": selected.session,
            "status": {"type": "notLoaded"},
            "preview": "previous conversation",
            "turns": [{"id": key()}],
        }
        meta = selected.metadata()
        self.assertEqual(
            (meta["id"], meta["status"]["type"], meta["preview"], meta["turns"]),
            (selected.thread, "notLoaded", "", []),
        )
        self.assertFalse(selected.loaded())
        worker.verify.return_value = "notLoaded"
        with self.assertRaises(WorkbenchError):
            selected.page("thread/turns/list", {"threadId": selected.thread})
        worker.verify.return_value = "idle"
        with self.assertRaises(WorkbenchError):
            selected.page("thread/turns/list", {"threadId": key()})
        worker._call.assert_not_called()
        worker.resume_main.assert_not_called()

    def test_settlement_scope_checked_before_reading_any_native_output(self):
        selected = MainSession(self.studies, "study")
        operation = key()
        alternate = dict(
            selected.scope,
            thread=key(),
            kind="submit",
            state="ACCEPTED",
            profile_id="p",
        )
        self.studies._owner = Mock(return_value=nullcontext(alternate))
        with self.assertRaisesRegex(WorkbenchError, "different Main destination"):
            selected.result(operation)
        self.studies._worker().verify.assert_not_called()

    def test_closed_admission_permits_original_settlement_and_withholds_readbacks(self):
        self.status["phase"] = "QUIESCING"
        original = (2, self.binding["thread"], self.binding["session"])
        selected = MainSession(self.studies, "study", _original=original)
        operation = key()
        op = dict(
            selected.scope,
            kind="submit",
            state="ACCEPTED",
            operation=operation,
            result=dict(turn=key()),
            profile_id="p",
        )
        dispatch_owner = self.owner

        def settled_owner(kind, profile, *args):
            if kind == "settlement_guard":
                return nullcontext(op)
            return dispatch_owner(kind, profile, *args)

        def action(profile, kind, **args):
            if kind == "settle":
                op.update(state="SETTLED", evidence=args["evidence"])
            return dict(op)

        self.studies._owner = settled_owner
        self.studies._action = action
        selected._evidence_root = Mock()
        selected._decline_evidence = Mock(return_value=None)
        self.studies._freeze_result = Mock(
            return_value={"path": "proof", "sha256": "a" * 64}
        )
        self.studies._read_pin = Mock()
        answer = selected.result(operation)
        self.assertEqual(
            (answer["state"], answer["messages"], answer["payload_released"]),
            ("SETTLED", [], False),
        )
        self.studies._freeze_result.assert_called_once()
        self.studies._read_pin.assert_not_called()
        self.assertEqual(selected.result(operation), answer)
        self.studies._freeze_result.assert_called_once()


class NativeMainResumeTests(unittest.TestCase):
    def setUp(self):
        self.native = ManagedNative.__new__(ManagedNative)
        self.native.route = {"model": "study", "provider": "private"}
        self.native._check_config = Mock()
        self.native.archived = Mock(return_value=False)
        self.native.loaded = Mock(return_value=False)
        self.native._listed = Mock(return_value=True)
        self.thread, self.session, self.cwd = key(), key(), "/fixture/main"
        self.persisted = dict(
            id=self.thread,
            sessionId=self.session,
            cwd=self.cwd,
            modelProvider="private",
            status={"type": "notLoaded"},
        )
        self.native.read_thread = Mock(return_value=self.persisted)
        self.live = dict(
            self.persisted,
            model="study",
            status={"type": "idle"},
            turns=[],
            environments=[
                dict(
                    environmentId="local",
                    cwd=self.cwd,
                    runtimeWorkspaceRoots=[self.cwd],
                )
            ],
        )
        self.response = dict(
            thread=self.live,
            model="study",
            modelProvider="private",
            activePermissionProfile={"id": "wb-study"},
            approvalPolicy="never",
            instructionSources=[],
            cwd=self.cwd,
            runtimeWorkspaceRoots=[self.cwd],
            sandbox=dict(
                type="workspaceWrite",
                networkAccess=False,
                writableRoots=[],
                excludeTmpdirEnvVar=True,
                excludeSlashTmp=True,
            ),
        )
        self.native._call = Mock(return_value=self.response)

    def test_unloaded_identification_is_read_only_until_pinned_explicit_resume(self):
        args = self.thread, self.session, self.cwd
        self.native.verify_main_entry(*args)
        self.native._call.assert_not_called()
        self.assertIs(self.native.resume_main(*args), self.response)
        method, opts = self.native._call.call_args.args
        self.assertEqual(method, "thread/resume")
        self.assertIn("Main Thread", opts["baseInstructions"])
        self.assertIn("Affiliated Agent", opts["developerInstructions"])
        self.assertNotIn("Do not invoke tools or delegate", opts["developerInstructions"])
        self.assertEqual(
            (
                opts["threadId"],
                opts["cwd"],
                opts["runtimeWorkspaceRoots"],
                opts["permissions"],
                opts["approvalPolicy"],
                opts["modelProvider"],
            ),
            (self.thread, self.cwd, [self.cwd], "wb-study", "never", "private"),
        )
        self.assertFalse({"path", "history"} & opts.keys())

    def test_unloaded_target_must_be_unarchived_and_exactly_match(self):
        args = self.thread, self.session, self.cwd
        for changes in (
            dict(id=key()),
            dict(sessionId=key()),
            dict(cwd="/unselected"),
            dict(modelProvider="other"),
            dict(model="other"),
            dict(environments=[{"cwd": "/unselected"}]),
        ):
            self.native.read_thread.return_value = dict(self.persisted, **changes)
            with self.assertRaises(WorkbenchError):
                self.native.resume_main(*args)
        self.native.read_thread.return_value = self.persisted
        self.native._listed.return_value = False
        with self.assertRaises(WorkbenchError):
            self.native.resume_main(*args)
        self.native._listed.return_value = True
        self.native.archived.return_value = True
        with self.assertRaises(WorkbenchError):
            self.native.resume_main(*args)
        self.native._call.assert_not_called()

    def test_no_history_returned_on_wrong_permissions_or_resumed_native_identity(self):
        for changes in (
            dict(approvalPolicy="on-request"),
            dict(activePermissionProfile={"id": "other"}),
            dict(sandbox=dict(self.response["sandbox"], networkAccess=True)),
            dict(runtimeWorkspaceRoots=["/other"]),
            dict(model="other"),
            dict(thread=dict(self.live, id=key())),
            dict(thread=dict(self.live, environments=None)),
        ):
            self.native._call.return_value = dict(self.response, **changes)
            with self.assertRaises(WorkbenchError):
                self.native.resume_main(self.thread, self.session, self.cwd)

"""Verify capacity at the endpoint with a mutable native model and a real receipt store."""
import json
from pathlib import Path
import tempfile
import unittest
import uuid

from wb_python import Workbench
from wb_python.capacity import PROTOCOL, REQUEST_SCHEMA, fingerprint
from wb_python.contracts import encoded
from wb_python.endpoint import Endpoint, OperatorPolicy
from wb_python.wire import REMOTE_SCHEMA
from test_foundation import CWD, OTHER, PARENT, SESSION, THREAD, FakeNative, FakeProfiles


class ModelNative(FakeNative):
    models = {THREAD: ('wide', 'high'), OTHER: ('small', 'low')}

    def read_thread(self, thread_id):
        model, effort = self.models[thread_id]
        return {**super().read_thread(thread_id), 'model': model, 'reasoningEffort': effort,
                'preview': 'private history', 'extra': {'token': 'private credential'}}


class ConnectionCapacity(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.policy_file = Path(directory.name) / 'policy.json'
        self.data = {'schema': 'wb.python.endpoint-policy.v2', 'principal': 'user', 'operations': ['request.submit'],
                     'profiles': ['selected'], 'threads': {THREAD: 'selected', OTHER: 'selected'}, 'workspace': CWD,
                     'profile_helper': {'path': '/synthetic/helper', 'sha256': 'a' * 64}, 'native_socket': '/unused',
                     'caller_thread': PARENT, 'receipt_root': directory.name,
                     'capacity': {'role': 'Admin', 'model_window_tokens': 100, 'max_input_tokens': 70,
                                  'reserve_output_tokens': 20, 'maximum_token_bytes': 1,
                                  'model_contexts': {'small': {'window_tokens': 40, 'max_output_tokens': 12,
                                                               'max_input_tokens': 30, 'source': 'private record'}}}}
        self.native = ModelNative()
        self.native.models = self.native.models.copy()
        self.restart()

    def restart(self):
        self.policy_file.write_text(json.dumps(self.data))
        self.policy_file.chmod(0o600)
        self.endpoint = Endpoint(OperatorPolicy.load(self.policy_file))
        self.profiles = FakeProfiles()
        self.endpoint._workbench = Workbench(self.profiles, _native=self.native, allowed_threads=(THREAD, OTHER),
                                             caller_thread=PARENT, enabled_operations=('read', 'submit'),
                                             receipt_log=self.endpoint._receipt_log())

    def call(self, operation, args, schema=PROTOCOL):
        return self.endpoint.handle(encoded({'id': 'test', 'schema': schema, 'operation': operation, 'arguments': args}))

    def scope(self, thread=THREAD):
        return {'profile': 'selected', 'thread_id': thread, 'session_id': SESSION}

    def configuration(self, thread):
        return self.call('session.capacity', {**self.scope(thread), 'model_settings': True})['result']

    def stage(self, message):
        spec = {'schema': REQUEST_SCHEMA, 'message': message, 'context': []}
        raw = encoded(spec)
        args = {**self.scope(), 'action_id': str(uuid.uuid4()),
                'policy_revision': self.configuration(THREAD)['capacity']['policy_revision']}
        result = self.call('request.prepare', {**args, 'bytes': len(raw), 'sha256': fingerprint(raw), 'resume': False})
        self.assertEqual(result['result']['state'], 'staging')
        return args, {**args, 'resume': False, 'inline': spec}

    def test_exact_model_preferences_survive_reconnect_restart_and_model_change(self):
        wide = self.configuration(THREAD)
        small = self.configuration(OTHER)
        self.restart()
        self.assertEqual(self.configuration(OTHER), small)
        self.assertEqual(small['capacity']['logical_request_bytes'], wide['capacity']['logical_request_bytes'])
        self.assertEqual(small['model_settings']['requested'], wide['model_settings']['requested'])
        self.assertEqual(small['model_settings']['effective'],
                         {'model_window_tokens': 40, 'max_input_tokens': 28, 'reserve_output_tokens': 12})
        self.assertEqual(small['model_settings']['sources']['max_input_tokens'], 'effective_window')
        self.assertEqual(wide['model_settings']['sources']['max_input_tokens'], 'operator_preference')
        self.assertEqual(set(small['model_settings']['adjustments']), set(small['model_settings']['effective']))
        self.assertNotIn('private', json.dumps(small))
        self.native.models[THREAD] = self.native.models[OTHER]
        self.assertEqual(self.configuration(THREAD)['model_settings'], small['model_settings'])
        self.native.models[THREAD] = (None, None)
        unknown = self.configuration(THREAD)
        self.assertEqual(unknown['model_settings']['source'], 'unavailable')
        self.assertEqual(unknown['capacity']['max_input_tokens'], 70)
        self.assertIsNone(unknown['capacity']['available_input_tokens'])

    def test_staged_model_change_refuses_and_completed_receipt_remains_recoverable(self):
        args, commit = self.stage('first')
        accepted = self.call('request.commit', commit)['result']
        pending, commit = self.stage('second')
        self.native.models[THREAD] = self.native.models[OTHER]
        self.assertEqual(self.call('request.commit', commit)['error']['code'], 'policy_changed')
        self.assertEqual(self.call('request.discard', pending)['result']['state'], 'discarded')
        current = self.configuration(THREAD)['capacity']['policy_revision']
        self.assertEqual(self.call('request.lookup', {**args, 'policy_revision': current})['result'], accepted)
        self.assertEqual(self.call('request.lookup', {**args, **self.scope(OTHER)})['error']['code'], 'action_unavailable')
        self.assertEqual(len(self.native.writes), 1)
        del self.data['threads'][THREAD]
        self.restart()
        self.assertEqual(self.call('request.lookup', args)['error']['code'], 'thread_not_authorized')
        self.assertEqual(self.profiles.recovered, [])

    def test_v1_and_v2_both_enforce_new_model_limit_before_native_write(self):
        self.native.models[THREAD] = self.native.models[OTHER]
        _, commit = self.stage('x' * 29)
        self.assertEqual(self.call('request.commit', commit)['error']['code'], 'model_context_limit')
        submission = {'profile': 'selected', 'thread_id': THREAD, 'request': {'message': 'x' * 29}}
        self.assertEqual(self.call('request.submit', submission, schema=REMOTE_SCHEMA)['error']['code'], 'model_context_limit')
        self.assertEqual(self.native.writes, [])

    def scoped(self):
        from contextlib import contextmanager
        self.main = dict(profile="selected", state="MAIN", thread=THREAD, session=SESSION, activation=1)
        self.reads, self.rotate = 0, None

        @contextmanager
        def guard(profile, thread):
            self.reads += 1
            if self.reads == self.rotate:
                self.main["activation"] += 1
            yield dict(self.main)

        self.profiles.legacy_guard = guard
        old = self.profiles.recovery
        self.profiles.recovery = lambda p, t: dict(old(p, t), main_activation=self.main["activation"])

    def main_quote(self):
        args = dict(self.scope(), main_activation=self.main["activation"], model_settings=True)
        return self.call("session.capacity", args)["result"]

    def main_stage(self, message):
        args = dict(self.scope(), action_id=str(uuid.uuid4()),
                    policy_revision=self.main_quote()["capacity"]["policy_revision"])
        spec = dict(schema=REQUEST_SCHEMA, message=message, context=[])
        selection = dict(args, main_activation=self.main["activation"], resume=False)
        raw = encoded(spec)
        prepare = dict(selection, bytes=len(raw), sha256=fingerprint(raw))
        self.assertEqual(self.call("request.prepare", prepare)["result"]["state"], "staging")
        return args, prepare, dict(selection, inline=spec)

    def test_staged_selection_is_bound_to_main_even_with_same_native_model(self):
        self.scoped()
        quote = self.main_quote()
        submitted, _, commit = self.main_stage("one")
        ack = self.call("request.commit", commit)["result"]
        self.assertEqual(self.call("request.commit", commit)["result"], ack)
        args, prepare, commit = self.main_stage("two")
        self.main["activation"] = 2
        later = self.main_quote()
        self.assertNotEqual(quote["capacity"]["policy_revision"], later["capacity"]["policy_revision"])
        self.assertEqual(quote["model_settings"], later["model_settings"])
        for op, body in (("prepare", prepare), ("commit", commit), ("discard", args),
                         ("chunk", dict(args, main_activation=1, data="", offset=0, sha256="a"*64))):
            self.assertEqual(self.call("request." + op, body)["error"]["code"], "main_changed")
        self.assertEqual(self.call("request.commit", dict(commit, main_activation=2))["error"]["code"], "policy_changed")
        self.assertEqual(self.call("request.lookup", submitted)["result"], ack)
        self.assertEqual(self.native.writes, [("submit", THREAD)])

    def test_staging_rechecks_the_actual_writer_before_commit_and_storage(self):
        self.scoped()
        args, prepare, commit = self.main_stage("one")
        self.rotate = self.reads + 2
        self.assertEqual(self.call("request.prepare", prepare)["error"]["code"], "main_changed")
        args, prepare, commit = self.main_stage("two")
        self.rotate = self.reads + 2
        self.assertEqual(self.call("request.commit", commit)["error"]["code"], "main_changed")
        args, _, commit = self.main_stage("three")
        self.rotate = self.reads + 4
        self.assertEqual(self.call("request.commit", commit)["error"]["code"], "main_changed")
        self.assertEqual(self.native.writes, [])

    def test_unversioned_main_never_inferred_in_wire_or_interrupted_recovery(self):
        from unittest.mock import patch
        from wb_python.capacity import database
        # Simulate the old, nullable column migration from a prior edition.
        args, commit = self.stage("lost")
        with patch.object(self.endpoint._workbench.receipts, "record", side_effect=OSError("interrupted")):
            self.assertTrue(self.call("request.commit", commit)["error"]["acceptance_unknown"])
        with database(self.endpoint) as db:
            db.execute("ALTER TABLE actions DROP COLUMN activation")
        self.scoped()
        self.assertEqual(self.call("request.lookup", args)["error"]["code"], "commit_unresolved")
        with database(self.endpoint) as db:
            self.assertEqual(db.execute("SELECT state,activation FROM actions").fetchall(), [("committing", None)])
        submit = dict(profile="selected", thread_id=THREAD, request={"message": "other"})
        self.assertEqual(self.call("request.submit", submit, REMOTE_SCHEMA)["error"]["code"], "main_changed")
        for invalid in (None, True, 1.0, "1", 0):
            scoped = dict(submit, session_id=SESSION, main_activation=invalid)
            self.assertEqual(self.call("request.submit", scoped)["error"]["code"], "main_changed")
        foreign = dict(submit, session_id=OTHER, main_activation=1)
        self.assertEqual(self.call("request.submit", foreign)["error"]["code"], "session_changed")
        self.assertEqual(self.native.writes, [("submit", THREAD)])

    def test_recover_committing_only_under_original_activation(self):
        from unittest.mock import patch
        self.scoped()
        for message in ("same", "other"):
            args, _, commit = self.main_stage(message)
            with patch.object(self.endpoint._workbench.receipts, "record", side_effect=OSError("interrupted")):
                self.assertTrue(self.call("request.commit", commit)["error"]["acceptance_unknown"])
            if message == "same":
                ack = self.call("request.lookup", args)["result"]
                self.assertEqual(self.call("request.lookup", args)["result"], ack)
            else:
                self.main["activation"] = 2
                self.assertEqual(self.call("request.lookup", args)["error"]["code"], "commit_unresolved")
        self.assertEqual(len(self.native.writes), 2)

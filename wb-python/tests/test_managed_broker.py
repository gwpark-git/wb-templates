"""Finite peer-credential and request-boundary checks on a private Unix socket."""
from contextlib import nullcontext
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from wb_python.errors import WorkbenchError
from wb_python.managed_broker import NOTEBOOK_CELL_CONTEXT_BYTES, ManagedPeer, StudyServer, dispatch


class Backend:
    principal = "user-reader"

    def profiles(self):
        return ["study"]

    def records(self, profile, activation, thread, session):
        return {'records': [], 'target': (profile, activation, thread, session)}

    def submit(self, profile, activation, thread, session, operation, request):
        return dict(operation=operation, context=request['context'], state='ACCEPTED')


class BrokerTests(unittest.TestCase):
    def test_authenticated_close_preserves_original_write_uncertainty(self):
        broker_uid = os.geteuid() + 1
        peer = ManagedPeer('/unused-fixture.sock', broker_uid, 'user-reader')
        for action in ('profiles', 'open', 'submit', 'retire'):
            for error in (BrokenPipeError(), ConnectionResetError(), None):
                with self.subTest(action=action, error=error), patch(
                    'wb_python.managed_broker.socket.socket'
                ) as constructor, patch('wb_python.managed_broker.peer_uid', return_value=broker_uid):
                    sock = constructor.return_value.__enter__.return_value
                    sock.sendall.side_effect = error
                    sock.makefile.return_value = io.BytesIO(b'')
                    with self.assertRaises(WorkbenchError) as failed:
                        peer.request(action, {})
                    self.assertEqual(failed.exception.code, 'managed_connection_closed')
                    self.assertEqual(failed.exception.acceptance_unknown, action != 'profiles')
                    sock.sendall.assert_called_once()

    def test_records_require_an_explicit_destination(self):
        request = dict(profile='study', activation=1, thread=str(uuid4()), session=str(uuid4()))
        self.assertEqual(dispatch(Backend(), 'records', request)['target'], tuple(request.values()))
        with self.assertRaises(WorkbenchError):
            dispatch(Backend(), 'records', dict(request, principal='another-principal'))

    def test_exact_effect_fields_pass_only_selected_text(self):
        ids = {k:str(uuid4()) for k in ('thread','session','operation')}
        req = dict(profile='study', activation=1, **ids, message='What is the unit?', excerpt='time / s')
        self.assertEqual(dispatch(Backend(), 'submit', req)['context'], ['time / s'])
        for bad in (dict(req, cwd='/tmp'), dict(req, activation=True), dict(req, excerpt='x'*16385)):
            with self.assertRaises(WorkbenchError):
                dispatch(Backend(), 'submit', bad)
        with self.assertRaises(WorkbenchError):
            dispatch(Backend(), 'managed-action', {})

    def test_expanded_notebook_context_requires_opt_in_and_preserves_bytes(self):
        req = dict(profile='study', activation=1, operation=str(uuid4()), thread=str(uuid4()),
                   session=str(uuid4()), message='Explain the target.')
        content = 'é' * (NOTEBOOK_CELL_CONTEXT_BYTES // 2)
        extended = dict(req, cell_context=content)
        with self.assertRaises(WorkbenchError):
            dispatch(Backend(), 'submit', extended)
        with self.assertRaises(WorkbenchError) as failed:
            dispatch(Backend(), 'submit', extended, notebook_cells=True)
        self.assertEqual(failed.exception.code, 'unsupported_capability')
        backend = Backend()
        with patch.object(backend, 'submit_selected_cells', create=True,
                          return_value={'context': [content]}) as submit:
            reply = dispatch(backend, 'submit', extended, notebook_cells=True)
            submit.assert_called_once_with('study', 1, req['thread'], req['session'],
                                           req['operation'], req['message'], content)
        self.assertEqual(reply['context'], [content])
        for bad in (dict(extended, cell_context=content + 'x'), dict(extended, excerpt='ambiguous'),
                    dict(req, excerpt=content)):
            with self.assertRaises(WorkbenchError):
                dispatch(Backend(), 'submit', bad, notebook_cells=True)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Requires Unix peer credentials')
    def test_both_ends_require_the_configured_peer(self):
        # Exercise framing and both mismatch paths without needing multiple OS users.
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'studies.sock'
            with StudyServer(path, 65033, lambda: nullcontext(Backend())) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    client = ManagedPeer(path, 65034, "user-reader")
                    with self.assertRaises(WorkbenchError):
                        client.request('profiles', {})
                    with patch('wb_python.managed_broker.peer_uid', return_value=65034):
                        with self.assertRaisesRegex(WorkbenchError, 'refused'):
                            client.request('profiles', {})
                    def observed(sock):
                        return 65034 if threading.current_thread() is threading.main_thread() else 65033
                    with patch('wb_python.managed_broker.peer_uid', side_effect=observed):
                        self.assertEqual(client.request('profiles', {}), {'profiles':['study']})
                        with self.assertRaises(WorkbenchError):
                            ManagedPeer(path, 65034, 'user-other').request('profiles', {})
                finally:
                    server.shutdown()
                    thread.join()
            self.assertFalse(path.exists())

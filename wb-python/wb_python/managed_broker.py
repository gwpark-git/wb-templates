"""Attended Unix-socket access to an operator's managed studies from one distinct OS account."""
import argparse
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import struct
import threading
from uuid import UUID

from .errors import WorkbenchError, require

MAX_INPUT = 96 * 1024
MAX_REPLY = 4 * 1024 * 1024
NOTEBOOK_CELL_CONTEXT_BYTES = 128 * 1024
NOTEBOOK_CELL_FRAME_BYTES = 384 * 1024
TARGET = ('profile', 'activation', 'thread', 'session')
ACTIONS = {
    'profiles': ((), ()), 'overview': ((), ()),
    'status': (('profile',), ()), 'partners': (('profile',), ()),
    'capabilities': (('profile',), ()),
    'affiliations': (('profile', 'activation'), ()),
    'register-affiliated': (('profile', 'activation', 'operation', 'foundation', 'foundation_version',
                             'topic', 'description', 'decision'), ()),
    'set-membership': (('profile', 'activation', 'operation', 'individual', 'active', 'expected', 'decision'), ()),
    'set-affiliation-preferences': (('profile', 'activation', 'operation', 'expected', 'default', 'labels', 'decision'), ()),
    'lookup': (('profile', 'operation'), ()),
    'open': (('profile', 'activation', 'operation', 'purpose'), ('partner', 'settings')),
    'attach': (TARGET, ()), 'observe': (TARGET, ()),
    'records': (TARGET, ()),
    'submit': (TARGET + ('operation', 'message'), ('excerpt',)),
    'result': (TARGET + ('operation',), ()),
    'retire': (TARGET + ('operation', 'summary'), ()),
}


def dispatch(studies, action, data, *, notebook_cells=False):
    require(type(action) is str and action in ACTIONS and type(data) is dict,
            'invalid_contract', 'Unknown study operation.')
    required, optional = ACTIONS[action]
    if notebook_cells and action == 'submit':
        optional += ('cell_context', 'notebook')
    if notebook_cells and action in ('records', 'result'):
        optional += ('notebook',)
    require(set(required) <= data.keys() <= set(required + optional),
            'invalid_contract', 'Unexpected study operation fields.')
    require(not {'excerpt', 'cell_context'} <= data.keys(),
            'invalid_contract', 'Select one study context field.')
    for field in data:
        value = data[field]
        if field == 'notebook':
            keys = {'path', 'revision'}
            if action == 'submit' and getattr(studies, 'uses_saved_rule_rows', False):
                keys.add('saved_rule_rows')
            require(type(value) is dict and value.keys() == keys,
                    'invalid_contract', 'Select a saved notebook revision.')
            continue
        if field in ('activation', 'foundation_version', 'expected'):
            require(type(value) is int and value >= (0 if field == 'expected' else 1),
                    'invalid_contract', 'Invalid activation or revision.')
            continue
        if field == 'active':
            require(type(value) is bool, 'invalid_contract', 'Expected a membership state.')
            continue
        if field == 'labels':
            require(type(value) is dict and len(value) <= 32 and
                    all(type(label) is str and 0 < len(label.encode()) <= 256 and type(name) is str and
                        0 < len(name.encode()) <= 120 for label, name in value.items()),
                    'invalid_contract', 'Use bounded Profile affiliation labels.')
            continue
        if field == 'default' and value is None:
            continue
        if field == 'settings':
            require(type(value) is dict and value.keys() <= {'model', 'effort'}
                    and all(type(item) is str and item.strip() and '\x00' not in item and
                            len(item.encode()) <= 256 for item in value.values()),
                    'invalid_contract', 'Choose only admitted model and reasoning settings.')
            continue
        limit = {'message': 16384, 'excerpt': 16384, 'cell_context': NOTEBOOK_CELL_CONTEXT_BYTES,
                 'purpose': 240, 'summary': 4096}.get(field, 256)
        require(type(value) is str and value.strip() and '\x00' not in value and len(value.encode()) <= limit,
                'invalid_contract', 'Invalid or oversized study field.')
        if field in ('operation', 'thread', 'session'):
            require(str(UUID(value)) == value, 'invalid_contract', 'Invalid study identifier.')
    if action == 'profiles':
        return {'profiles': studies.profiles()}
    if action == 'overview':
        return {'profiles': studies.overview()}
    profile = data['profile']
    if action == 'status':
        return studies.status(profile)
    if action == 'capabilities':
        project = getattr(studies, 'capabilities', None)
        require(callable(project), 'unsupported_capability',
                'This study backend does not advertise an effective configuration.')
        return {**project(profile), 'transport': {
            'notebook_rules': bool(getattr(studies, 'notebook_policy', lambda p: None)(profile)),
            'message_bytes': 16384, 'excerpt_bytes': 16384,
            'cell_context_bytes': NOTEBOOK_CELL_CONTEXT_BYTES if notebook_cells and
                callable(getattr(studies, 'submit_selected_cells', None)) else None,
            'frame_bytes': NOTEBOOK_CELL_FRAME_BYTES if notebook_cells else MAX_INPUT,
            'result_frame_bytes': MAX_REPLY,
            'available_input_tokens': None,
        }}
    if action in ('affiliations', 'register-affiliated', 'set-membership', 'set-affiliation-preferences'):
        apply = getattr(studies, action.replace('-', '_'), None)
        require(callable(apply), 'unsupported_capability', 'This study backend does not support local affiliations.')
        return apply(**data)
    if action == 'partners':
        return {'partners': studies.partners(profile)}
    if action == 'lookup':
        return studies.lookup(profile, data['operation'])
    if action == 'open':
        settings = {'settings': data['settings']} if 'settings' in data else {}
        return studies.open(profile, data['activation'], data['operation'], data['purpose'],
                            partner=data.get('partner'), **settings)
    target = tuple(data[key] for key in TARGET)
    if action == 'attach':
        return studies.attach(*target)
    if action == 'observe':
        return studies.observe(*target)
    if action == 'records':
        return studies.records(*target, **({'notebook': data['notebook']} if 'notebook' in data else {}))
    operation = data['operation']
    if action == 'result':
        return studies.result(*target, operation, **({'notebook': data['notebook']} if 'notebook' in data else {}))
    if action == 'retire':
        return studies.retire(*target, operation, data['summary'])
    if 'notebook' in data:
        submit = getattr(studies, 'submit_notebook', None)
        require(callable(submit), 'unsupported_capability', 'Notebook rules require a qualified study receiver.')
        return submit(*target, operation, data['message'], data.get('cell_context', data.get('excerpt')), data['notebook'])
    if 'cell_context' in data:
        expanded = getattr(studies, 'submit_selected_cells', None)
        require(callable(expanded), 'unsupported_capability',
                'This study backend cannot accept expanded Notebook context.')
        return expanded(*target, operation, data['message'], data['cell_context'])
    selected = data.get('excerpt')
    context = [selected] if selected is not None else []
    return studies.submit(*target, operation, {'message': data['message'], 'context': context})


def peer_uid(sock):
    require(hasattr(socket, 'SO_PEERCRED'), 'unsupported_route', 'Peer credentials are unavailable.')
    return struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


class _IncompletePacket(WorkbenchError):
    def __init__(self):
        super().__init__('invalid_contract', 'Incomplete study packet.')


def receive(stream, limit):
    header = stream.read(4)
    if len(header) != 4:
        raise _IncompletePacket()
    size, = struct.unpack('!I', header)
    require(0 < size <= limit, 'invalid_contract', 'Study packet exceeds its limit.')
    raw = stream.read(size)
    if len(raw) != size:
        raise _IncompletePacket()
    return json.loads(raw)


def send(sock, value, limit):
    body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    require(len(body) <= limit, 'capacity_exceeded', 'Study packet exceeds its limit.')
    sock.sendall(struct.pack('!I', len(body)) + body)


class ManagedPeer:
    """A fixed broker destination supplied by the local operator. No policy file or raw native socket."""
    def __init__(self, path, broker_uid, principal, *, notebook_cells=False):
        require(isinstance(principal, str) and bool(principal), "invalid_contract", "Expected a Notebook principal.")
        self.principal = principal
        self.path = os.fspath(path)
        self.broker_uid = broker_uid
        self.max_input = NOTEBOOK_CELL_FRAME_BYTES if notebook_cells else MAX_INPUT

    def request(self, action, data, *, main=None):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(45)
            sock.connect(self.path)
            require(peer_uid(sock) == self.broker_uid != os.geteuid(), 'managed_peer_changed',
                    'Unexpected study broker. Check the operator connection.')
            try:
                packet = {'principal': self.principal, 'action': action, 'data': data}
                if main is not None:
                    packet['main'] = main
                send(sock, packet, self.max_input)
                with sock.makefile('rb') as stream:
                    reply = receive(stream, MAX_REPLY)
            except (OSError, _IncompletePacket):
                raise WorkbenchError('managed_connection_closed',
                    'The broker refused or closed the exchange. Inspect the original operation receipt.',
                    acceptance_unknown=(action in ('open', 'submit', 'retire', 'register-affiliated', 'set-membership',
                                                   'set-affiliation-preferences') or
                                        (action == 'visit' and isinstance(data, dict) and
                                         data.get('action') in ('invite', 'ask', 'return')))) from None
        if 'error' in reply:
            raise WorkbenchError(reply['error'], reply.get('notebook_message', 'The owner refused the study operation. Inspect the original receipt.'),
                                 acceptance_unknown=main is not None and action in ('open', 'submit', 'retire'))
        return reply['result']

    def capabilities(self, profile, *, main=None):
        """Read the same scoped capability projection as the Notebook panel."""
        return self.request('capabilities', {} if main is not None else {'profile': profile}, main=main)


class _StudyHandler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            self.request.settimeout(30)
            require(peer_uid(self.request) == self.server.client_uid, 'permission_denied', 'Unknown study client.')
            req = receive(self.rfile, self.server.max_input)
            keys = {'principal', 'action', 'data'}
            if self.server.main_profile is not None:
                keys.add('main')
            require(type(req) is dict and req.keys() == keys, 'invalid_contract', 'Invalid request.')
            with self.server.backend() as studies:
                require(req['principal'] == studies.principal, 'permission_denied', 'Client principal differs from broker policy.')
                if self.server.main_profile is None:
                    require(getattr(studies, '_route', {}).get('origin') != 'main', 'unsafe_policy',
                            'Use the dedicated Main entry.')
                    result = self.server.dispatch_request(studies, req['action'], req['data'],
                                                          notebook_cells=self.server.notebook_cells)
                    send(self.request, {'result': result}, MAX_REPLY)
                else:
                    main = self.server.selected_main(studies)
                    require(type(req['main']) is dict and type(req['main'].get('activation')) is int
                            and req['main'] == self.server.main_identity, 'managed_destination_changed',
                            'Request came from a different Main binding.')
                    main.authorize_view()
                    result = self.server.main_action(main, req['action'], req['data'])
                    with main.view_guard():
                        send(self.request, {'result': result}, MAX_REPLY)
        except (OSError, ValueError, UnicodeError, RecursionError, TypeError) as error:
            code = error.code if isinstance(error, WorkbenchError) else 'managed_unavailable'
            try:
                detail = {'notebook_message': str(error)} if code.startswith('notebook_') else {}
                send(self.request, {'error': code, **detail}, MAX_REPLY)
            except OSError:
                pass


class StudyServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """One local principal and one kernel UID per socket; binding does not enroll any Profile."""
    daemon_threads = False
    dispatch_request = staticmethod(dispatch)

    def __init__(self, path, client_uid, backend, *, main_profile=None, notebook_cells=False):
        path = Path(path)
        require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent,
                'unsafe_policy', 'Use an absolute, operator-controlled socket directory.')
        for parent in (path.parent, *path.parent.parents):
            st = parent.stat()
            require(st.st_uid in (0, os.geteuid()) and
                    (not st.st_mode & 0o022 or (parent != path.parent and st.st_mode & stat.S_ISVTX)),
                    'unsafe_policy', 'Socket directory must be protected from replacement.')
        require(type(client_uid) is int and client_uid > 0 and client_uid != os.geteuid(),
                'unsafe_policy', 'The client must use a distinct non-root account.')
        self.client_uid = client_uid
        require(not (notebook_cells and main_profile is not None), 'unsafe_policy',
                'Expanded Notebook context requires a dedicated Sub route.')
        self.notebook_cells = notebook_cells
        self.max_input = NOTEBOOK_CELL_FRAME_BYTES if notebook_cells else MAX_INPUT
        self.main_profile = main_profile
        self.main_identity = None
        if main_profile is not None:
            with backend() as studies:
                main = self.selected_main(studies)
                main.entry()
                self.main_identity = dict(thread=main.thread, session=main.session, activation=main.scope['activation'])
                self.main_owner = (main._profile_id, main.scope['endpoint'], studies.principal, str(studies._profiles.workspace))
        self.backend = backend
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(str(path), _StudyHandler)
        try:
            os.chmod(path, 0o666)  # Peer credentials decide admission; client needs connect permission.
            self.bound_inode = path.lstat().st_ino
        except BaseException:
            super().server_close()
            raise

    def selected_main(self, studies):
        from ._main_session import MainSession
        route = studies._route
        require(route.get('origin') == 'main' and route['profiles'] == [self.main_profile]
                and self.client_uid != route['worker_uid'], 'unsafe_policy',
                'Use a single-Profile Main route and a distinct, Main-only client account.')
        main = MainSession(studies, self.main_profile)
        require(main.thread == route['caller'], 'managed_destination_changed', 'Caller must be the enrolled Main.')
        if self.main_identity is not None:
            owner = (main._profile_id, main.scope['endpoint'], studies.principal, str(studies._profiles.workspace))
            require(self.main_owner == owner and self.main_identity ==
                    dict(activation=main.scope['activation'], thread=main.thread, session=main.session),
                    'managed_destination_changed', 'Recommission this entry for the current Main binding.')
        return main

    @staticmethod
    def main_action(main, action, data):
        require(isinstance(action, str) and action in ('status', 'partners', 'capabilities', 'affiliations',
                'register-affiliated', 'set-membership', 'set-affiliation-preferences', 'open', 'attach', 'submit',
                'result', 'lookup', 'retire') and type(data) is dict and 'profile' not in data,
                'invalid_contract', 'Select a supported Main activity in its own Profile.')
        if 'activation' in ACTIONS[action][0]:
            require('activation' not in data, 'invalid_contract', 'The Main entry supplies the activation.')
            data = dict(data, activation=main.scope['activation'])
        if action == 'open':
            require(isinstance(data.get('partner'), str) and
                    (data['partner'].startswith('A-') or data['partner'] == 'profile-default'),
                    'partner_unavailable', 'Select an admitted Affiliated individual.')
        result = dispatch(main.studies, action, dict(data, profile=main.profile))
        if action == 'lookup':
            require(result.get('activation') == main.scope['activation'], 'managed_destination_changed',
                    'Receipt belongs to another activation.')
        if action == 'partners':
            return {'partners': [r for r in result['partners'] if r.get('kind') == 'affiliated']}
        if action == 'capabilities':
            return {**result, 'roles': {**result['roles'], 'global_guest': False}}
        return result

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def server_close(self):
        super().server_close()
        path = Path(self.server_address)
        if hasattr(self, 'bound_inode') and path.exists() and path.lstat().st_ino == self.bound_inode:
            path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--client-uid', type=int, required=True)
    parser.add_argument('--principal', required=True)
    parser.add_argument('--policy', required=True)
    parser.add_argument('--main-profile', help='Serve one enrolled Main through its exclusive client account')
    parser.add_argument('--notebook-cells', action='store_true',
                        help='Enable larger reviewed cell selections on a dedicated Notebook route')
    args = parser.parse_args()
    from .managed import ManagedStudies

    def backend():
        studies = ManagedStudies.from_policy(args.policy, expected_principal=args.principal)
        if args.notebook_cells and (studies._route.get('origin') != 'notebook' or
                                    args.client_uid == studies._route['worker_uid']):
            studies.close()
            raise WorkbenchError('unsafe_policy', 'Use a Notebook policy and a client account distinct from the worker.')
        return studies

    with backend() as studies:
        studies.profiles()  # Verify the bound deployment before accepting local connections.
    with StudyServer(args.socket, args.client_uid, backend, main_profile=args.main_profile,
                     notebook_cells=args.notebook_cells) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()

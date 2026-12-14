"""One commissioned source and Notebook. Local correlation only, no worker or grants."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import PurePosixPath
import sqlite3
import stat
import time
from typing import Callable
from uuid import UUID, uuid4

from ._files import no_links
from .capacity import native_action_id
from .contracts import encoded
from .errors import require
from .receipts import ReceiptLog


def _digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def _key(action):
    require(type(action) is str and str(UUID(action)) == action and UUID(action).version == 4,
            'invalid_identifier', 'Use the original action identifier.')


@dataclass(frozen=True)
class ApplicationLink:
    """Site-owned callbacks. Recreate with identical scope to read from a new process.

    authorize(principal, permission) must check the live generation, audience,
    destination and access to both materials, including retained editions.
    passage() returns the full source edition and exact selected text.
    client() opens a fresh, principal-bound wb-client context manager.
    """
    directory: object
    principal: str
    target: str
    generation: str
    profile: str
    thread_id: str
    session_id: str
    document: str
    anchor: str
    notebook: str
    client: Callable
    authorize: Callable
    passage: Callable

    def __post_init__(self):
        for value in self._scope().values():
            require(type(value) is str and 0 < len(value) <= 1024 and value.isprintable(),
                    'invalid_binding', 'Use explicit site and origin identities.')
        path = PurePosixPath(self.notebook)
        require(not path.is_absolute() and '..' not in path.parts and str(path) == self.notebook
                and ':' not in self.notebook and '\\' not in self.notebook and path.suffix == '.ipynb',
                'invalid_binding', 'Select one relative notebook path.')
        object.__setattr__(self, 'directory', ReceiptLog(self.directory).directory)

    def _scope(self):
        return {key: getattr(self, key) for key in ('principal', 'target', 'generation', 'profile',
                'thread_id', 'session_id', 'document', 'anchor', 'notebook')}

    def check(self, actor, permission):
        require(actor == self.principal and permission in ('read', 'send')
                and self.authorize(actor, permission) is True,
                'link_unavailable', 'The current account cannot use this link.')

    def _session(self, client):
        session = client.attach(self.profile, self.thread_id)
        require((session.profile, session.thread_id, session.session_id) ==
                (self.profile, self.thread_id, self.session_id),
                'session_changed', 'The original destination changed.')
        return session

    @contextmanager
    def _store(self):
        # Keep the association separate from the endpoint's immutable receipts.
        root = ReceiptLog(self.directory).directory
        path = no_links(root / 'application-links.sqlite3')
        for suffix in ('', '-journal', '-wal', '-shm'):
            candidate = no_links(str(path) + suffix)
            try:
                info = candidate.lstat()
            except FileNotFoundError:
                continue
            require(info.st_nlink == 1 and stat.S_ISREG(info.st_mode), 'unsafe_path', 'Invalid link store.')
        db = sqlite3.connect(path, timeout=3)
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS links (action TEXT PRIMARY KEY, scope TEXT NOT NULL, '
                           'created INTEGER NOT NULL, basis BLOB NOT NULL, seal TEXT NOT NULL, receipt BLOB)')
                db.execute('CREATE INDEX IF NOT EXISTS origins ON links(scope)')
                yield db
        finally:
            db.close()

    def preview(self, actor, cell, kind, source, *, action=None):
        self.check(actor, 'send')
        require(type(cell) is str and 0 < len(cell) <= 64 and cell.isprintable() and kind in ('code', 'markdown')
                and type(source) is str and 0 < len(source.encode()) <= 32768,
                'invalid_origin', 'Select a saved Code or Markdown cell up to 32 KiB.')
        edition, excerpt = self.passage()
        require(type(edition) is str and 0 < len(edition) <= 256 and type(excerpt) is str
                and 0 < len(excerpt.encode()) <= 16384, 'invalid_origin', 'Check the saved passage.')
        key = str(uuid4()) if action is None else action
        _key(key)
        basis = dict(action=key, document=self.document, anchor=self.anchor, edition=edition,
                     excerpt=excerpt, notebook=self.notebook, cell=cell, kind=kind, source=source,
                     profile=self.profile, target=self.target)
        return {**basis, 'review': _digest([self._scope(), basis])}

    def send(self, actor, cell, kind, source, action, review):
        from wb_client.capacity import fingerprint, selected
        self.check(actor, 'send')
        with self.client() as client:
            session = self._session(client)
            caps = session.capacity()
            basis = self.preview(actor, cell, kind, source, action=action)
            require(basis['review'] == review, 'basis_changed', 'The reviewed input changed. Review it again.')
            _, raw = selected(source, [basis['excerpt']], caps)
            basis['request_sha256'] = fingerprint(raw)
            basis['policy_revision'] = caps['policy_revision']
            scope = _digest(self._scope())
            with self._store() as db:
                inserted = db.execute('INSERT OR IGNORE INTO links VALUES (?,?,?,?,?,NULL)',
                                      (action, scope, time.time_ns(), encoded(basis), _digest([scope, basis])))
                require(inserted.rowcount == 1, 'action_reserved',
                        'This action is already recorded. Check its original result.')
            # The transaction must commit before any transport can submit.
            self.check(actor, 'send')
            request = session.submit_expanded(source, context=[basis['excerpt']], action_id=action, capacity=caps)
            self._remember(basis, request)
            return {'action': action, 'state': 'acknowledged'}

    def _remember(self, basis, request):
        require(request.request_sha256 == basis['request_sha256'], 'receipt_mismatch', 'Different request.')
        receipt = encoded(dict(handle=request.handle, native=request.native))
        with self._store() as db:
            changed = db.execute('UPDATE links SET receipt=? WHERE scope=? AND action=? AND '
                                 '(receipt IS NULL OR receipt=?)',
                                 (receipt, _digest(self._scope()), basis['action'], receipt))
            require(changed.rowcount == 1, 'receipt_mismatch', 'Original acknowledgement changed.')

    def history(self, actor, *, before=None):
        self.check(actor, 'read')
        require(before is None or type(before) is int and 0 < before < 2**63, 'invalid_cursor', 'Check history position.')
        with self._store() as db:
            rows = db.execute('SELECT rowid,action,created FROM links WHERE scope=? AND '
                              '(? IS NULL OR rowid<?) ORDER BY rowid DESC LIMIT 21',
                              (_digest(self._scope()), before, before)).fetchall()
        self.check(actor, 'read')
        return {'items': [{'action': key, 'created_ms': created // 1000000} for _, key, created in rows[:20]],
                'before': rows[19][0] if len(rows) > 20 else None}

    def inspect(self, actor, action):
        """Reconcile by original key after loss. Never retry a submission or resume a worker."""
        from wb_client import ClientError
        self.check(actor, 'read')
        _key(action)
        scope = _digest(self._scope())
        with self._store() as db:
            row = db.execute('SELECT basis,seal,receipt FROM links WHERE action=? AND scope=?',
                             (action, scope)).fetchone()
        require(row is not None, 'link_unavailable', 'No matching origin.')
        basis = json.loads(row[0])
        require(type(basis) is dict and basis.get('action') == action and row[1] == _digest([scope, basis]),
                'receipt_mismatch', 'The retained input failed verification.')
        with self.client() as client:
            session = self._session(client)
            if row[2] is None:
                try:
                    request = session.recover_expanded(action, basis['request_sha256'])
                except ClientError as error:
                    if error.code not in ('action_unavailable', 'commit_unresolved', 'action_not_accepted'):
                        raise
                    return {'action': action, 'state': 'unconfirmed'}
                self._remember(basis, request)
            else:
                receipt = json.loads(row[2])
                request = client.request(receipt['handle'])
            status = request.status()
            native = status['native']
            require(native['profile'] == self.profile and native['thread_id'] == self.thread_id
                    and native['session_id'] == self.session_id
                    and native['client_user_message_id'] == native_action_id(
                        dict(action_id=action, policy_revision=basis['policy_revision'])),
                    'receipt_mismatch', 'The returned result belongs to another action.')
            if row[2] is not None:
                require(all(status['native'].get(k) == v for k, v in receipt['native'].items() if v is not None),
                        'receipt_mismatch', 'The returned request differs from the original.')
            result = None
            if status['state'] in ('completed', 'failed', 'interrupted'):
                result = request.result_expanded()
                require(result['state'] == status['state'], 'receipt_mismatch', 'The terminal result changed.')
        self.check(actor, 'read')
        return dict(basis=basis, state=status['state'], flags=status['active_flags'],
                    messages=[m['text'] for m in result['messages']] if result else [],
                    artifacts=len(result['artifacts']) if result else 0)

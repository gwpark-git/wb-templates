"""Authenticated, bounded text transfer for one native request on paired v2 peers."""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re
import sqlite3
import time
import uuid

from .contracts import RequestSpec, encoded, fields, native_id, text
from .errors import WorkbenchError, require
from ._files import no_links
from ._websocket import MAX_MESSAGE

PROTOCOL = "wb.python.remote.v2"
REQUEST_SCHEMA = "wb.python.v2"
FRAME_BYTES = 65536
CHUNK_BYTES = 32 * 1024
RESULT_CHUNK_BYTES = 512 * 1024
TTL = 900
MAX_ACTIVE = 16
MAX_ACTIONS = 100000
SCOPED = frozenset({"session.list", "session.attach", "session.resume", "request.submit"})
OPERATIONS = SCOPED | frozenset({"session.capacity", "request.prepare", "request.chunk", "request.commit",
                         "request.lookup", "request.discard", "request.result_page", "request.activity"})
LIMITS = ("message_bytes", "fragment_bytes", "fragment_count", "logical_request_bytes",
          "attachment_bytes", "logical_result_bytes", "returned_source_bytes")
TOKEN_SETTINGS = ('model_window_tokens', 'max_input_tokens', 'reserve_output_tokens')
MODEL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}')


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def checked_digest(value):
    require(type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value),
            'invalid_contract', 'A SHA256 digest is required.')
    return value


def bounded_integer(value, minimum, maximum, name):
    require(type(value) is int and minimum <= value <= maximum, 'invalid_limit',
            f'{name} must be an integer between {minimum} and {maximum}.')
    return value


def policy_settings(value):
    fields(value, ('role',), (*LIMITS, *TOKEN_SETTINGS, 'maximum_token_bytes', 'model_contexts'))
    role = value['role']
    require(role in ('Admin', 'Ordinary'), 'invalid_policy', 'Unknown capacity role.')
    # The native Unix WebSocket is the final single-message transport boundary.
    # An envelope is still validated against the actual encoded frame at dispatch.
    defaults = ((MAX_MESSAGE, MAX_MESSAGE, 8192, MAX_MESSAGE, MAX_MESSAGE, MAX_MESSAGE, MAX_MESSAGE)
                if role == 'Admin' else (32768, 16384, 8, 65536, 16384, 65536, 32768))
    result = {'role': role}
    for key, default in zip(LIMITS, defaults):
        result[key] = bounded_integer(value.get(key, default), 1, 8192 if key == 'fragment_count' else MAX_MESSAGE, key)
    result['model_window_tokens'] = value.get('model_window_tokens')
    if result['model_window_tokens'] is not None:
        bounded_integer(result['model_window_tokens'], 1, 2**31 - 1, 'model_window_tokens')
    result['reserve_output_tokens'] = bounded_integer(value.get('reserve_output_tokens', 0), 0,
                                                       result['model_window_tokens'] or 2**31 - 1, 'reserve_output_tokens')
    for name in ('max_input_tokens','maximum_token_bytes'):
        result[name] = value.get(name)
        if result[name] is not None:
            bounded_integer(result[name], 1, 2**31 - 1, name)
    if 'model_contexts' in value:
        contexts = value['model_contexts']
        require(type(contexts) is dict and len(contexts) <= 128, 'invalid_policy', 'Use a bounded model capability map.')
        for model, record in contexts.items():
            require(type(model) is str and MODEL_ID.fullmatch(model), 'invalid_policy', 'Use an exact model ID.')
            fields(record, ('window_tokens', 'source'), ('max_input_tokens', 'max_output_tokens'))
            window = bounded_integer(record['window_tokens'], 1, 2**31 - 1, 'window_tokens')
            text(record['source'], 1024)
            for name in ('max_input_tokens', 'max_output_tokens'):
                if name in record:
                    bounded_integer(record[name], 1, window, name)
        result['model_contexts'] = {model: dict(record) for model, record in contexts.items()}
    result['configured'] = sorted(set(value) & set((*LIMITS, *TOKEN_SETTINGS, 'maximum_token_bytes')))
    return result


def enforce_model_ceiling(spec, caps):
    """Refuse only a provable overflow. Native retained history is not available."""
    window = caps['model_window_tokens']
    bounds = [n for n in (window - caps['reserve_output_tokens'] if window is not None else None,
                            caps['max_input_tokens']) if n is not None]
    if not bounds:
        return
    token_bytes = caps['maximum_token_bytes']
    # Across all explicitly selected native text. Omit unknown history, hidden
    # instructions and tool bytes from this *lower* bound.
    total = sum(len(part['text'].encode('utf-8')) for part in spec.native_input())
    minimum = (total + token_bytes - 1) // token_bytes if token_bytes else 1
    ceiling = min(bounds)
    require(minimum <= ceiling, 'model_context_limit',
            f'Selected input requires at least {minimum} tokens, above the configured {ceiling}-token '
            'input ceiling after output reserve. Current native history is unknown.')


@dataclass(frozen=True)
class ExpandedRequest(RequestSpec):
    """Only constructed after independent endpoint policy and complete-manifest validation."""
    def __post_init__(self):
        # Even direct internal construction remains subject to resource protection.
        text(self.message, MAX_MESSAGE)
        require(type(self.context) is tuple and len(self.context) <= 8192, 'invalid_context', 'Invalid context list.')
        for part in self.context:
            text(part, MAX_MESSAGE)
        require(len(encoded(self.as_dict())) <= MAX_MESSAGE, 'request_too_large', 'Logical request exceeds native transport capacity.')

    def as_dict(self):
        return {'schema': REQUEST_SCHEMA, 'message': self.message, 'context': list(self.context)}


def checked_request(raw, limits):
    require(len(raw) <= limits['logical_request_bytes'], 'request_too_large', 'Logical request exceeds the admitted byte limit.')
    try:
        value = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeError, RecursionError):
        raise WorkbenchError('invalid_contract', 'Invalid selected UTF-8 request.') from None
    fields(value, ('schema', 'message', 'context'))
    require(value['schema'] == REQUEST_SCHEMA and type(value['context']) is list,
            'invalid_contract', 'Invalid expanded request shape.')
    require(len(value['context']) <= limits['fragment_count'], 'too_many_fragments', 'Selected fragment count exceeds policy.')
    text(value['message'], limits['message_bytes'])
    for part in value['context']:
        text(part, limits['fragment_bytes'])
    spec = ExpandedRequest(value['message'], tuple(value['context']))
    require(encoded(spec.as_dict()) == raw, 'invalid_contract', 'Expanded selection must use canonical JSON.')
    return spec


def admission(policy, profile, thread, session):
    require(policy.capacity is not None, 'unsupported_operation', 'Expanded submissions are not configured on this endpoint.')
    policy.admit('request.submit')
    policy.thread(profile, thread)
    native_id(session)


def base_facts(policy, profile, thread, session):
    return {**{k: policy.capacity[k] for k in ('role', *LIMITS, *TOKEN_SETTINGS, 'maximum_token_bytes')},
            'protocol': PROTOCOL, 'frame_bytes': FRAME_BYTES, 'profile': profile, 'thread_id': thread,
            'session_id': session, 'available_input_tokens': None}


def policy_digest(policy, facts, **extra):
    return fingerprint(encoded({'principal': policy.principal, 'facts': facts,
                                'operations': sorted(policy.operations), **extra}))


def resolve_model(capacity, model, effort):
    # Project only bounded identifiers. Older native editions may omit either field.
    model = model if type(model) is str and MODEL_ID.fullmatch(model) else None
    effort = effort if type(effort) is str and MODEL_ID.fullmatch(effort) else None
    model_caps = capacity.get('model_contexts', {}).get(model, {})
    requested = {key: capacity[key] for key in TOKEN_SETTINGS}
    effective = dict(requested)
    sources = {key: ('operator_preference' if key in capacity['configured'] else
                     'role_default' if capacity[key] is not None else 'unavailable')
               for key in (*LIMITS, *TOKEN_SETTINGS, 'maximum_token_bytes')}

    def ceiling(key, limit, source):
        if limit is not None and (effective[key] is None or limit < effective[key]):
            effective[key], sources[key] = limit, source

    ceiling('model_window_tokens', model_caps.get('window_tokens'), 'operator_model_context')
    ceiling('reserve_output_tokens', model_caps.get('max_output_tokens'), 'operator_model_context')
    window = effective['model_window_tokens']
    if window is not None:
        ceiling('reserve_output_tokens', window, 'effective_window')
    ceiling('max_input_tokens', model_caps.get('max_input_tokens'), 'operator_model_context')
    if window is not None:
        ceiling('max_input_tokens', window - effective['reserve_output_tokens'], 'effective_window')
    return {'model': model, 'reasoning_effort': effort,
            'source': 'native_thread' if model or effort else 'unavailable',
            'capability_source': 'operator_model_context' if model_caps else 'unavailable',
            'model_limits': {k: model_caps.get(k) for k in ('window_tokens', 'max_input_tokens', 'max_output_tokens')},
            'requested': requested, 'effective': effective, 'sources': sources,
            'adjustments': [k for k in TOKEN_SETTINGS if requested[k] is not None and requested[k] != effective[k]]}


def _quote(endpoint, profile, thread, session, activation, *, details=False):
    policy = endpoint.policy
    admission(policy, profile, thread, session)
    ref, model, effort = endpoint._wb()._capacity_snapshot(profile, thread, session)
    ref.require_activation(activation)
    settings = resolve_model(policy.capacity, model, effort)
    facts = base_facts(policy, profile, thread, session)
    facts.update(settings['effective'])
    version = {} if activation is None else {'main_activation': activation}
    facts['policy_revision'] = policy_digest(policy, facts, model=model, reasoning_effort=effort, **version)
    return ({'capacity': facts, 'model_settings': settings} if details else facts), ref


def admit_legacy(endpoint, session, selected):
    caps, _ = _quote(endpoint, session.profile, session.thread_id, session.session_id, session.main_activation)
    checked_request(encoded({'schema': REQUEST_SCHEMA, 'message': selected.message,
                             'context': list(selected.context)}), caps)
    enforce_model_ceiling(selected, caps)


@contextmanager
def database(endpoint):
    directory = endpoint._receipt_log().directory
    path = no_links(directory / 'capacity.sqlite3')
    # The existing receipt directory is checked owner-only before opening.
    db = sqlite3.connect(path, timeout=3.0)
    try:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, binding TEXT NOT NULL, '
                   'size INTEGER NOT NULL, digest TEXT NOT NULL, expires INTEGER NOT NULL, state TEXT NOT NULL, handle TEXT)')
        columns = {col[1] for col in db.execute('PRAGMA table_info(actions)')}
        if 'resume' not in columns:
            db.execute('ALTER TABLE actions ADD COLUMN resume INTEGER NOT NULL DEFAULT 0')
        if 'destination' not in columns:
            db.execute('ALTER TABLE actions ADD COLUMN destination TEXT')
        if 'activation' not in columns:
            # Retained unversioned actions stay unversioned. Reopening their
            # database never converts an old submit into a new Main's request.
            db.execute('ALTER TABLE actions ADD COLUMN activation INTEGER')
        db.execute('CREATE TABLE IF NOT EXISTS parts (action TEXT REFERENCES actions(id) ON DELETE CASCADE, '
                   'offset INTEGER, value BLOB NOT NULL, PRIMARY KEY(action,offset))')
        db.execute("DELETE FROM actions WHERE state='staging' AND expires <= ?", (int(time.time()),))
        yield db
        db.commit()
    except sqlite3.Error:
        raise WorkbenchError('transfer_storage', 'Request staging is unavailable; reconcile any pending commit.') from None
    finally:
        db.close()


def destination(endpoint, args):
    caps, session = _quote(endpoint, args['profile'], args['thread_id'], args['session_id'],
                           args.get('main_activation'))
    require(args['policy_revision'] == caps['policy_revision'], 'policy_changed', 'Capacity or destination changed. Review the request.')
    native_id(args['action_id'])
    return caps, session


BASE = ('profile', 'thread_id', 'session_id', 'policy_revision', 'action_id')


def destination_key(endpoint, args):
    return fingerprint(encoded([endpoint.policy.workspace, args['profile'], args['thread_id'], args['session_id']]))


def native_action_id(args):
    # The browser action is local to a principal. Two authorized users of the
    # same Thread must never be able to pick the same native correlation UUID.
    name = f"wb.python.remote.v2/{args['policy_revision']}/{args['action_id']}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


def action_row(db, args, session):
    row = db.execute('SELECT binding,size,digest,state,handle,activation FROM actions WHERE id=?',
                     (args['action_id'],)).fetchone()
    require(row is not None and row[0] == args['policy_revision'], 'action_unavailable',
            'This action is unavailable on the selected destination.')
    session.require_activation(row[5])
    return row[:5]


@contextmanager
def staged_write(endpoint, session):
    """Keep the original Session locked through the local staging transaction."""
    with endpoint._legacy_guard(session.profile, session.thread_id) as owner:
        endpoint._wb()._check_activation(session, owner)
        with database(endpoint) as db:
            yield db


def prepare(endpoint, args):
    fields(args, (*BASE, 'bytes', 'sha256', 'resume'), ('main_activation',))
    require(type(args['resume']) is bool, 'invalid_contract', 'Resume must be explicit.')
    if args['resume']:
        endpoint.policy.admit('session.resume')
    caps, session = destination(endpoint, args)
    size = bounded_integer(args['bytes'], 1, caps['logical_request_bytes'], 'logical_request_bytes')
    digest = checked_digest(args['sha256'])
    with staged_write(endpoint, session) as db:
        row = db.execute('SELECT binding,size,digest,state,resume,activation FROM actions WHERE id=?',
                         (args['action_id'],)).fetchone()
        if row:
            require(row[:3] == (caps['policy_revision'],size,digest) and row[4] == args['resume'], 'action_conflict', 'Action already bound to another selection.')
            session.require_activation(row[5])
            state = row[3]
        else:
            count, active, total = db.execute("SELECT COUNT(*),COUNT(CASE WHEN state='staging' THEN 1 END),"
                                               "COALESCE(SUM(CASE WHEN state='staging' THEN size ELSE 0 END),0) FROM actions").fetchone()
            require(count < MAX_ACTIONS and active < MAX_ACTIVE and total + size <= MAX_MESSAGE * 4,
                    'transfer_quota', 'The principal staging quota is exhausted.')
            state = 'staging'
            db.execute('INSERT INTO actions (id,binding,size,digest,expires,state,resume,destination,activation) VALUES (?,?,?,?,?,?,?,?,?)',
                       (args['action_id'],caps['policy_revision'],size,digest,int(time.time())+TTL,state,args['resume'],
                        destination_key(endpoint, args), session.main_activation))
    return {'state': state, 'action_id': args['action_id']}


def chunk(endpoint, args):
    fields(args, (*BASE, 'offset', 'data', 'sha256'), ('main_activation',))
    _, session = destination(endpoint, args)
    offset = bounded_integer(args['offset'], 0, MAX_MESSAGE, 'offset')
    require(type(args['data']) is str and len(args['data']) <= 4*((CHUNK_BYTES+2)//3),
            'invalid_chunk', 'Invalid encoded chunk size.')
    try:
        data = base64.b64decode(args['data'], validate=True)
    except (ValueError, TypeError):
        raise WorkbenchError('invalid_chunk', 'Invalid chunk encoding.') from None
    require(fingerprint(data) == checked_digest(args['sha256']), 'invalid_chunk', 'Chunk digest differs.')
    with staged_write(endpoint, session) as db:
        _, total, _, state, _ = action_row(db, args, session)
        require(state == 'staging' and offset % CHUNK_BYTES == 0 and offset < total
                and len(data) == min(CHUNK_BYTES, total-offset), 'invalid_chunk', 'Invalid chunk extent or action state.')
        old = db.execute('SELECT value FROM parts WHERE action=? AND offset=?', (args['action_id'],offset)).fetchone()
        if old is None:
            db.execute('INSERT INTO parts VALUES (?,?,?)', (args['action_id'],offset,data))
        else:
            require(old[0] == data, 'chunk_conflict', 'Previously staged chunk differs.')
    return {'action_id': args['action_id'], 'offset':offset, 'sha256':args['sha256']}


def retained_action(endpoint, db, args):
    row = db.execute('SELECT destination,binding,digest,state,handle,activation FROM actions WHERE id=?',
                     (native_id(args['action_id']),)).fetchone()
    require(row is not None, 'action_unavailable', 'Action unavailable on this destination.')
    scope, binding, digest, state, handle, activation = row
    if scope is None:  # Prior edition recorded the original principal/policy/destination digest only.
        legacy = base_facts(endpoint.policy, args['profile'], args['thread_id'], args['session_id'])
        valid = binding == policy_digest(endpoint.policy, legacy)
    else:
        valid = scope == destination_key(endpoint, args)
    require(valid, 'action_unavailable', 'Action unavailable on this destination.')
    checked_digest(args['policy_revision'])
    return binding, digest, state, handle, activation


def recover(endpoint, args):
    fields(args, BASE)
    admission(endpoint.policy, args['profile'], args['thread_id'], args['session_id'])
    with database(endpoint) as db:
        binding, digest, state, handle, activation = retained_action(endpoint, db, args)
    args = {**args, 'policy_revision': binding}
    if state == 'committing':
        # The native write may have succeeded before the final SQLite update.
        # Read exactly the previously attempted UUID and verify its *whole* queued input.
        # If it has already left the queue, there may be no provable Queue ID.
        try:
            wb = endpoint._wb()
            session = wb.attach(args['profile'], args['thread_id'], expected_activation=activation)
            require(session.session_id == args['session_id'], 'session_changed', 'Session changed.')
            ref = wb.reconcile_expanded(session, native_action_id(args), digest)
            answer = endpoint._ack(ref)
            with database(endpoint) as db:
                db.execute("UPDATE actions SET state='accepted',handle=? WHERE id=? AND state='committing'",
                           (answer['request_handle'],args['action_id']))
            return answer
        except (WorkbenchError,OSError,AttributeError):
            raise WorkbenchError('commit_unresolved', 'Native acceptance is uncertain. No provable queue acknowledgement is available.',
                                 acceptance_unknown=True) from None
    require(state == 'accepted', 'action_not_accepted', 'This action has no durable native acknowledgement.')
    return endpoint._ack(endpoint._owned_reference(handle))


def discard(endpoint, args):
    fields(args, BASE)
    admission(endpoint.policy, args['profile'], args['thread_id'], args['session_id'])
    with endpoint._legacy_guard(args['profile'], args['thread_id']) as owner, database(endpoint) as db:
        _, _, state, _, activation = retained_action(endpoint, db, args)
        require(activation == (owner['activation'] if owner else None), 'main_changed',
                'This action belongs to a different activation. Uncommitted bytes expire automatically.')
        require(state == 'staging', 'action_not_staged', 'Only an uncommitted stage can be discarded.')
        db.execute('DELETE FROM actions WHERE id=?', (args['action_id'],))
    return {'action_id':args['action_id'], 'state':'discarded'}


def commit(endpoint, args):
    fields(args, (*BASE, 'resume'), ('inline','main_activation'))
    caps, session = destination(endpoint,args)
    require(type(args['resume']) is bool, 'invalid_contract', 'Resume must be explicit.')
    if args['resume']:
        endpoint.policy.admit('session.resume')
    with staged_write(endpoint, session) as db:
        _, size, digest, state, handle = action_row(db,args,session)
        authorized_resume = db.execute('SELECT resume FROM actions WHERE id=?',(args['action_id'],)).fetchone()[0]
        require(args['resume'] == authorized_resume,'action_conflict','Resume selection differs from the original action.')
        if state == 'accepted':
            return endpoint._ack(endpoint._owned_reference(handle, _under_guard=True))
        if state == 'committing':
            raise WorkbenchError('commit_unresolved', 'Prior native submission may have succeeded. Recover without resubmitting.',
                                 acceptance_unknown=True)
        require(state == 'staging', 'action_consumed', 'Action has already been consumed.')
        if 'inline' in args:
            raw = encoded(args['inline'])
        else:
            raw = b''.join(row[0] for row in db.execute('SELECT value FROM parts WHERE action=? ORDER BY offset', (args['action_id'],)))
        require(len(raw) == size and fingerprint(raw) == digest, 'incomplete_stage', 'Incomplete selection or digest mismatch.')
        try:
            spec = checked_request(raw, caps)
            enforce_model_ceiling(spec, caps)
        except WorkbenchError:
            # Final policy/content rejection is terminal for this selection. An
            # incomplete upload above remains recoverable until discard/expiry.
            db.execute("UPDATE actions SET state='refused' WHERE id=?", (args['action_id'],))
            db.execute('DELETE FROM parts WHERE action=?', (args['action_id'],))
            db.commit()
            raise
        db.execute("UPDATE actions SET state='committing' WHERE id=?", (args['action_id'],))
        db.execute('DELETE FROM parts WHERE action=?', (args['action_id'],))
    wb = endpoint._wb()
    try:
        if args['resume']:
            endpoint._mutation_attempted = True
            session = wb.attach(args['profile'], args['thread_id'], resume=True,
                                expected_activation=session.main_activation, expected_session=session.session_id)
            require(session.session_id == args['session_id'], 'session_changed', 'Selected native session changed on resume.')
            destination(endpoint, args)  # Resume may load different persisted model settings.
        endpoint._mutation_attempted = True
        ref = wb.submit_expanded(session, spec, client_id=native_action_id(args))
        endpoint._known_reference, endpoint._write_returned = ref, True
        answer = endpoint._ack(ref)
        endpoint._known_handle = answer['request_handle']
    except WorkbenchError as error:
        if not error.acceptance_unknown and not getattr(error, 'reference', None):
            with database(endpoint) as db:
                db.execute("UPDATE actions SET state='refused' WHERE id=?", (args['action_id'],))
        raise
    with database(endpoint) as db:
        db.execute("UPDATE actions SET state='accepted',handle=? WHERE id=?", (answer['request_handle'],args['action_id']))
    return answer


def result_page(endpoint, args):
    fields(args, ('request_handle','offset','digest'))
    endpoint.policy.admit('request.result')
    require(endpoint.policy.capacity is not None, 'unsupported_operation', 'Expanded results are not configured.')
    handle = args['request_handle']
    ref = endpoint._owned_reference(handle)
    offset = bounded_integer(args['offset'], 0, MAX_MESSAGE, 'offset')
    require(offset % RESULT_CHUNK_BYTES == 0, 'invalid_page', 'Result offset is not a page boundary.')
    if args['digest'] is not None:
        checked_digest(args['digest'])
    require(offset == 0 or args['digest'] is not None, 'invalid_page', 'Subsequent pages require the original result digest.')
    value = endpoint._wb().result_expanded(ref, MAX_MESSAGE)
    result = endpoint._snapshot(handle, value)
    result.update(messages=value['messages'], artifacts=value['artifacts'], code_execution=value['code_execution'], error=value['error'])
    # Thread status is live, even after this exact turn completed. Keep it
    # outside the terminal content digest so unrelated new work cannot invalidate pages.
    terminal = {key: val for key,val in result.items() if key not in ('active_flags','thread_status')}
    raw = encoded(terminal)
    maximum = endpoint.policy.capacity['logical_result_bytes']
    require(len(raw) <= maximum, 'result_too_large', f'Terminal result exceeds the {maximum}-byte policy limit.')
    digest = fingerprint(raw)
    require(args['digest'] in (None,digest) and offset < len(raw), 'result_changed', 'Result digest or offset differs.')
    selected = raw[offset:offset+RESULT_CHUNK_BYTES]
    return {'request_handle':handle,'sha256':digest,'bytes':len(raw),'offset':offset,'chunk_sha256':fingerprint(selected),
            'data':base64.b64encode(selected).decode('ascii'),'active_flags':result['active_flags'],'thread_status':result['thread_status']}


def dispatch(endpoint, operation, args):
    if operation in SCOPED:
        return endpoint._dispatch(operation, args, scoped=True)
    if operation == 'session.capacity':
        fields(args, ('profile','thread_id','session_id'), ('model_settings','main_activation'))
        require('model_settings' not in args or args['model_settings'] is True, 'invalid_contract',
                'Select the supported configuration projection explicitly.')
        value, _ = _quote(endpoint,args['profile'],args['thread_id'],args['session_id'],
                          args.get('main_activation'),details='model_settings' in args)
        return value
    if operation == 'request.activity':
        from .activity import activity_page
        fields(args, ('request_handle','after','limit'))
        endpoint.policy.admit('request.events')
        ref = endpoint._owned_reference(args['request_handle'])
        return activity_page(wb=endpoint._wb(), reference=ref, handle=args['request_handle'],
                             principal=endpoint.policy.principal, directory=endpoint._receipt_log().directory,
                             after=args['after'], limit=args['limit'])
    handlers = {'request.prepare':prepare,'request.chunk':chunk,'request.commit':commit,'request.lookup':recover,
                'request.discard':discard,'request.result_page':result_page}
    return handlers[operation](endpoint,args)

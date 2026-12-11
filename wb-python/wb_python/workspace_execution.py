"""Run ordinary development commands against a Session-owned working copy."""

import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import stat
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from ._files import no_links, open_directory, open_regular_at, read_regular
from .api_runtime import safe_text
from .errors import require
from .workspace_discovery import root_path, text_prefix


DRIVER = Path('/usr/bin/bwrap')
OUTPUT_BYTES = 16384
WORK_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,47}', re.ASCII)


def present():
    return DRIVER.is_file() and os.access(DRIVER, os.X_OK)


def available():
    if not present():
        return False
    with TemporaryDirectory(prefix='wb-exec-probe-') as directory:
        copy = Path(directory)
        (copy / 'base').mkdir()
        (copy / 'work').mkdir()
        try:
            code, timed_out, raw, _ = collect(command_line(copy, 'printf READY'), monotonic() + 3)
        except OSError:
            return False
    return code == 0 and not timed_out and raw == b'READY'


def copy_inputs(discovery, roots, destination, deadline):
    """Copy eligible ordinary sources by descriptor without following links."""
    manifest = {}
    def copy_file(path, parent):
        if str(path) not in manifest:
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            manifest[str(path)] = copy_verified_file(parent, path.name, target, textual=True)

    def visit(path, *, selected=False):
        require(monotonic() < deadline, 'time_limit', 'The authorized execution deadline elapsed while staging inputs.')
        ordinary = discovery.allows(path)
        if not ordinary and not selected:
            return
        require(ordinary, 'execution_input_denied', 'Select an ordinary project file or directory.')
        if not path.parts:
            with discovery.directory(path) as container, os.scandir(container) as entries:
                for entry in entries:
                    visit(path / entry.name)
            return
        with open_directory(discovery.wb.workspace, path.parent.parts, identity=discovery.identity) as parent:
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and discovery.supports(path, discovery.suffixes)):
                copy_file(path, parent)
                return
        if stat.S_ISDIR(info.st_mode):
            with discovery.directory(path) as container, os.scandir(container) as entries:
                for entry in entries:
                    visit(path / entry.name)
        else:
            require(not selected, 'execution_input_denied', 'Select a regular ordinary project input.')

    for root in roots:
        visit(root_path(root), selected=True)
    return manifest


def command_line(copy, program, *, script=None):
    command = ['/bin/sh', '-c', program] if script is None else ['/bin/sh', '/command']
    script_mount = [] if script is None else ['--ro-bind', str(script), '/command']
    return [str(DRIVER), '--unshare-all', '--unshare-user',
            '--disable-userns', '--cap-drop', 'ALL', '--die-with-parent', '--new-session',
            '--clearenv', '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp',
            '--setenv', 'LC_ALL', 'C.UTF-8', '--setenv', 'PYTHONNOUSERSITE', '1',
            '--ro-bind', '/usr/bin', '/usr/bin', '--ro-bind', '/usr/lib', '/usr/lib',
            '--ro-bind-try', '/usr/lib64', '/usr/lib64', '--ro-bind', '/usr/share', '/usr/share',
            '--ro-bind-try', '/etc/alternatives', '/etc/alternatives',
            '--ro-bind-try', '/etc/ld.so.cache', '/etc/ld.so.cache',
            '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--proc', '/proc', '--dev', '/dev',
            '--tmpfs', '/tmp', *script_mount,
            '--ro-bind', str(copy / 'base'), '/base', '--bind', str(copy / 'work'), '/work',
            '--chdir', '/work', '--', *command]


def collect(argv, deadline, *, output=None):
    raw = bytearray()
    seen = 0
    timed_out = False
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True, env={}) as process:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while selector.get_map() or process.poll() is None:
                    room = deadline - monotonic()
                    if room <= 0:
                        timed_out = True
                        break
                    for key, _ in selector.select(min(room, 0.5)):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fd)
                        seen += len(chunk)
                        if output is not None:
                            output.write(chunk)
                        else:
                            raw.extend(chunk[:max(0, OUTPUT_BYTES - len(raw))])
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
    return process.returncode, timed_out, raw, seen


def copy_verified_file(parent, name, target, *, textual):
    digest = hashlib.sha256()
    with open_regular_at(parent, name) as source, target.open('xb') as output:
        before = os.fstat(source.fileno())
        chunks = source if textual else iter(lambda: source.read(65536), b'')
        for raw in chunks:
            if textual:
                text = raw.decode('utf-8')
                if text.strip():
                    safe_text(text, None)
            output.write(raw)
            digest.update(raw)
        after = os.stat(name, dir_fd=parent, follow_symlinks=False)
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
                'working_copy_changed', 'The source entry changed while it was being copied.')
    target.chmod(0o700 if before.st_mode & stat.S_IXUSR else 0o600)
    return digest.hexdigest()


def snapshot_saved_tree(source, destination, *, discovery=None):
    """Copy an owned tree by descriptor and return its content digests."""
    hashes = {}
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

    def walk(descriptor, relative, target):
        target.mkdir(mode=0o700)
        with os.scandir(descriptor) as entries:
            for entry in entries:
                path = relative / entry.name
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(entry.name, flags, dir_fd=descriptor)
                    try:
                        walk(child, path, target / entry.name)
                    finally:
                        os.close(child)
                    continue
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                        (discovery is None or (discovery.allows(path) and discovery.supports(path, discovery.suffixes))),
                        'unsafe_working_copy_recovery', 'A saved entry is linked, nonregular, or outside the current source grant.')
                hashes[path.as_posix()] = copy_verified_file(descriptor, entry.name, target / entry.name,
                                                            textual=discovery is not None)

    with open_directory(no_links(source)) as descriptor:
        walk(descriptor, root_path('.'), destination)
    return hashes


def fork_saved_copies(session, discovery, source_session, names):
    """Restore a parked Session's verified bases into a new Session's writable copies."""
    require(isinstance(names, list) and all(isinstance(name, str) and WORK_ID.fullmatch(name) for name in names),
            'invalid_working_copies', 'Recover the saved list of exact working-copy names.')
    if not names:
        return
    wb = session.wb
    origin = wb._recovery_directory(session.profile, source_session)
    wb.recover_handoff(session.profile, source_session)
    info = no_links(session.directory).stat()
    require((info.st_dev, info.st_ino) == session._directory_identity,
            'unsafe_path', 'The selected Session directory changed.')
    destination = no_links(session.directory / 'execution')
    require(not destination.exists(), 'working_copy_recovery_conflict', 'Recover into a fresh Session before preparing new copies.')
    receipts = []
    with TemporaryDirectory(dir=session.directory, prefix='recovery-') as staging:
        tree = Path(staging) / 'execution'
        tree.mkdir(mode=0o700)
        for name in dict.fromkeys(names):
            original = no_links(origin / 'execution' / name)
            copy = tree / name
            copy.mkdir(mode=0o700)
            raw = read_regular(original / 'inputs.json', None)
            try:
                expected = json.loads(raw)
            except (ValueError, UnicodeError):
                require(False, 'working_copy_manifest', 'The saved base input manifest could not be decoded.')
            require(isinstance(expected, dict), 'working_copy_manifest', 'The saved base inputs need a valid manifest.')
            base = snapshot_saved_tree(original / 'base', copy / 'base', discovery=discovery)
            require(base == expected, 'working_copy_manifest', 'A saved working-copy base differs from its recorded input digests.')
            work = snapshot_saved_tree(original / 'work', copy / 'work')
            (copy / 'inputs.json').write_bytes(raw)
            receipts.append({'workdir': name, 'base_files': len(base), 'working_files': len(work),
                             'input_manifest_sha256': hashlib.sha256(raw).hexdigest()})
        tree.rename(destination)
    session.record('working_copies_recovered', {'source_session': source_session, 'copies': receipts})


def execute(session, discovery, name, inputs, program, seconds):
    require(present(), 'execution_driver_unavailable', 'Select a Linux environment with Bubblewrap.')
    require(WORK_ID.fullmatch(name), 'invalid_working_copy', 'Select a short lowercase working-copy name.')
    safe_text(program, None)
    selected = json.loads(inputs)
    require(type(selected) is list and all(isinstance(value, str) for value in selected),
            'invalid_execution_inputs', 'Supply a JSON array of project-relative input paths.')
    deadline = monotonic() + seconds
    info = no_links(session.directory).stat()
    require((info.st_dev, info.st_ino) == session._directory_identity,
            'unsafe_path', 'The original Session directory changed.')
    area = no_links(session.directory / 'execution')
    area.mkdir(mode=0o700, exist_ok=True)
    copy = no_links(area / name)
    created = not copy.exists()
    if created:
        with TemporaryDirectory(dir=area, prefix='stage-') as staging:
            staged = Path(staging) / 'copy'
            (staged / 'base').mkdir(parents=True)
            manifest = copy_inputs(discovery, selected, staged / 'base', deadline)
            shutil.copytree(staged / 'base', staged / 'work')
            (staged / 'inputs.json').write_text(json.dumps(manifest, sort_keys=True), encoding='utf-8')
            staged.rename(copy)
    else:
        require(not selected and (copy / 'inputs.json').is_file(), 'execution_copy_exists',
                'Use [] to continue a working copy, or select a new name for new inputs.')
    require(monotonic() < deadline, 'time_limit', 'Continue the working copy in a new execution slice.')
    for folder in ('base', 'work'):
        require(no_links(copy / folder).is_dir(), 'unsafe_path', 'The working-copy directory is unavailable.')
    output_id = uuid4().hex
    outputs = no_links(session.directory / 'execution-output')
    outputs.mkdir(mode=0o700, exist_ok=True)
    session.record('workspace_execution_started', {'workdir': name, 'created': created, 'output_id': output_id,
                                                   'command_sha256': hashlib.sha256(program.encode()).hexdigest()})
    try:
        with TemporaryDirectory(dir=area, prefix='command-') as command_dir:
            script = Path(command_dir) / 'command'
            script.write_text(program, encoding='utf-8')
            args = command_line(copy, program, script=script)
            with (outputs / output_id).open('xb') as output:
                exit_code, timed_out, _, seen = collect(args, deadline, output=output)
    except KeyboardInterrupt:
        session.record('workspace_execution_interrupted', {'workdir': name, 'output_id': output_id})
        raise
    status = 'timeout' if timed_out else 'passed' if exit_code == 0 else 'failed'
    evidence = {'workdir': name, 'status': status, 'exit_code': exit_code,
                'output_bytes': seen, 'output_id': output_id}
    session.record('workspace_execution_finished', evidence)
    return {**evidence, **read_output(session, output_id, 0)}


def read_output(session, output_id, offset):
    require(re.fullmatch(r'[0-9a-f]{32}', output_id) and type(offset) is int and offset >= 0,
            'invalid_output_locator', 'Use this Session’s output ID and the returned character offset.')
    contents = []
    position = 0
    size = 0
    following = None
    folder = no_links(session.directory / 'execution-output')
    with open_directory(folder) as directory, open_regular_at(directory, output_id) as stream:
        for raw in stream:
            text = raw.decode('utf-8', errors='replace')
            end = position + len(text)
            if end > offset:
                if text.strip():
                    safe_text(text, None)
                text = text[max(0, offset - position):]
                prefix, remaining = text_prefix(text, OUTPUT_BYTES - size)
                contents.append(prefix)
                size += len(prefix.encode())
                if remaining:
                    following = max(offset, position) + len(prefix)
                    break
            position = end
    return {'output': ''.join(contents), 'output_id': output_id, 'truncated': following is not None,
            **({'next_offset': following} if following is not None else {})}


def save_output(session, payload):
    outputs = no_links(session.directory / 'execution-output')
    outputs.mkdir(mode=0o700, exist_ok=True)
    output_id = uuid4().hex
    with (outputs / output_id).open('xb') as output:
        output.write(payload)
    return output_id

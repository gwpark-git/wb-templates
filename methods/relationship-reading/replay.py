"""Reproduce the example with trusted local package roots and disposable sources."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
FILES = ('clock.org', 'index.org', 'selection.json')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_example(name):
    """Treat the fixed, short example data as inert bytes."""
    path = HERE/name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError('Missing or oversized example')
    with path.open('rb') as stream:
        body = stream.read(65537)
    if len(body)>65536:
        raise ValueError('Oversized example')
    return body


def distinct(pairs):
    """Keep the reader and comparison from disagreeing about a repeated field."""
    data = dict(pairs)
    if len(data)!=len(pairs):
        raise ValueError('Repeated example field')
    return data


def invoke(tool, args, data=None, codes=(0,)):
    """Run only named reviewed Python commands. Keep each exit and returned byte count."""
    proc = subprocess.run([sys.executable, '-B', str(tool), *args], input=data,
                          capture_output=True, timeout=15, check=False)
    if proc.returncode not in codes:
        raise ValueError(f'{tool.name} refused the example (exit {proc.returncode})')
    return proc.returncode, json.loads(proc.stdout), len(proc.stdout)


def observation(targets):
    """Normalize the question to one checked outgoing edge, preserving its edition."""
    return dict(decision='inspect' if targets else 'unresolved',
                evidence={'targets':targets}, effects=[])


def collect(knowledge):
    """Compare two direct probes with one checked query at each controlled revision."""
    inputs = {f:read_example(f) for f in (*FILES,'questions.json')}
    task = json.loads(inputs['questions.json'],object_pairs_hook=distinct)
    selection = json.loads(inputs['selection.json'],object_pairs_hook=distinct)
    if (task['schema'] != 'wb.relationship-exercise.v1'
            or [(c['id'],c['kind']) for c in task['cases']] != [
                ('original','ordinary'), ('edited','exception'), ('restored','recovery')]
            or any(c['expected'] not in ([],['clock']) for c in task['cases'])):
        raise ValueError('Unrecognized example')
    # Never accept arbitrary file paths, scripts or private selections from the fixture.
    if [(r['id'], r['path'], r['related']) for r in selection['sources']] != [
            ('index','index.org',['clock']), ('clock','clock.org',['index'])]:
        raise ValueError('Unexpected selection')
    descriptor = {r['id']:{k:r[k] for k in ('id','owner','sha256')} for r in selection['sources']}
    scope = dict(owner='example', purpose=task['purpose'], audience=task['audience'],
                 policy=sha(inputs['selection.json']), rule='one selected outgoing target',
                 oracle=sha(inputs['questions.json']))
    def route(edition):
        return dict(edition=edition,scope=scope,cases=[],measures=dict(calls=0,bytes=0))
    packet = dict(schema='wb.refactoring-comparison.v1', scope=scope, cases=[],
                  baseline=route('0.1.3 descriptor and metadata'), candidate=route('0.1.3 checked-related'))
    with tempfile.TemporaryDirectory() as name:
        d = Path(name)
        for file in FILES:
            (d/file).write_bytes(inputs[file])
        original = (d/'clock.org').read_bytes()
        for row in task['cases']:
            payload = original
            if row['id']=='edited':
                payload = original.replace(b'Start at input loading.', b'Start after input loading.')
                if payload == original:
                    raise ValueError('The clock did not change')
            (d/'clock.org').write_bytes(payload)
            def snapshot():
                return {f:sha((d/f).read_bytes()) for f in FILES}
            prior = snapshot()
            fingerprint = sha(json.dumps([task['question'],prior],sort_keys=True).encode())
            item = dict(id=row['id'],input=fingerprint)
            packet['cases'].append(dict(item,kind=row['kind'],
                                        expected=observation([descriptor[k] for k in row['expected']])))
            def probe(route, source, mode, codes=(0,)):
                status, result, size = invoke(knowledge, ['--root',name,'--selection',str(d/'selection.json'),
                                                         '--source',source,'--mode',mode],codes=codes)
                counts = packet[route]['measures']
                counts['calls'] += 1
                counts['bytes'] += size
                return status, result
            _, declared = probe('baseline','index','related')
            if declared['related'] != [descriptor['clock']]:
                raise ValueError('Expected the original declaration')
            code, target = probe('baseline','clock','metadata',(0,2))
            if code and target != {'status':'refused','reason':'Source edition unavailable or changed'}:
                raise ValueError('Unexpected reason for a miss')
            left = [] if code else [{k:target[k] for k in ('id','owner','sha256')}]
            if prior != snapshot():
                raise ValueError('The individual route changed its inputs')
            _, right = probe('candidate','index','checked-related')
            if (prior != snapshot() or right['coverage'] != 'matching-selected-editions-only'
                    or any(right[k] != declared[k] for k in ('id','owner','path','sha256'))):
                raise ValueError('The reading changed its input or origin')
            for label, rows in [('baseline',left), ('candidate',right['checked_related'])]:
                packet[label]['cases'].append(dict(item,observed=observation(rows)))
    return packet


def tool(root, name, version, script):
    """Check declared compatibility. The operator must supply reviewed package code."""
    manifest = json.loads((root/'plugin.json').read_text())
    if (manifest.get('name'),manifest.get('version')) != (name,version):
        raise ValueError('Expected '+name+' '+version)
    return (root/'scripts'/script).resolve(strict=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--knowledge',type=Path,required=True)
    parser.add_argument('--development',type=Path,required=True)
    args = parser.parse_args()
    knowledge = tool(args.knowledge, 'wb-project-knowledge', '0.1.3', 'resolve_knowledge.py')
    development = tool(args.development, 'wb-active-development', '0.2.12', 'active_development.py')
    packet = collect(knowledge)
    raw = json.dumps(packet,sort_keys=True).encode()
    code, report, _ = invoke(development,['compare'],data=raw,codes=(0,3))
    if report['packet_sha256'] != sha(raw):
        raise ValueError('Comparison refers to another input')
    print(json.dumps(dict(packet=packet, resolver_sha256=sha(knowledge.read_bytes()), comparison=report),indent=2))
    return code


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,subprocess.TimeoutExpired) as exc:
        print('Exercise unavailable:',exc,file=sys.stderr)
        sys.exit(2)

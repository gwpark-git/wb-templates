#!/usr/bin/env python3
"""Make or inspect the pointer tables in one researcher's Org case. No source resolution."""
import argparse
import json
import re
import sys
from collections import defaultdict

MAX = 131072
HEADINGS = {
    'review_case': ('Question', 'Edition', 'Purpose', 'Scope'),
    'review_steps': ('Number', 'Criterion', 'State', 'Note', 'Resume'),
    'review_inputs': ('Criterion', 'Role', 'Source', 'Edition', 'Locator'),
}
STATES = ('open', 'deferred', 'recorded', 'reopened', 'set-aside')
ROLES = ('requires', 'limits', 'objections', 'context')
NOTICES = (
    ('Material', 'Citation or notice to retain'),
    ('Research review', 'Gunwoo Park, wb-templates. Keep LICENSE (MIT) and the revision used.'),
    ('Runtime', 'Python standard library under PSF and bundled terms.'),
)


def ident(value):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,95}', value):
        raise ValueError('Provide a local identifier of 1 to 96 letters, digits, dots, underscores or hyphens')
    return value


def new(case, criteria):
    """Produce just the tables. The researcher supplies every criterion."""
    if len(case) != 4 or len(criteria) > 80 or len(set(criteria)) != len(criteria):
        raise ValueError('Supply one case and at most 80 distinct criteria')
    rows = {
        'review_case': [tuple(map(ident, case))],
        'review_steps': [(str(i), ident(c), 'open', '-', '-') for i, c in enumerate(criteria, 1)],
        'review_inputs': [],
    }
    parts = []
    for name, headings in HEADINGS.items():
        parts.extend(['#+name: ' + name, '| ' + ' | '.join(headings) + ' |',
                      '|' + '+'.join('-'*(len(s)+2) for s in headings) + '|'])
        parts.extend('| ' + ' | '.join(row) + ' |' for row in rows[name])
        parts.append('')
    return '\n'.join(parts)


def parse(raw):
    """Only the three isolated tables are valid input. No prose or executable blocks."""
    if len(raw) > MAX:
        raise ValueError('Limit input to the three tables, at most 128 KiB')
    tables = {}
    active = None
    for line in raw.decode('utf-8').splitlines():
        if not line.strip():
            active = None
        elif line.startswith('#+name: '):
            active = line[8:].strip()
            if active not in HEADINGS or active in tables:
                raise ValueError('Unknown or repeated table')
            tables[active] = []
        elif active and line.startswith('|') and line.endswith('|'):
            if re.fullmatch(r'\|[-+]+\|', line):
                continue
            row = tuple(s.strip() for s in line[1:-1].split('|'))
            if len(row) != len(HEADINGS[active]):
                raise ValueError('Unexpected number of columns')
            tables[active].append(row)
        else:
            raise ValueError('Supply only the three named tables. Keep prose at its owner.')
    if set(tables) != set(HEADINGS):
        raise ValueError('Missing table')
    for key, header in HEADINGS.items():
        if not tables[key] or tables[key].pop(0) != header:
            raise ValueError('Unexpected column headings')
    if len(tables['review_case']) != 1:
        raise ValueError('Inspect one question and purpose at a time')
    case = dict(zip(HEADINGS['review_case'], map(ident, tables['review_case'][0]), strict=True))
    history = defaultdict(list)
    for i, (n, field, state, note, resume) in enumerate(tables['review_steps'], 1):
        if str(i) != n or state not in STATES:
            raise ValueError('Use consecutive step numbers starting at one and a known state')
        for ref in (note, resume):
            if ref != '-':
                ident(ref)
        if state == 'deferred' and resume == '-':
            raise ValueError('A deferral needs a return point')
        if state in ('recorded', 'set-aside') and note == '-':
            raise ValueError('Identify the owner note for this disposition')
        history[ident(field)].append(dict(number=i, state=state, note=note, resume=resume))
    if len(history) > 80:
        raise ValueError('At most 80 selected criteria per excerpt')
    refs = defaultdict(list)
    seen = set()
    for row in tables['review_inputs']:
        field, role, source, edition, locator = map(ident, row)
        if field not in history or role not in ROLES or row in seen:
            raise ValueError('Undeclared criterion, unknown role or duplicate reference')
        seen.add(row)
        refs[field].append(dict(role=role, source=source, edition=edition, locator=locator))
    return case, dict(history), dict(refs)


def read(raw, only=None, current=(), absent=(), question_edition=None):
    case, history, refs = parse(raw)
    case['check'] = ('unchecked' if question_edition is None else 'same edition'
                     if ident(question_edition) == case['Edition'] else 'changed')
    if only is not None and only not in history:
        raise ValueError('Criterion was not selected')
    known = {row['source'] for values in refs.values() for row in values}
    observations = {}
    for item in current:
        key, sep, version = item.partition('=')
        if not sep or key not in known or key in observations:
            raise ValueError('Expected a unique selected source and its observed edition')
        observations[key] = ident(version)
    for key in absent:
        if key not in known or key in observations:
            raise ValueError('Unknown, duplicate or contradictory observation')
        observations[key] = None
    entries = {}
    for field, steps in history.items():
        if only is not None and only != field:
            continue
        rows = []
        for ref in refs.get(field, []):
            key = ref['source']
            check = ('unchecked' if key not in observations else 'unavailable' if observations[key] is None
                     else 'same edition' if ref['edition'] == observations[key] else 'changed')
            rows.append(dict(ref, check=check))
        entries[field] = dict(last=steps[-1], history=steps, references=rows,
                              recheck=any(row['check'] in ('changed', 'unavailable') for row in rows))
    return dict(case=case, criteria=entries, scope='Owner pointers only. No scientific interpretation or link.',
                software=NOTICES)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--new', nargs=4, metavar=('QUESTION', 'EDITION', 'PURPOSE', 'SCOPE'))
    parser.add_argument('--criterion', action='append', default=[])
    parser.add_argument('--only')
    parser.add_argument('--question-edition')
    parser.add_argument('--current', action='append', default=[], metavar='SOURCE=EDITION')
    parser.add_argument('--absent', action='append', default=[], metavar='SOURCE')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    if args.new:
        if args.only is not None or args.current or args.absent or args.json or args.question_edition is not None:
            parser.error('Choose either a new Org form or an inspection')
        print(new(args.new, args.criterion))
        return 0
    if args.criterion:
        parser.error('Select criteria when creating the form')
    data = read(sys.stdin.buffer.read(MAX+1), args.only, args.current, args.absent, args.question_edition)
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(data['scope'])
        print(' | '.join(k + ' ' + v for k, v in data['case'].items()))
        if data['case']['check'] == 'changed':
            print('Question changed. Return to the original before reusing this record.')
        if not data['criteria']:
            print('No criterion selected.')
        for key, row in data['criteria'].items():
            print(key, '—', row['last']['state'], '— return at', row['last']['resume'])
            for step in row['history']:
                print('  Step', step['number'], step['state'], 'note', step['note'], 'return', step['resume'])
            for ref in row['references']:
                print(' ', ref['role'], ref['source'], ref['edition'], ref['locator'], '—', ref['check'])
            if not row['references']:
                print('  No source selected.')
            if row['recheck']:
                print('  Recheck the indicated references. The stored step is unchanged.')
        for notice in NOTICES:
            print(' | '.join(notice))
    return 3 if data['case']['check'] == 'changed' or any(entry['recheck'] for entry in data['criteria'].values()) else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError):
        sys.exit('Cannot inspect these tables. Check the example, field names, steps and reference identifiers.')

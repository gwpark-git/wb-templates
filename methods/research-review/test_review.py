"""Use pointers only. No user record or subject matter is needed."""
from pathlib import Path
import subprocess
import sys
import unittest

import review

HERE = Path(__file__).parent
EXAMPLE = (HERE / 'example.org').read_bytes()
CASE = ('Q1', 'r1', 'purpose', 'private')
OPTIONS = ['physical-quantity', 'notation', 'weak-formulation']


class ReviewTests(unittest.TestCase):
    def test_user_selects_axes(self):
        self.assertEqual(review.read(review.new(CASE, []).encode())['criteria'], {})
        out = review.read(review.new(CASE, OPTIONS).encode())
        self.assertEqual(list(out['criteria']), OPTIONS)
        for row in out['criteria'].values():
            self.assertEqual(row['last']['state'], 'open')
            self.assertEqual(row['references'], [])
            self.assertEqual(set(row), {'history', 'last', 'references', 'recheck'})
        with self.assertRaises(ValueError):
            review.new(CASE, ['same', 'same'])

    def test_deferral_does_not_change_other_rows(self):
        before = review.read(EXAMPLE)
        one = review.read(EXAMPLE, 'layout', current=['draft=v3'])
        row = one['criteria']['layout']
        self.assertEqual(row['last'], dict(number=3, state='deferred', note='n1', resume='page-4'))
        self.assertTrue(row['recheck'])
        self.assertEqual(row['references'][1]['role'], 'objections')
        self.assertEqual(row['references'][1]['check'], 'unchecked')
        self.assertNotIn('delivery', one['criteria'])
        other = review.read(EXAMPLE, current=['draft=v3'])['criteria']['delivery']
        self.assertEqual(other, before['criteria']['delivery'])
        self.assertEqual(other['last']['state'], 'recorded')
        self.assertEqual(review.read(EXAMPLE), before)

    def test_loss_restore_and_reopen(self):
        missing = review.read(EXAMPLE, absent=['review'])['criteria']['layout']
        self.assertEqual(missing['references'][1]['check'], 'unavailable')
        self.assertTrue(missing['recheck'])
        raw = EXAMPLE.replace(b'#+name: review_inputs', b'| 5 | layout | reopened | n3 | rev-2 |\n\n#+name: review_inputs')
        raw = raw.replace(b'-      |\n\n| 5', b'-      |\n| 5')
        restored = review.read(raw, current=['review=v1', 'draft=v2'])['criteria']['layout']
        self.assertEqual(restored['history'][:-1], missing['history'])
        self.assertEqual(restored['last']['state'], 'reopened')
        self.assertFalse(restored['recheck'])
        self.assertEqual(restored['references'][1]['role'], 'objections')

    def test_source_has_distinct_roles(self):
        raw = EXAMPLE + b'| delivery | context | draft | v2 | header |\n'
        pair = review.read(raw, current=['draft=v3'])['criteria']
        self.assertTrue(all(v['recheck'] for v in pair.values()))
        self.assertEqual(pair['delivery']['last']['state'], 'recorded')
        self.assertEqual(pair['delivery']['references'][-1]['role'], 'context')

    def test_scope_and_question(self):
        self.assertEqual(review.read(EXAMPLE)['case']['check'], 'unchecked')
        before = review.read(EXAMPLE, question_edition='r1')
        after = review.read(EXAMPLE, question_edition='r2')
        self.assertEqual(before['criteria'], after['criteria'])
        self.assertEqual(before['case']['check'], 'same edition')
        self.assertEqual(after['case']['check'], 'changed')

    def test_refusals(self):
        for raw in [EXAMPLE * 2, b'x'*(review.MAX+1), EXAMPLE + b'#+begin_src sh\n',
                    EXAMPLE.replace(b'layout', b'../file'), EXAMPLE.replace(b'deferred', b'accepted'),
                    EXAMPLE.replace(b'recorded', b'rejected'), EXAMPLE.replace(b'n2', b'-'),
                    EXAMPLE.replace(b'page-4', b'-', 1), EXAMPLE.replace(b'3      |', b'9      |'),
                    EXAMPLE + b'| delivery | limits | terms | v1 | section-2 |\n',
                    EXAMPLE + b'| layout | implies | X | v1 | A |\n',
                    EXAMPLE + b'| unknown | requires | X | v1 | m |\n',
                    EXAMPLE.replace(b'review_steps', b'scientific_links')]:
            with self.subTest(raw=raw[-36:]), self.assertRaises(ValueError):
                review.read(raw)
        for kwargs in [dict(current=['draft=v2', 'draft=v3']), dict(only='unknown'),
                       dict(current=['draft=v2'], absent=['draft']), dict(absent=['unknown'])]:
            with self.assertRaises(ValueError):
                review.read(EXAMPLE, **kwargs)

    def test_cli(self):
        for args, code in [([], 0), (['--absent', 'review'], 3), (['--current', 'draft=v3'], 3),
                           (['--question-edition', 'r2'], 3), (['--only','unknown'], 1),
                           (['--current','draft=v2','--json'], 0)]:
            proc = subprocess.run([sys.executable, '-I', '-B', str(HERE/'review.py'), *args],
                                  capture_output=True, input=EXAMPLE, timeout=5)
            self.assertEqual(proc.returncode, code, proc.stderr)
            if code != 1:
                self.assertIn(b'MIT', proc.stdout)
                self.assertNotIn(b'accepted', proc.stdout)

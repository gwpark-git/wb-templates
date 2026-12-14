from dataclasses import replace
from pathlib import Path
import unittest
from check import FIRST, SECOND, cases, check_arrow, inspect


class Reading(unittest.TestCase):
    def test_examples_follow_the_notes(self):
        here = Path(__file__).resolve().parent
        text = (here / 'RECEIPT.org').read_text(encoding='utf-8')
        rows = [tuple(v.strip() for v in line[1:-1].split('|'))
                for line in text.splitlines() if line.startswith('| ')]
        self.assertEqual(rows[0], ('Receipt', 'Action', 'Receiver', 'Generation', 'Output'))
        self.assertEqual(rows[1:], [(r.receipt, r.action, r.receiver, str(r.generation), r.result)
                                    for r in (FIRST, SECOND)])
        request = (here / 'REQUEST.org').read_text(encoding='utf-8')
        scope = (here / 'SCOPE.org').read_text(encoding='utf-8')
        self.assertIn(f'The intended operation is {FIRST.action}.', request)
        self.assertIn(f'may inspect {FIRST.receiver} generation {FIRST.generation}', scope)
        self.assertIs(FIRST.allowed, True)
        self.assertIs(SECOND.allowed, True)

    def test_questions(self):
        rows = [(inspect(x, 'compare'), inspect(x, 'recover')) for _,x in cases()]
        self.assertEqual(rows, [('same text','inspect original'), ('same text','other action'),
                                ('unresolved','unresolved'), ('different text','recheck edition'),
                                *[('unavailable','unavailable')]*4, ('same text','inspect original')])

    def test_no_implicit_yes(self):
        for row in (replace(FIRST, allowed=1), replace(FIRST, generation=True)):
            self.assertEqual(inspect(row,'recover'),'unavailable')
        with self.assertRaises(ValueError):
            inspect(FIRST,'dispatch')

    def test_kind_direction_and_binding(self):
        self.assertTrue(check_arrow('receipt:First','records','action:A'))
        for triple in [('action:A','records','receipt:First'),('receipt:Second','records','action:A'),
                       ('reader:First','records','action:A'),('receipt:First','permits','action:A')]:
            self.assertFalse(check_arrow(*triple))

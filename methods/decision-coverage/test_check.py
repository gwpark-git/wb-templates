"""Membership tests use a population specified outside the observations."""
import unittest
from check import compare, exercise
from calculations import exercise as blank_form


class DecisionCoverage(unittest.TestCase):
    def test_comparison_levels(self):
        result = blank_form()
        self.assertEqual(result['substitution'], dict(complete=False, repeated=[],
                                                    missing=[('unknown', 'form', 'reasoning')],
                                                    extra=[('FEM', 'form', 'reasoning')]))
        self.assertTrue(result['restored']['complete'])
        self.assertEqual(result['fields']['reasoning'], 'unknown')
        self.assertEqual(result['fields']['technique'], 'FEM')
        self.assertEqual(result['scientific_links'], [])

    def test_examples(self):
        results = exercise()
        self.assertEqual([k for k, r in results.items() if r['complete']], ['restored'])
        self.assertEqual(len(results['view-only']['missing']), 3)
        self.assertEqual(len(results['required-only']['missing']), 4)
        self.assertEqual(results['same-count']['repeated'], [('notice', 'export', 'limits')])
        for name in ('wrong-role', 'reversed', 'same-count'):
            self.assertEqual(results[name]['missing'], [('unsettled-rights', 'export', 'objections')])
        self.assertEqual(results['wrong-role']['extra'], [('unsettled-rights', 'export', 'context')])
        self.assertEqual(results['reversed']['extra'], [('export', 'unsettled-rights', 'objections')])

    def test_scope_and_order(self):
        first, other = ('a', 'q', 'limit'), ('b', 'q', 'limit')
        self.assertTrue(compare([first, other], [other, first])['complete'])
        self.assertFalse(compare([first], [])['complete'])
        for bad in ([], [first, first], [('', 'q', 'limit')], ['abc']):
            with self.assertRaises(ValueError):
                compare(bad, [first])

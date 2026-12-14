"""One form with a known numerical technique. No comparison of studies."""
import json

from check import compare


def exercise():
    fields = dict(question='unknown', reasoning='unknown', formulation='unknown',
                  technique='FEM', implementation='unknown', observation='unknown',
                  evidence='unknown')
    expected = [(value, 'form', role) for role, value in fields.items()]
    mistaken = dict(fields, reasoning=fields['technique'])
    seen = [(value, 'form', role) for role, value in mistaken.items()]
    repaired = [(value, 'form', role) for role, value in fields.items()]
    return dict(fields=fields, substitution=compare(expected, seen),
                restored=compare(expected, repaired), scientific_links=[],
                software='Gunwoo Park, wb-templates, MIT. Python standard library, PSF and bundled terms.')


if __name__ == '__main__':
    print(json.dumps(exercise(), indent=2))

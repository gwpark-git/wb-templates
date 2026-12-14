"""A worksheet for one shared, authorized scope. Standard library only."""
from collections import Counter
import json


# The owner lists directed uses before the analyst examines the observations.
# A row is (source, decision, role). The same source can have several roles.
EXPECTED = (
    ('table', 'view', 'requires'),
    ('legend', 'view', 'limits'),
    ('style', 'view', 'context'),
    ('table', 'export', 'requires'),
    ('notice', 'export', 'limits'),
    ('unsettled-rights', 'export', 'objections'),
)
VIEW = (('table', 'view', 'requires'), ('legend', 'view', 'limits'),
        ('style', 'view', 'context'))
EXPORT = (('table', 'export', 'requires'), ('notice', 'export', 'limits'),
          ('unsettled-rights', 'export', 'objections'))


def counts(rows):
    result = Counter()
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 3 or not all(
                isinstance(s, str) and s.strip() and s.isprintable() for s in row):
            raise ValueError('Expected source, decision and role')
        result[tuple(row)] += 1
    return result


def compare(expected, observed):
    """One explicit scope. Membership, direction and role all matter."""
    universe, seen = counts(expected), counts(observed)
    if not universe or any(n != 1 for n in universe.values()):
        raise ValueError('Expected unique nonempty owner rows')
    missing = sorted(universe.keys() - seen.keys())
    extra = sorted(seen.keys() - universe.keys())
    repeated = sorted(key for key, n in seen.items() if n > 1)
    return dict(complete=not (missing or extra or repeated), missing=missing,
                extra=extra, repeated=repeated)


def exercise():
    cases = {
        'view-only': VIEW,
        'required-only': (VIEW[0], EXPORT[0]),
        'same-count': VIEW + EXPORT[:2] + (EXPORT[1],),
        'wrong-role': VIEW + EXPORT[:2] + (('unsettled-rights', 'export', 'context'),),
        'reversed': VIEW + EXPORT[:2] + (('export', 'unsettled-rights', 'objections'),),
        'restored': VIEW + EXPORT,
    }
    return {key: compare(EXPECTED, sample) for key, sample in cases.items()}


if __name__ == '__main__':
    print(json.dumps(dict(cases=exercise(), authority='Review only. Rights remain unsettled.',
                          software='Gunwoo Park, wb-templates, MIT. Python standard library, PSF and bundled terms.'),
                     indent=2))

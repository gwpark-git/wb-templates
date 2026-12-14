"""Reproduce the two questions in the worksheet. No files, grants or operations."""
from dataclasses import dataclass, replace
import sys


@dataclass(frozen=True)
class Evidence:
    action: str
    receipt: str
    receiver: str
    generation: int
    allowed: bool
    result: str


FIRST = Evidence('A', 'First', 'Desk', 1, True, 'two')
SECOND = Evidence('B', 'Second', 'Desk', 1, True, 'two')


def inspect(row, question):
    """The owner table is fixed. An empty view never reports hidden details."""
    if question not in ('compare', 'recover'):
        raise ValueError('Choose a decision.')
    if (row is None or row.allowed is not True or row.receiver != 'Desk'
            or type(row.generation) is not int or row.generation != 1):
        return 'unavailable'
    if (row.action, row.receipt) not in (('A', 'First'), ('B', 'Second')):
        return 'unresolved'
    if question == 'compare':
        return 'same text' if row.result == FIRST.result else 'different text'
    if row.action != 'A':
        return 'other action'
    return 'inspect original' if row.result == FIRST.result else 'recheck edition'


def check_arrow(subject, relation, target):
    """A reverse lookup still reports the original ordered triple."""
    links = {('receipt:First', 'records', 'action:A'), ('receipt:Second', 'records', 'action:B')}
    return (subject, relation, target) in links


def cases():
    return [('original', FIRST), ('intentional repeat', SECOND),
            ('swapped receipt', replace(FIRST, receipt='Second')),
            ('different result', replace(FIRST, result='three')),
            ('missing', None), ('closed', replace(FIRST, allowed=False)),
            ('other receiver', replace(FIRST, receiver='Archive')),
            ('changed generation', replace(FIRST, generation=2)), ('restored', FIRST)]


if __name__ == '__main__':
    print('Case | Compare displayed output with A | Recover A')
    for label, item in cases():
        print(label, inspect(item, 'compare'), inspect(item, 'recover'), sep=' | ')
    print('\nSoftware citations and license records')
    print('Material | Citation or notice to retain')
    print('Worksheet | Gunwoo Park, wb methods, operation recovery. Retain the MIT notice in LICENSE.')
    print('Interpreter | Python', sys.version.split()[0], 'uses the PSF License and bundled notices.')

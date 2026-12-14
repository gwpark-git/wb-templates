"""Format verified SHA-256 values as a compact Quarto appendix. MIT license."""
import json
import re
import sys


def prefixes(values, minimum=8):
    """Use one unambiguous prefix per distinct digest in this document."""
    unique = set(values)
    if not unique or not 1 <= minimum <= 64 or any(
            not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value)
            for value in unique):
        raise ValueError('Provide complete lowercase SHA-256 values')
    result = {}
    for value in sorted(unique):
        width = minimum
        while any(other != value and other.startswith(value[:width]) for other in unique):
            width += 1
        result[value] = value[:width]
    return result


def table(rows):
    if not isinstance(rows, dict) or not 1 <= len(rows) <= 256:
        raise ValueError('Expected 1 to 256 named records')
    if not all(re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_ ./()-]{0,95}', label)
               and isinstance(value, str) for label, value in rows.items()):
        raise ValueError('Use short plain labels and complete hex strings')
    ids = prefixes(rows.values())
    lines = ['::: {#file-hashes}', '', '**File identities**', '',
             '| ID | File | Full SHA-256 |', '|---|---|---|']
    for value, key in ids.items():
        labels = ', '.join(label for label, v in rows.items() if v == value)
        lines.append(f'| `{key}` | `{labels}` | `{value}` |')
    return '\n'.join(lines + ['', ':::', ''])


def unique_names(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('Duplicate file label')
    return dict(pairs)


if __name__ == '__main__':
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError('Input exceeds 64 KiB')
        sys.stdout.write(table(json.loads(raw.decode('utf-8'), object_pairs_hook=unique_names)))
    except (ValueError, RecursionError) as error:
        raise SystemExit(str(error))

#!/usr/bin/env python3
"""Strict JSON regression for the tutorial's callback, drain and latest paths."""
import argparse
import json
import math
from pathlib import Path


def reject_constant(value):
    raise ValueError('non-JSON numeric constant: ' + value)


def verify(output):
    # Parse EVERY line, rejecting NaN/Infinity as well as printf's lowercase inf.
    rows = [json.loads(line, parse_constant=reject_constant) for line in output.splitlines()]
    assert len(rows) == 9
    for raw in range(3):
        group = rows[raw * 3:(raw + 1) * 3]
        assert [row['type'] for row in group] == ['update', 'drain', 'latest']
        expected = [0, 1e308, None][raw]  # independently specified, no runtime conversion
        for row in group:
            assert row['raw'] == str(raw) and isinstance(row['raw'], str)
            assert row['engineering'] == expected
            assert row['unit'] == 'test unit'
            if expected is not None:
                assert math.isfinite(row['engineering'])
        update, drain, latest = group
        assert update['source'] == 11 and update['domain'] == 1 and update['pgn'] == 65286
        assert update['timestamp_ns'] == '1000' and update['clock_id'] == 7 and update['quality'] == 0
        assert update['signed_raw'] is None
        assert drain['catalog'] == update['catalog'] and drain['key'] == update['key']
        assert latest['status'] == 0  # valid raw observation, not a missing/failed getter
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    verify(Path(args.output).read_text())
    print('PASS strict JSON: 9 lines, 3 paths, raw0/1 finite and raw2 non-finite/null with exact raw strings')

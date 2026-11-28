#!/usr/bin/env python3
"""Permanent negative controls for the usage example's independent output oracle."""
import argparse
import copy
import json
from pathlib import Path
import unittest
import run as example


class OutputContract(unittest.TestCase):
    def test_expected_output(self):
        self.assertEqual(example.verify(OUTPUT, BUILD)['callbacks'], 24)

    def test_rejects_corrupted_or_incomplete_output(self):
        rows = [json.loads(line) for line in OUTPUT.splitlines()]
        update = next(i for i, row in enumerate(rows) if row['type'] == 'update')
        latest = next(i for i, row in enumerate(rows) if row.get('case') == 'stale')
        mutations = [
            (update, 'raw', 8000),  # JSON Number must not replace the exact string
            (update, 'raw', '8001'),
            (update, 'engineering', 1001),
            (update, 'signed_raw', '-1'),
            (update, 'unit', 'wrong unit'),
            (update, 'catalog', '0' * 64),
            (update, 'signal_id', 0),
            (update, 'key', 0),
            (update, 'source', 62),
            (update, 'timestamp_ns', None),
            (update, 'clock_id', 8),
            (update, 'quality', 1),
            (latest, 'status', 0),
        ]
        for index, field, value in mutations:
            with self.subTest(field=field, index=index):
                bad = copy.deepcopy(rows)
                bad[index][field] = value
                with self.assertRaises(AssertionError):
                    example.verify('\n'.join(json.dumps(row) for row in bad), BUILD)
        with self.subTest(case='missing-observation'):
            bad = rows[:update] + rows[update + 1:]
            with self.assertRaises(AssertionError):
                example.verify('\n'.join(json.dumps(row) for row in bad), BUILD)
        with self.subTest(case='missing-output'):
            with self.assertRaises(AssertionError):
                example.verify('', BUILD)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', required=True)
    args = parser.parse_args()
    BUILD = Path(args.build_dir).resolve()
    OUTPUT = (BUILD / 'output.jsonl').read_text()
    unittest.main(argv=['usage-output-contract'])

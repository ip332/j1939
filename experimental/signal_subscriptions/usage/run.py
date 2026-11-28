#!/usr/bin/env python3
"""Generate, compile and independently validate the synthetic usage example."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
API = HERE.parent
ROOT = API.parents[1]


def verify(output, build):
    rows = [json.loads(line) for line in output.splitlines()]
    manifests = [json.loads((build / ('guide_' + bank + '_keys.json')).read_text())
                 for bank in ['a', 'b']]
    bindings = [r for r in rows if r['type'] == 'binding']
    assert len(bindings) == 2
    for binding, manifest, bank in zip(bindings, manifests, ['a', 'b']):
        assert binding['catalog'] == manifest['catalog_sha256']
        assert binding['policy'] == json.loads((build / ('guide_' + bank + '_policy.json')).read_text())['sha256']
        assert (binding['version'], binding['layout'], binding['source_mode'],
                binding['source_namespace'], binding['mapping_hash']) == (2, [8, 8, 16], 0, '0', 'cbf29ce484222325')
    assert bindings[0]['catalog'] != bindings[1]['catalog']
    updates = [r for r in rows if r['type'] == 'update']
    tags = [0, 1, 2, 0, 1, 3, 4, 0, 1, 2, 0, 1, 2] + [0, 1, 2] * 3 + [0, 1]
    assert [r['tag'] for r in updates] == tags
    # Independent fixed expectations from the fixture bytes and DBC definition,
    # not a second use of j1939_signal_phys or subscription decoded outputs.
    expected = [('8000', None, 1000, 'rpm', 11, 65281, 'EngineA', 'Speed'),
                ('254', '-2', -41, 'deg C', 11, 65281, 'EngineA', 'Temperature'),
                ('125', None, 50, '%', 11, 65281, 'EngineA', 'Load'),
                ('8000', None, 2000, 'rpm', 62, 65281, 'EngineB', 'Speed'),
                ('50', None, 95, 'kPa', 11, 65282, 'Pressure', 'Pressure')]
    for i, row in enumerate(updates):
        bank = 0 if i < 7 else 1
        raw, signed, engineering, unit, source, pgn, message, signal = expected[row['tag']]
        if bank == 1 and row['tag'] == 0:
            engineering, unit = 2000, 'demo rpm'
        assert (row['raw'], row['signed_raw'], row['engineering'], row['unit'],
                row['source'], row['pgn'], row['domain'], row['quality']) == (raw, signed, engineering, unit, source, pgn, 1, 0)
        assert isinstance(row['raw'], str) and row['catalog'] == bindings[bank]['catalog']
        entry = manifests[bank]['signals'][row['signal_id']]
        assert (entry['message'], entry['signal']['name'], entry['signal']['unit']) == (message, signal, unit)
        assert row['key'] == (1 << 24) | (source << 16) | row['signal_id']
        absent = 10 <= i < 13
        assert (row['timestamp_ns'], row['clock_id']) == ((None, None) if absent else ('1000', 7))
    # Initial A and B speed events intentionally share their packed key and ID.
    assert (updates[0]['key'], updates[0]['signal_id']) == (updates[7]['key'], updates[7]['signal_id'])
    drained = [r for r in rows if r['type'] == 'drain']
    retained = updates[:21] + updates[22:]  # update21 was the deliberate drop-newest
    assert len(drained) == 23
    for i, (record, observation) in enumerate(zip(drained, retained)):
        for field in ['catalog', 'key', 'raw', 'engineering', 'unit']:
            assert record[field] == observation[field]
        assert record['generation'] == ('1' if i < 7 else '2')
    statuses = {r['case']: r['status'] for r in rows if r['type'] == 'status'}
    assert statuses == {'subscription-full': -3, 'denied-source': -10,
                        'missing-rule': -9, 'short-frame': -1, 'standard-frame': -2,
                        'third-switch': -4, 'queue-drop-newest': 1}
    latest = {r['case']: r for r in rows if r['type'] == 'latest'}
    expected_latest = {'wrong-catalog': -6, 'not-observed': 1, 'age-boundary': 0,
                       'stale': 2, 'zero-age': 0, 'clock-mismatch': 4,
                       'time-reversed': 5, 'no-timestamp': 3, 'unchecked': 0,
                       'unsubscribed-retained': 0, 'forgotten': 1}
    assert {k: v['status'] for k, v in latest.items()} == expected_latest
    for name, row in latest.items():
        if row['status']:
            assert all(field not in row for field in ['raw', 'engineering', 'unit'])
        else:
            assert (row['raw'], row['engineering'], row['unit']) == (
                ('125', 50, '%') if name == 'unsubscribed-retained' else ('8000', 2000, 'demo rpm'))
    done = rows[-1]
    assert done['type'] == 'done' and (done['callbacks'], done['drained'], done['dropped']) == (24, 23, 1)
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--build-dir', required=True)
    ap.add_argument('--compiler', help='same-checkout DBC compiler; skips full prerequisite suite')
    args = ap.parse_args()
    build = Path(args.build_dir).resolve()
    if build == ROOT or ROOT in build.parents:
        ap.error('keep build products outside the source tree')
    build.mkdir(parents=True, exist_ok=True)
    marker = build / 'validated.json'
    marker.unlink(missing_ok=True)
    cc = shlex.split(os.environ.get('CC', 'cc'))
    python = os.environ.get('MODEL_PYTHON', sys.executable)
    env = dict(os.environ, PYTHONPATH=str(build) + os.pathsep + os.environ.get('PYTHONPATH', ''),
               ASAN_OPTIONS='abort_on_error=1', UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
    commands = []

    def run(command):
        command = list(map(str, command))
        commands.append(command)
        (build / 'commands.json').write_text(json.dumps(commands, indent=2) + '\n')
        print(shlex.join(command), flush=True)
        return subprocess.run(command, cwd=ROOT, env=env, check=True, text=True,
                              stdout=subprocess.PIPE, stderr=None).stdout

    if args.compiler:
        compiler = Path(args.compiler).resolve()
    else:
        print(run([sys.executable, API / 'run_tests.py', '--build-dir', build / 'tools']), end='')
        compiler = build / 'tools/dbc_compiler'
    run(['protoc', '-I', ROOT / 'schema', '--python_out=' + str(build), ROOT / 'schema/dbc_model_v1.proto'])
    fixture = ROOT / 'tests/dbc/subscriptions_synthetic.dbc'
    modified = []
    for line in fixture.read_text().splitlines(keepends=True):
        if ' SG_ Speed ' in line and '(0.125,0)' in line:
            line = line.replace('(0.125,0) [0|16383.75] "rpm"', '(0.25,0) [0|32767.5] "demo rpm"')
        modified.append(line)
    assert ''.join(modified) != fixture.read_text()
    changed = build / 'b/subscriptions_synthetic.dbc'
    changed.parent.mkdir(exist_ok=True)
    changed.write_text(''.join(modified))
    generated = []
    for name, dbc in [('guide_a', fixture), ('guide_b', changed)]:
        run([compiler, '-in', dbc, '-name', name, '-c_path', build / (name + '.c'), '-c-metadata'])
        run([compiler, '-in', dbc, '-model_path', build / (name + '.textproto')])
        run([python, API / 'generate_keys.py', '--model', build / (name + '.textproto'),
             '--database', build / (name + '.c'), '--metadata-symbol', name + '_metadata',
             '--out-prefix', build / (name + '_keys'), '--catalog-name', name + '_keys', '--bits', '8,8,16'])
        run([python, API / 'generate_admission.py', '--catalog', build / (name + '_keys.json'),
             '--policy', ROOT / 'tests/dbc/subscription_admission.json', '--name', name,
             '--out-prefix', build / (name + '_policy')])
        generated += [build / (name + ext) for ext in ['.c', '_keys.c', '_policy.c']]
    executable = build / 'example'
    flags = ['-std=c11', '-O2', '-UNDEBUG', '-Wall', '-Wextra', '-Werror', '-pedantic',
             '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
             '-I' + str(ROOT / 'j1939_parser'), '-I' + str(API), '-I' + str(build)]
    runtime = [ROOT / 'j1939_parser/j1939_db.c',
               *[API / filename for filename in ['j1939_subscriptions.c', 'j1939_signal_keys.c',
                                                 'j1939_key_queue.c', 'j1939_latest.c']]]
    run(cc + flags + [HERE / 'example.c', *generated, *runtime, '-o', executable])
    output = run([executable])
    done = verify(output, build)
    (build / 'output.jsonl').write_text(output)
    print(run([sys.executable, HERE / 'test_output.py', '--build-dir', build]), end='')
    # Separate overflow regression; normal five-signal output stays unchanged.
    run([python, API / 'generate_admission.py', '--catalog', build / 'guide_a_keys.json',
         '--policy', HERE / 'nonfinite_policy.json', '--name', 'nonfinite',
         '--out-prefix', build / 'nonfinite_policy'])
    overflow = build / 'nonfinite_test'
    run(cc + flags + [HERE / 'nonfinite_test.c', *generated, build / 'nonfinite_policy.c',
                      *runtime, '-o', overflow])
    overflow_output = build / 'nonfinite.jsonl'
    overflow_output.write_text(run([overflow]))
    print(run([sys.executable, HERE / 'test_nonfinite.py', '--output', overflow_output]), end='')
    marker.write_text(json.dumps(done, indent=2) + '\n')
    print(output, end='')
    print('Usage example PASS: independent values, identity, mux, freshness, denial, BUSY, overflow and unsubscribe')


if __name__ == '__main__':
    main()

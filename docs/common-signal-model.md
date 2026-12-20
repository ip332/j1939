# Common Signal Model v1

A library is an offline, versioned Protobuf Text Format (PBTXT) file. The maintained examples under
`examples/signal_libraries` contain invented signals for testing. They do not
claim coverage of a standard. Definition keys are application identifiers,
independent of Quarry and of filenames. Publishers preserve keys between
releases or explicitly migrate callers. A manifest revision identifies a release.
The integer format version identifies the schema. V1 rejects unknown semantic
fields instead of guessing a conversion.

## Contract

The authoritative schema is [common_signal_model_v1.proto](../schema/common_signal_model_v1.proto)
in package `j1939.signal.v1`. Consumers may generate bindings in their own
language. Text format readers reject unknown fields. Changes to field names
or meanings require a new contract version.

| File | Protobuf type |
| --- | --- |
| `*.manifest.pbtxt` | `Manifest` |
| `*.pbtxt` source definitions | `Definitions` |
| `*.profile.pbtxt` | `ArxmlProfile` |
| `*.csm.pbtxt` | `Library` |
| `select` output | `Selection` |

* A Library has format `common-signal-model`, version 1, a manifest,
  definitions and a lowercase hex SHA-256 digest. Build normalizes decimal
  strings, sorts messages and signals by key, diagnostics by target and raw
  codes by unsigned value. Duplicate keys and codes are errors. Compute the
  digest over the deterministic binary protobuf with `sha256` cleared.
  PBTXT whitespace and comments are immaterial. This digest is specific to
  this schema and encoding. Check interoperability against the fixtures
  before publishing from another runtime. Obtain trusted releases separately.
* Manifest strings are library key, revision, protocol, source_revision,
  license, attribution and status (synthetic, unverified or verified). License
  information describes the input rights. Conversion does not grant permission
  to distribute anything. Keep proprietary definitions and artifacts private.
* Each message has a stable key, a route (bus, exact CAN id, extended flag and
  bytes from 1 through 8), an optional checked PGN, optional provenance and
  repeated signals. Keys use ASCII letters, digits, underscores and hyphens.
  A library set must have unique library names and physical bus/format/ID
  combinations. Use separate bus names for independent networks. The source
  address of an extended J1939 route is the low byte. Wildcard routing and
  reassembly are outside this version.
* Every signal supplies start, width (1–64), order and a conversion
  containing signed, scale, offset and unit. Bit zero is byte zero's LSB. Little-endian start denotes the LSB.
  Motorola start denotes the MSB and uses DBC sawtooth numbering. Scale,
  offset and optional minimum and maximum are decimal strings. Engineering
  value equals signed or unsigned raw value times scale plus offset. V1 supports
  up to 100 significant digits and adjusted exponents from -100 to 100.
* Optional spn and ddi are integers. Optional enums and quality are arrays
  of raw unsigned bit-pattern and label pairs. Quality labels are valid,
  unavailable, error or RESERVED. Absent quality remains unknown. A branch
  uses `when` with a sibling unsigned switch key and a raw value. Only
  distinct branches of the same switch may overlap. Provenance objects
  provide source-specific references without affecting decoding.
* Diagnostics map Message or Message.Signal to a blocking reason including
  the source location. Omit unusable entries from the usable definitions,
  retain the diagnostic and reject any error that cannot be isolated.
  Structural corruption, malformed usable definitions and conflicts invalidate
  the library. Strict DBC v1 export is unchanged.

## Reproduce

Run from the J1939 root with Python 3.10+, the Python `protobuf` package
(4.21 or newer) and a fresh output path. The generated Python bindings
are checked in for offline use. Regenerate after schema edits with
`protoc -I schema --python_out=signal_model schema/common_signal_model_v1.proto`
(generated with protoc 3.21.1).

```sh
p=examples/signal_libraries/engine
python3 -m signal_model build --manifest "$p.manifest.pbtxt" --definitions "$p.pbtxt" --out /tmp/engine.csm.pbtxt
cmp "$p.csm.pbtxt" /tmp/engine.csm.pbtxt
python3 -m signal_model validate examples/signal_libraries/*.csm.pbtxt
python3 -B -m unittest discover -s tests -p test_signal_model.py
```

The definitions input is an object containing messages and optional diagnostics.
For strict DBC v1 textproto use `--textproto FILE --proto schema/dbc_model_v1.proto`.
For raw DBC use `--dbc FILE --exporter PATH --proto schema/dbc_model_v1.proto`.
Both DBC input modes require protoc at build time. Use --bus to
identify the source network. An importer must resolve source semantics before
publishing. The same library supports independent application selections.

For experimental single-file AUTOSAR 4 input, pass `--arxml FILE --profile FILE`.
Supply a reviewed conversion for each absolute I-SIGNAL reference, for example

```protobuf
signals {
  ref: "/Demo/Temperature"
  conversion { signed: false scale: "1" offset: "-40" unit: "degC" }
}
```

This importer supports one unswapped PDU at bit zero and little-endian
signals. Unresolved references and missing or unused profile entries fail.
Rebuild earlier JSON artifacts from their sources with PBTXT manifests and
profiles. Previous digests and JSON-based consumers are incompatible.

## Select at consumption time

```sh
python3 -m signal_model select examples/signal_libraries/*.csm.pbtxt \
  --select engine:EngineData.RPM --select implement:Implement.Rate
```

Repeat `--select` with `library:*`, `library:Message` or
`library:Message.Signal`. Omit the library for an unambiguous message.
The returned PBTXT Selection lists requested outputs separately from required
switches. It retains the source release digest and never rewrites the library.
A blocked definition stops requests for itself or its dependents. An unrelated
scoped diagnostic does not block a narrower valid request. No source importer
runs during selection. Validate the complete library set before selection.

# Experimental UTF-8 descriptions and source admission

Prototype on subscription-web-demo `7d8c9ad`. Not a stable API/ABI or approval to
merge. No BRF changes, runtime DBC parser, heap allocation or transport/RTOS hooks.

## Text boundary

The strict host parser formerly rejected every byte >=127 before recognizing a
field. This rejected well-formed UTF-8 descriptions along with malformed bytes.
The prototype accepts Unicode scalar UTF-8 inside quoted descriptive fields that
the strict grammar already supports: signal units, inline VAL_ labels and VERSION.
It rejects isolated continuation bytes, invalid starts, truncation, overlong forms,
surrogates and values above U+10FFFF. It does not transcode legacy Latin-1/CP1252,
strip a BOM, normalize Unicode, substitute replacement characters or drop bytes.

Logical source basenames, identifiers, nodes, syntax and numeric tokens remain
ASCII. Existing C0/DEL restrictions remain (the previously permitted tab stays
permitted). Forbidden-byte diagnostics name the byte and whether it occurred
inside quoted descriptive text or outside it. CR/LF delimit records; they are not
permitted embedded descriptive text bytes. Valid UTF-8 does not make unsupported constructs such as CM_, extended
muxing or floating raw signals supported. Quoted DBC backslash escapes/embedded
ASCII quotes remain explicitly unsupported by the existing grammar; ambiguous
escape conventions need a separate decision. UTF-8 curly quotation characters
are ordinary descriptive characters, not syntax.

Host textproto uses fixed three-digit octal byte escapes, already implemented by
the exporter. Generated C uses numeric byte arrays; a non-ASCII pool is unsigned
and exposed through a const char view. This avoids source/execution-character-set
assumptions and signed-char overflow diagnostics. No C hex-escape digit absorption
is possible. ASCII-only output is unchanged byte-for-byte in the compatibility
probe. j1939_db.h and j1939_db_metadata.h layouts/versions do not change. Strings
remain immutable, borrowed for database lifetime; empty units stay a non-NULL empty
string and unavailable metadata stays NULL. Runtime consumers receive UTF-8 bytes,
not converted engineering-unit identifiers.

Fingerprints retain exact source bytes and interpretation strings. NFC and NFD,
U+00B5 and U+03BC, and other visually similar strings remain distinct. No Unicode
normalization or unit equivalence is implied. Existing ASCII identities remain
unchanged. This is an accepted-input expansion of host model-v1; protobuf string
consumers already represent UTF-8. C++/Go can keep byte strings; Python must decode
strict UTF-8 without implicit normalization. All future APIs must share that rule.

## Definition routing versus application admission

The database selects specific SA rows before generic rows. Equivalent DBC binary
layouts may collapse to generic rows; the DBC SA in a declaration does not always
mean an allowlist. A reviewed application rule such as "this supplemental layout
may only be used from its declared sources" is additional policy. No SPN is assumed
unique. Admission does not replace layout/source resolution or resolve conflicting
DBC interpretations.

The immutable profile is generated from a generated catalog manifest plus explicit
application JSON by generate_admission.py. It contains disjoint PGN/domain rules
and 256-bit physical-SA allowlists. Profile names are canonical lowercase snake_case,
at most24 characters, keeping guards/public symbols within63 significant characters. Domain null means wildcard, sources "any" means
all256 values; no valid domain or source is reserved. An empty source array means
explicit deny-all. Overlapping rules (including a wildcard and exact domain for one
PGN) reject rather than implement hidden precedence. PDU1 PGNs omit destination.

Use j1939_keys_init_with_admission with a caller-pinned catalog and policy digest.
A missing profile rejects initialization. Mismatched identities, malformed domains,
noncanonical PGNs, hash mismatches and overlapping rules reject transactionally,
without clearing existing context/slots. Legacy j1939_keys_init remains explicitly
unrestricted; existing applications do not silently acquire a new policy.

Every j1939_keys_process call on an admitted context checks physical domain/PGN/SA
before logical-ECU mapping or any subscription callback. After basic argument and
reentrancy checks, a version-2 context whose borrowed policy pointer is NULL returns
J1939_KEY_ADMISSION_MISSING before mapping, frame routing or context mutation. It
does not fall back to the version-1 allow-all behavior. Restoring the immutable
policy pointer restores normal admission; this check is not a supported live-policy
setter or a general guard against mutation of the policy bitmap. Missing rules return
J1939_KEY_ADMISSION_MISSING; denied sources return J1939_KEY_ADMISSION_DENIED.
These are **per-frame**, even if no subscription would match; the output count and
subscription/queue/latest storage remain untouched. Wildcard subscriptions cannot
bypass admission. Registrations need not be refused merely because a filter includes
a denied source; processing reports the policy result. Metadata-only key decoding
is not an observation and does not enforce an SA allowlist.

Logical ECU IDs remain application identities, not wider CAN addresses. Admission
uses the actual8-bit address, then the existing explicit domain/address mapping
produces a logical ID. An allowed but unmapped source returns MAPPING_MISSING.
Address moves require updated mapping and, where necessary, an updated allowlist;
no NAME tracking/discovery is implemented. A wildcard logical subscription still
cannot bypass physical admission.

## Identity, ownership and compatibility

Admitted contexts use experimental identity version2 and add admission_sha256;
legacy contexts remain version1 with zero admission digest. Catalog format/version1
is unchanged. Combined identity covers catalog, key layout, source mode/namespace,
logical mapping checksum and policy fingerprint. Queue metadata and latest stores
retain/check that identity through their existing mechanisms; records stay40 bytes.
The profile uses the same trusted-generated-data pattern as the catalog: a host SHA256
fingerprint plus runtime canonical numeric checksum and caller-pinned digest. This
checks accidental consistency, not authentication or malicious rewriting of rules,
checksums and identities. Do not treat a standalone editable hash as authentication.

The native key context and identity structures grow; all experimental runtime,
queue/latest and consumer translation units must be rebuilt together. No binary
ABI compatibility is claimed. Existing function calls/ASCII generated databases
continue to work in tested source builds. Old dashboard bindings omit the policy
fingerprint; they must not be reused as a complete admitted-context wire envelope.
The supplied text_admission_example.c emits an explicitly experimental binding
including both digests, layout, source mode/namespace and mapping checksum. It is a
host JSON sketch, not an update to the web protocol or four language APIs.

Profiles, catalog, mappings and slot arrays must outlive the context and all users
of its metadata. They must remain immutable. There is no live policy setter.
Prepare a new context/profile and retain old context/profile until its old queue
bank drains. The existing double-buffer lifetimes/synchronization rules apply;
no new locks, threads, asynchronous leases or concurrency guarantee are added.
Caller serialization at frame boundaries is required. Low-level calls using the
legacy initializer deliberately remain a bypass; admission is an explicit API
configuration boundary, not a security barrier against application code.

## Cost and validation

One constant profile plus one fixed bitmap per rule, and a pointer/digest in each
context; no per-signal descriptors or policy copies per observation. Processing is
O(rule count) before the existing two subscription scans. Initialization hashes
rules and checks overlaps in O(rule count squared). Context/identity snapshots grow;
slot arrays and compact records do not. Object sizes and host sizeof measurements
are reported separately from linked target ROM, stack high-water or target timing.

Run the existing runner with matching CC/CXX and MODEL_PYTHON; it now invokes the
synthetic text/admission checks as a permanent gate:

```sh
MODEL_PYTHON=/path/to/protobuf-python CC=clang CXX=clang++ \
  python3 experimental/signal_subscriptions/run_tests.py --build-dir /tmp/subscriptions-clang
MODEL_PYTHON=/path/to/protobuf-python CC=gcc CXX=g++ \
  python3 experimental/signal_subscriptions/run_tests.py --build-dir /tmp/subscriptions-gcc
```

The gate compiles optimized fail-fast ASan/UBSan C tests, signed/unsigned-char UTF-8
metadata, generated C compiled as C++14, malformed encoding/escape and no-partial-
output checks, normalization-sensitive fingerprints, deterministic profiles,
missing/overlapping/denied policies, multiple domains, wildcards, PDU1, generic and
specific rows, logical maps, queue/latest identity and legacy compatibility. A
permanent regression clears a version-2 policy after wildcard and denied-source
registrations, checks unchanged context/slots/queue/latest/count in physical and
logical modes, and verifies normal denial after restoration. Diagnostic checks
verify rejection leaves model, C, header and PGN output sentinels unchanged. It
builds/runs text_admission_example from a synthetic UTF-8 catalog/profile and checks
its actual JSON strings, raw decimal strings and admission binding. It requires
no private inputs. Private capture replay remains optional external evidence.

## Unresolved joint-database interpretation conflicts

Allowing valid text can expose a later, independent C metadata rejection: binary
layouts that collapse together may carry distinct unit or exact decimal text.
The prototype preserves this rejection. Diagnostics identify both original
source/line/BO identities and signal names, followed by every differing unit or
exact numeric text pair. Non-ASCII bytes are spelled as two-digit hexadecimal
escapes in the diagnostic so visually identical NFC/NFD text remains distinguishable;
stored metadata is never escaped, normalized or changed by this diagnostic. The synthetic NFC/NFD
conflict test demonstrates it does not publish a misleading collapsed database.
A focused follow-up should compare full interpretation when clustering metadata
rows and decide whether to emit separate SA rows or independent databases/catalogs.
Generic/default/source applicability and definition-to-decode-row identity must be
reviewed together; do not choose an interpretation or normalize units implicitly.
Private investigation may exclude an entire conflicting PGN group explicitly,
never claim its remaining signals form a complete schema.


## Generated admission namespace (experimental compatibility change)

Canonical lowercase snake_case profile names (at most 24 characters) remain
accepted. The object is `j1939_admission_<name>_policy`; its fingerprint macro is
`j1939_admission_<name>_POLICY_SHA256` and its header guard is
`j1939_generated_admission_profile_<name>_H`. Mixed-case macro/guard spellings are
intentional: catalog macros (including signal constants) and guards are entirely
uppercase, while catalog objects are lowercase and end `_catalog`. Policy objects
end `_policy`, and policy macros/guards mix lowercase prefixes with uppercase
suffixes. These sets cannot coincide for accepted names. Separate policy names
map injectively; file-local `rules` arrays do not have public linkage. Header
basenames/output paths remain caller-selected and must not overwrite one another.

This replaces the earlier experimental policy object, SHA macro and guard names;
regenerate policy sources and update callers. No compatibility aliases are emitted
because aliases would recreate the collision. Catalog names/IDs, manifest bytes,
policy fingerprints, runtime structs and ABI are unchanged. The permanent gate
includes the reported catalog `j1939_admission` plus profile `catalog`, and names
that resemble the new guard, macro and object prefixes, in one linked consumer.

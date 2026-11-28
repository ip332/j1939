# From a synthetic DBC to individual signal updates

This guide describes the **current uncommitted experiment based on 7d8c9ad**,
including UTF-8 metadata and source admission. It is not a stable C API/ABI or a
transport specification. Use this whole source snapshot; the base commit alone
has neither the admitted initializer nor the current policy names. No private
DBC/capture or Quarry checkout is needed.

The complete [C example](usage/example.c) uses five generated signal IDs, one
callback, two bounded queue banks and two latest stores. [run.py](usage/run.py)
generates its artifacts, compiles it and checks independent expected values and
error paths. Assertions are intentionally enabled in this executable test/tutorial;
production applications should handle failures according to their own policy rather
than aborting. Do not compile the example with disabled assertions.

## Run the complete example

Host prerequisites: C11 compiler, C++14 compiler, Python 3.8+, `protoc`, Python
`google.protobuf` in `MODEL_PYTHON`, and working ASan/UBSan runtimes. The current
`Path.unlink(missing_ok=True)` requires Python 3.8+. Use a Python protobuf version
compatible with your installed protoc. No Python HTTP dependencies, npm packages,
Quarry runtime or RTOS are needed. Node.js 18+ is only needed for the web checks.
Generation compiles and executes trusted generated C: it is a host tool, not a
sandbox for arbitrary C input.

From this prototype's repository root, these are the tested macOS compiler
selections (Apple's `gcc` alias is not GCC):

```sh
export MODEL_PYTHON=/tmp/j1939-protobuf-venv/bin/python
CC=/usr/bin/clang CXX=/usr/bin/clang++ python3 \
  experimental/signal_subscriptions/usage/run.py --build-dir /tmp/j1939-guide-clang
CC=/usr/local/bin/gcc-16 CXX=/usr/local/bin/g++-16 python3 \
  experimental/signal_subscriptions/usage/run.py --build-dir /tmp/j1939-guide-gcc
```

Set `MODEL_PYTHON` to your own protobuf interpreter if that local venv is absent;
select your GCC/Clang paths on another machine. The driver defaults to running the
existing full prototype suite first, building `tools/dbc_compiler` from this
checkout. It then generates and tests the usage example. Build directories must be
outside the source tree. No root privileges or network access are required.

Successful output ends with `Usage example PASS`. `output.jsonl` contains 24
callback updates and 23 drained events: one deliberately dropped event is counted.
`validated.json` is written only after the independent output checks succeed;
it is removed before each attempt. Intermediate build outputs may remain after a
failure and are not success evidence. Exact subprocess commands are recorded in
`commands.json`. The permanent output test also rejects missing observations and
corrupted identities, keys, raw integers, units, timestamps, quality and freshness
statuses. A separate overflow regression parses all nine lines in `nonfinite.jsonl`, covering
callback, drain and latest output for raw0/1 (finite) and raw2 (non-finite), using
the existing synthetic Overflow.Value definition and a separate test admission
policy. All three paths emit JSON `null` for non-finite engineering values and
keep exact raw strings. Here `null` describes the engineering conversion, not a
missing observation or inferred signal health; a latest read still succeeds for
that accepted raw observation. This does not change the normal five-signal output.
The command exits after replay; there is no server to stop.

For a quicker repeat using the already built compiler **from the same snapshot**:

```sh
CC=/usr/bin/clang CXX=/usr/bin/clang++ python3 \
  experimental/signal_subscriptions/usage/run.py --build-dir /tmp/j1939-guide-clang \
  --compiler /tmp/j1939-guide-clang/tools/dbc_compiler
```

## What gets generated

The input is [subscriptions_synthetic.dbc](../../tests/dbc/subscriptions_synthetic.dbc).
All definitions are synthetic. The application policy is
`tests/dbc/subscription_admission.json`; it is an explicit application decision,
not a source restriction inferred from a generic DBC message.

The runner creates A from that file and a second immutable input B under
`b/subscriptions_synthetic.dbc`. B changes the two generic speed definitions from
factor 0.125/rpm/range 0..16383.75 to 0.25/"demo rpm"/range 0..32767.5; all other
lines remain unchanged. Both logical source basenames stay the same so the same
original definitions receive the same IDs. The different interpretation changes
the catalog fingerprint. The source-specific EngineB retains 0.25/rpm.

Here are the exact individual generation commands for A after the driver builds
the compiler (run from the repository root):

```sh
B=/tmp/j1939-guide-clang
S=experimental/signal_subscriptions
export PYTHONPATH="$B${PYTHONPATH:+:$PYTHONPATH}"
"$B/tools/dbc_compiler" -in tests/dbc/subscriptions_synthetic.dbc \
  -name guide_a -c_path "$B/guide_a.c" -c-metadata
"$B/tools/dbc_compiler" -in tests/dbc/subscriptions_synthetic.dbc \
  -model_path "$B/guide_a.textproto"
protoc -I schema --python_out="$B" schema/dbc_model_v1.proto
CC=/usr/bin/clang "$MODEL_PYTHON" "$S/generate_keys.py" \
  --model "$B/guide_a.textproto" --database "$B/guide_a.c" \
  --metadata-symbol guide_a_metadata --catalog-name guide_a_keys \
  --bits 8,8,16 --out-prefix "$B/guide_a_keys"
"$MODEL_PYTHON" "$S/generate_admission.py" --catalog "$B/guide_a_keys.json" \
  --policy tests/dbc/subscription_admission.json --name guide_a \
  --out-prefix "$B/guide_a_policy"
```

There is no second DBC parser in the catalog generator. It consumes the strict
model plus a host probe of the actual generated C metadata. `.c/.h` files link on
the device; `.textproto/.json` are host/exchanged metadata, not runtime DBC inputs.
Both banks' explicit generation and final link command are in `commands.json`.
After the driver generated A and B, the final link/run can also be repeated:

```sh
/usr/bin/clang -std=c11 -O2 -UNDEBUG -Wall -Wextra -Werror -pedantic \
  -fsanitize=address,undefined -fno-omit-frame-pointer \
  -Ij1939_parser -I"$S" -I"$B" "$S/usage/example.c" \
  "$B/guide_a.c" "$B/guide_a_keys.c" "$B/guide_a_policy.c" \
  "$B/guide_b.c" "$B/guide_b_keys.c" "$B/guide_b_policy.c" \
  j1939_parser/j1939_db.c "$S/j1939_subscriptions.c" "$S/j1939_signal_keys.c" \
  "$S/j1939_key_queue.c" "$S/j1939_latest.c" -o "$B/example"
ASAN_OPTIONS=abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1 \
  "$B/example"
```

### Text, identifiers and generated names

Quoted signal units, inline `VAL_` labels and `VERSION` accept validated scalar
UTF-8, retained byte-for-byte without normalization or transcoding. Empty units
are known empty strings (`""`); an unavailable unit pointer is NULL. Neither
case defines timestamp presence or signal quality. ASCII syntax,
numeric tokens, DBC identifiers, nodes and logical source basenames stay ASCII.
Malformed UTF-8, forbidden C0 controls/DEL except tab, leading BOM, quoted CR/LF,
DBC backslash escapes and embedded ASCII quotes reject. Unsupported declarations
remain unsupported even when their descriptions are valid UTF-8. See
[the strict model](../../docs/dbc-model-v1.md),
[C metadata](../../docs/dbc-c-metadata.md) and [text/admission](TEXT-ADMISSION.md).

Catalog/profile names are canonical lowercase snake_case: neither `Foo`, `foo-bar`
nor `foo__bar` is accepted. Profiles are at most 24 characters. Catalogs reserve
an `id` component and `sub`/`sub_generated`, and reject public identifiers longer
than 63 characters; signal-name sanitation collisions also reject. DBC names
remain case-sensitive. The current example emits:

| Purpose | Actual public name |
| --- | --- |
| Catalog object | `guide_a_keys_catalog` |
| Catalog fingerprint initializer | `GUIDE_A_KEYS_CATALOG_SHA256` |
| Layout initializer | `GUIDE_A_KEYS_LAYOUT` |
| Speed definition ID | `GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_SPEED` |
| Admission object | `j1939_admission_guide_a_policy` |
| Admission fingerprint initializer | `j1939_admission_guide_a_POLICY_SHA256` |
| Admission header guard | `j1939_generated_admission_profile_guide_a_H` |

The mixed-case policy namespace is intentional and disjoint from uppercase catalog
macros/guards and lowercase `_catalog` objects. Earlier experimental policy names
are incompatible: regenerate and update callers; there are no colliding aliases.
Generated output paths/header basenames must also be distinct.

IDs are dense zero-based original-definition indices sorted by logical source,
original DBC ID, message and signal. Aliases have distinct IDs. SPN may be absent,
zero or repeated and is not a globally unique subscription ID. Adding/removing or
renaming definitions can renumber IDs. The same key/ID can mean a different unit or
scale in another catalog. Persist/exchange keys only with the full binding:
catalog SHA, admitted version2, layout, admission SHA, source mode/namespace and
mapping fingerprint; keep the matching manifest. Check the expected binding before
lookup. The example uses `&context.identity` for locally selected IDs; for an
external key, first validate its incoming binding against the active context.
Substituting the local identity without checking the incoming envelope would not
validate that external key. The runtime does not load JSON or recover the intended
layout from its SHA: pass the generated layout and retain the full binding. This is accidental-consistency checking, **not authentication** against a
party able to rewrite data and hashes. The example prints both binding envelopes.

## Caller-owned initialization and one callback

Read `bank_t`, `init()` and `receive()` in the complete C file. Per bank it owns:

- A `j1939_key_context_t`, five base slots and five packed-filter slots. Capacity
  counts registrations, including duplicates, rather than distinct PGNs.
- A metadata binding snapshot and an eight-record `j1939_key_queue_t` FIFO.
  Size it for updates between drains; one frame can deliver several registrations.
- A `j1939_latest_t` and five latest slots. Capacity counts unique packed keys
  actually observed: a source wildcard may require several slots for one signal.

For 100 subscriptions across 30 PGNs, extend the ID/filter table and supply 100
base/key slots per context; the callback stays the same. Latest capacity must
cover the expected distinct domain/source/signal tuples. Choose queue capacity
from the maximum undrained update burst, not simply the number of PGNs. This
five-signal tutorial does not measure that larger workload.

`j1939_keys_init_with_admission()` binds the generated catalog and policy with
caller-pinned digests. The example uses 8/8/16 bits, physical source-address mode,
namespace zero and no logical mapping. Domain1 is supplied by the application;
it is not extracted from CAN. Other positive field widths summing to32 are
supported through generation and checked packing helpers; do not truncate inputs.

`j1939_keys_init()` is the retained **unrestricted version1 initializer**. It does
not enforce this application allowlist. Use the admitted initializer when source
admission is required; subscription wildcards are not a replacement. A live
version2 context missing its policy returns `J1939_KEY_ADMISSION_MISSING` before
mapping, callback or storage mutation; a policy pointer must never be dangling.

All catalogs, databases, strings, policy bitmaps, mapping arrays, contexts, slots
and callback-user state are borrowed and must outlive their use. Generated data
are immutable. Keep borrowed object addresses stable; do not copy/move live
contexts or queue banks to new addresses. Do not edit a live policy or assume per-frame rehashing detects
edits. Exact callback update pointers are valid only synchronously during delivery:
queue/latest puts reject saved or copied updates. Store raw data rather than
retaining that pointer. Borrowed unit/descriptor strings live until their catalog
is retired, not merely until the next callback.

There are no internal locks. Externally serialize frame processing, registration,
unsubscribe, getters, reset, switching and draining. Callbacks run before process
returns, in ascending slot order; same-context API reentry generally returns BUSY.
Do not switch/reinitialize from a callback or use longjmp out of one. The consumer
callback must finish copying/interpreting before returning; it cannot hold a bank
lease asynchronously. No background thread or interrupt-safe concurrency is implied.

## Select definitions, then feed frames

The example registers a table of generated IDs with one `receive()` callback:

| Tag | Definition | Routing/filter | Expected first value |
| --- | --- | --- | --- |
| 0 | EngineA.Speed | domain1, any admitted/routed source | 8000 raw → 1000 rpm |
| 1 | EngineA.Temperature | same | raw254, signed−2 → −41 deg C |
| 2 | EngineA.Load | same, mux branch1 only | raw125 → 50% |
| 3 | EngineB.Speed | domain1, exact SA62 | raw8000 → 2000 rpm |
| 4 | Pressure.Pressure | domain1, any admitted/routed source | Motorola raw50 → 95 kPa |

`j1939_key_filter_t {1,0,0,1}` means exact domain1 and source wildcard. `{1,62,0,0}`
means exact domain1/SA62; `{0,0,1,1}` wildcards both. Flags are explicit; zero and
maximum field values remain ordinary values, and unused wildcard fields must be0.
Definition applicability still runs: the generic/default EngineA can service an
admitted source when no source-specific interpretation wins. At SA62 EngineB wins;
EngineA subscriptions do not receive EngineB data. EngineAlias is a separate,
unselected original definition. Policy admits only SA11/62 for this PGN/domain;
SA12 denies even with a wildcard registration. Pressure's policy uses all physical
sources, independently of its DBC definition. Changing this allowlist is an app
configuration change and changes admitted identity.

Load's `m1` only emits when Mode=1. Mode=0 emits Speed/Temperature but no Load
update; its latest slot is not automatically erased. A latest observation is a
historical accepted observation, not proof that the branch is currently active.
Applications needing current-branch UI state should also subscribe to Mode and
apply that policy or explicitly forget the previous value.

Frames are actual 29-bit CAN IDs, **without** DBC bit31 or SocketCAN flags. Set
`extended=1` and supply at least `size` immutable payload bytes for the call.
Example bytes `40 1f fe 01 7d ff 00 00` at ID `0x18ff010b` yield the first three
readings. `0x18ff013e` routes the same bytes to SA62/EngineB. `00 32 00 00 00 00 00 00`
at `0x18ff020b` yields Pressure=95. The example calls
`j1939_key_pair_process()`; without a pair, use `j1939_keys_process()` directly.

Timestamps are caller-supplied `{1000,7}` = nanoseconds1000 on caller-defined
clock7. These are synthetic test numbers, not UTC, CAN bus time or receipt time.
A NULL timestamp is genuinely absent; timestamp zero is valid. Clock IDs/epochs
must be assigned consistently by the application.

Every update has the packed key, raw uint64 bits, signed interpretation when
`is_signed`, engineering `double`, unit, timestamp presence and quality Unknown.
Conversion is raw/signed integer × scale + offset, not health validation. Enum
labels, including reserved labels, do not establish unavailable/error semantics.
Raw/signed decimal strings remain exact across JSON/JavaScript; 64-bit raw must
not be passed as an allegedly exact JavaScript Number. Binary64 cannot represent
every integer above 2^53 exactly; inspect `engineering_finite` for overflow and use
exact raw plus preserved decimal metadata when greater precision is needed.

## Latest reads and freshness

The `latest()` helper in the complete example calls the real
`j1939_latest_get_with_policy()` using signal ID, domain and source. No per-signal
`get_XYZ()` wrappers are emitted by the current generator; those are a possible
future convenience, not a required handwritten callback for every signal.

Freshness is optional, caller-chosen **read-time validation**. The example stores
timestamp1000, then supplies `now={1005,7}, max_age_ns=5`: the inclusive age boundary
passes. Now1006 is stale. Max age0 only passes at the same timestamp. These are
checked after identity and stored-data checks and never erase a slot.

| Result | Application action |
| --- | --- |
| 0 | Use the returned value, subject to app health policy |
| `J1939_LATEST_NO_VALUE` (1) | No observation retained; show unavailable |
| `J1939_LATEST_STALE` (2) | Hide/mark value; output was not replaced |
| `J1939_LATEST_NO_TIMESTAMP` (3) | Cannot apply requested age policy |
| `J1939_LATEST_CLOCK_MISMATCH` (4) | Supply the right clock or show unavailable |
| `J1939_LATEST_TIME_REVERSED` (5) | Now precedes observation; resolve clock context |
| `J1939_KEY_MISMATCH` (−6) | Wrong catalog/layout/binding/store; do not interpret |
| `J1939_SUB_BUSY` (−4) | Retry outside callback/serialized operation |

Failures leave the output unchanged: never display its old fields as the failed
read's result. Reversed time detects now before the observation, not every rewind
since a previous getter. No unsigned timestamp+age sum is used. NULL freshness
selects unchecked time (as does `j1939_latest_get()`), while all identity checks
still run. An old A queue can drain with A metadata; an A latest store cannot be
queried with active B's context. Unsubscribing stops future delivery but retains
latest observations; use `j1939_latest_forget()` or reset deliberately.

## Double-buffered handoff and errors

Both banks are initialized before `j1939_key_pair_init()`. A produces seven queued
records. `j1939_key_pair_switch()` makes B active while A remains intact. B produces
three. A third switch returns BUSY because A still drains. Partial drain consumes
two A records; the next drain finishes five A records before three B records.
Each consume resolves its record through **that queue's** generation and binding,
not the active catalog. Thus the reused speed key is1000 rpm in A and2000 demo rpm
in B, including after switching. Generation numbers are not globally unique IDs.

Before preparing an inactive bank for another catalog, call
`j1939_key_pair_reusable()` and wait for success. Retire every borrowed reference,
then initialize/rebind its context and immutable metadata snapshot, use
`j1939_key_queue_replace()` (not queue_init) to preserve/advance the live generation,
and reset its latest store with `j1939_latest_reset()`. Re-register its subscriptions
before switching. Never overwrite the draining context/catalog. At generation
exhaustion an explicit ID_LIMIT error requires an application-controlled new
incarnation after all old borrows/tokens are retired. Fresh initialization cannot
detect stale tokens copied from a previous object incarnation. Two banks do not
permit arbitrarily many concurrent catalogs or unbounded consumer leases.

The executable also handles these actual outcomes:

- Denied SA returns ADMISSION_DENIED(−10), unmatched domain/PGN rule returns
  ADMISSION_MISSING(−9); these precede logical mapping and callbacks. A NULL-policy
  v2 context also returns MISSING after argument/reentrancy checks. Legacy v1 does
  not perform admission. Basic NULL context/catalog/frame checks and BUSY precede missing-policy
  detection; other domain/frame validation follows that guard. With intact policy,
  invalid/unsupported frame classification precedes admission.
- A matched seven-byte Engine frame returns INVALID(−1) with no partial callbacks.
  Standard CAN in this packed J1939 wrapper returns UNSUPPORTED(−2), even though
  the base DBC decoder can describe standard frames. Process count is written only
  on success; do not inspect a previous count as a result on failure. Not every
  failure promises byte-identical internal context state.
- A sixth registration exceeds the five slots and returns FULL(−3). The return
  token remains unchanged. Queue FULL is instead reported **inside the callback**:
  process still succeeds and counts delivery to the callback, not durable storage.
- Three frames deliver nine updates to B's empty eight-record queue. The last is
  dropped-newest, the drop counter rises to1, and latest retention proceeds
  independently. `receive()` checks unexpected callback storage failures separately.
  Latest FULL has no eviction: provision enough distinct-key slots or handle it.
- The pair's draining callback has no return-status channel. Copy/interpret within
  it; if a downstream sink fails after pop, application retry/persistence is needed.

Unknown/unmatched signals and inactive mux branches produce no update. There is
no automatic rate limit, change filter, timeout, retry queue or lossless guarantee.

## Browser and Quarry boundaries

The existing [web lab](web/README.md) is a separate executable example. Its host
producer replays synthetic frames into C subscriptions, two queues and latest
stores, serializes events with matching catalog identity while both banks live,
then exits. Python's loopback HTTP bridge buffers those JSON events and matching
manifest copies in host memory and sends a finite SSE replay. It does not read
this tutorial's JSONL protocol or keep native C pointers alive. The browser resolves
each event using its original catalog, keeps archived A rows separate from B,
shows stale active values unavailable, and displays BUSY/drop diagnostics.

**The existing web producer uses unrestricted version1 `j1939_keys_init()`**;
it does not demonstrate this guide's new source admission. A live application
would put the admitted context before its host adapter and forward the full v2
binding, policy identity and event association. That integration is not implemented
by running the existing web lab and should not be inferred from its display.

To validate the existing bridge or run it, using the same-checkout compiler:

```sh
CC=/usr/bin/clang CXX=/usr/bin/clang++ python3 \
  experimental/signal_subscriptions/web/run.py --build-dir /tmp/j1939-guide-web-clang \
  --compiler /tmp/j1939-guide-clang/tools/dbc_compiler --test
CC=/usr/local/bin/gcc-16 CXX=/usr/local/bin/g++-16 python3 \
  experimental/signal_subscriptions/web/run.py --build-dir /tmp/j1939-guide-web-gcc \
  --compiler /tmp/j1939-guide-gcc/tools/dbc_compiler --test
CC=/usr/bin/clang CXX=/usr/bin/clang++ python3 \
  experimental/signal_subscriptions/web/run.py --build-dir /tmp/j1939-guide-web-clang \
  --compiler /tmp/j1939-guide-clang/tools/dbc_compiler --port 8765
```

Open http://127.0.0.1:8765/ and click Replay. Watch archived A values survive catalog
handoff, active B values change, and the simulated clock make active values stale.
Replay cancels its previous request/stream; there is no automatic reconnect that
silently replays duplicates. Ctrl-C stops the server; close the tab to stop its
stream. The bridge is finite buffered host replay, not live CAN ingress, a secure
network service, concurrent C queue or production gateway. Browser/HTTP/Python,
protobuf, code generation and host JSON/stdio can allocate. The C decoder,
subscription, queue and latest path requires neither heap nor networking nor RTOS.

The separate `examples/quarry_observed` pipeline could consume verified raw signal
observations plus the matching mapping/catalog metadata in a host adapter, use
Quarry-generated record code and emit BRF. That adapter must choose timestamp,
quality, record boundaries and configuration identity explicitly. **This subscription
example and web demo do not currently write BRF.** No BRF/runtime change, batching
requirement or runtime DBC parser is introduced here.

## Limitations and practical API gaps

- Generation is experimental source-tree tooling, not an installed SDK. There is
  no stable signal numbering, subscription ABI or cross-language implementation.
- Multiple immutable objects and paired base/key registration arrays must be
  provisioned and wired manually. Queue-to-engineering conversion requires explicit
  descriptor/row lookup; the example shows it, rather than inventing a helper.
- Admission uses physical SA before logical mapping. Logical ECU mode additionally
  needs a sorted immutable (domain,address) map, nonzero source namespace and
  explicit handling of missing/ambiguous mappings. No J1939 NAME/address-claim
  tracking is implemented. A logical 10-bit field is not a10-bit CAN source address.
- Metadata generation rejects conflicting interpretations when decode rows would
  collapse: do not normalize text or choose one definition silently. A first B
  draft changing only scale/unit collided with EngineB's equal decode shape and
  different unit and was rejected. The final B follows the existing web fixture's
  intentional scale/unit/range change to retain separate supported rows; that is
  a synthetic test design, not a general conflict workaround for real DBCs.
- Simple mux and classic single-frame J1939 are demonstrated. Floating wire values,
  extended/nested mux, CAN FD, transport reassembly and unsupported strict-model
  constructs are not added by the guide. See the strict-model supported subset.
- Units and values carry no inferred sensor health/NA policy. Freshness and quality
  remain application choices. Latest does not know that a mux branch became inactive.
- Policy/catalog/mapping lifetimes and external synchronization remain application
  obligations. Digests do not authenticate data or protect against application edits.
- Validation is host GCC/Clang and synthetic data only; no target, RTOS, CAN hardware,
  target timing, manual browser execution or private-capture validation is claimed.
  The printed storage total is host `sizeof(two banks + pair)`, excluding stack
  temporaries, generated ROM, stdio, Python/browser allocations and linker placement.
- The separate seven legacy C++ UBSan findings remain open. No wider sanitizer-clean
  claim is implied. Multi-file generator writes can partially complete on OS I/O
  failure after validation; build into a disposable directory and require success.

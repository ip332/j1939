"""Common Signal Model v1. Runtime loading needs only the Python standard library."""

from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

FORMAT = "common-signal-model"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate key {key}")
        result[key] = value
    return result


def read(path):
    def reject(value):
        raise ValueError(f"expected exact decimal string, got {value}")
    return json.loads(Path(path).read_text(encoding="utf8"), object_pairs_hook=unique,
                      parse_float=reject, parse_constant=reject)


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("ascii")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def key(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value),
            f"invalid stable key {value!r}")
    return value


def check_fields(obj, required, optional, location):
    required = set(required.split())
    require(isinstance(obj, dict), f"{location}: object required")
    missing = required - obj.keys()
    extra = obj.keys() - required - set(optional.split())
    require(not missing and not extra,
            f"{location}: missing {sorted(missing)}, unsupported {sorted(extra)}")


def integer(n, limit, location):
    require(type(n) is int and 0 <= n < limit, f"{location}: expected integer in [0,{limit})")


def decimal(value):
    require(isinstance(value, str) and len(value) <= 256 and re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?", value),
        f"invalid exact decimal {value!r}")
    n = Decimal(value)
    require(-100 <= n.adjusted() <= 100 and len(n.as_tuple().digits) <= 100,
            "decimal outside v1 precision limits")
    plain = format(n, "f")
    return "0" if not n else plain.rstrip("0").rstrip(".") if "." in plain else plain


def bits(signal):
    start, width = signal["start"], signal["width"]
    if signal["order"] == "little":
        return list(range(start, start + width))
    require(signal["order"] == "motorola", "unknown bit order")
    return [i ^ 7 for i in reversed(range(start ^ 7, (start ^ 7) + width))]


def validate_signal(s, length, where):
    check_fields(s, "start width order signed scale offset unit",
                 "minimum maximum spn ddi enums quality provenance when", where)
    integer(s["start"], length * 8, where)
    integer(s["width"], 65, where)
    require(s["width"] and max(bits(s)) < length * 8, f"{where}: invalid layout")
    require(type(s["signed"]) is bool and isinstance(s["unit"], str), f"{where}: type or unit")
    for attr in ("scale", "offset", "minimum", "maximum"):
        if attr in s:
            s[attr] = decimal(s[attr])
    require(s["scale"] != "0", f"{where}: zero scale")
    if "minimum" in s and "maximum" in s:
        require(Decimal(s["minimum"]) <= Decimal(s["maximum"]), f"{where}: reversed range")
    for attr, limit in (("spn", 2**32), ("ddi", 65536)):
        if attr in s:
            integer(s[attr], limit, where)
    for attr in ("enums", "quality"):
        if attr not in s:
            continue
        require(isinstance(s[attr], list), f"{where}: expected pairs")
        seen = set()
        for raw, label in s[attr]:
            integer(raw, 1 << s["width"], where)
            require(isinstance(label, str) and raw not in seen, f"{where}: invalid {attr}")
            if attr == "quality":
                require(label in ("valid", "unavailable", "error", "reserved"), where)
            seen.add(raw)
        s[attr].sort()
    if "when" in s:
        check_fields(s["when"], "key value", "", where)
        key(s["when"]["key"])
        integer(s["when"]["value"], 2**64, where)


def validate_message(msg, where):
    check_fields(msg, "route signals", "provenance pgn", where)
    route = msg["route"]
    check_fields(route, "bus id extended bytes", "", where)
    require(type(route["extended"]) is bool and isinstance(route["bus"], str)
            and route["bus"], f"{where}: invalid bus or frame format")
    integer(route["id"], 1 << (29 if route["extended"] else 11), where)
    integer(route["bytes"], 9, where)
    require(route["bytes"] > 0, f"{where}: empty payload")
    if "pgn" in msg:
        can_id = route["id"]
        mask = 0x3FF00 if (can_id >> 16 & 255) < 240 else 0x3FFFF
        integer(msg["pgn"], 2**18, where)
        require(route["extended"] and msg["pgn"] == (can_id >> 8 & mask), f"{where}: PGN")
    signals = msg["signals"]
    require(isinstance(signals, dict) and signals, f"{where}: no signals")
    occupied = {}
    for name, signal in sorted(signals.items()):
        location = where + "." + key(name)
        validate_signal(signal, route["bytes"], location)
        condition = signal.get("when")
        for bit in bits(signal):
            for previous in occupied.get(bit, []):
                require(condition and previous and condition["key"] == previous["key"]
                        and condition["value"] != previous["value"], f"{location}: overlap")
            occupied.setdefault(bit, []).append(condition)
    for signal in signals.values():
        if "when" in signal:
            switch = signals.get(signal["when"]["key"])
            require(switch and "when" not in switch and not switch["signed"]
                    and signal["when"]["value"] < 1 << switch["width"],
                    f"{where}: missing or invalid switch")


def build(manifest, messages, diagnostics=None):
    """Validate normalized definitions and return a canonical, self-contained library."""
    check_fields(manifest, "library revision protocol source_revision license attribution status",
                 "", "manifest")
    name = key(manifest["library"])
    require(all(isinstance(v, str) and v.strip() for v in manifest.values()), "missing manifest value")
    require(manifest["status"] in ("synthetic", "unverified", "verified"), "invalid status")
    require(isinstance(messages, dict) and messages, "no messages")
    content = deepcopy(dict(format=FORMAT, version=1, manifest=manifest, messages=messages,
                            diagnostics={} if diagnostics is None else diagnostics))
    routes = set()
    for msg, definition in sorted(content["messages"].items()):
        validate_message(definition, name + ":" + key(msg))
        r = definition["route"]
        address = (r["bus"], r["extended"], r["id"])
        require(address not in routes, f"{name}: conflicting route {address}")
        routes.add(address)
    require(isinstance(content["diagnostics"], dict), "invalid diagnostics")
    for target, reason in content["diagnostics"].items():
        require(len(target.split(".")) <= 2 and all(key(k) for k in target.split("."))
                and isinstance(reason, str) and reason.strip(), "invalid scoped diagnostic")
    content["sha256"] = digest(content)
    return content


def load(path):
    obj = read(path)
    check_fields(obj, "format version manifest messages diagnostics sha256", "", str(path))
    require(obj["format"] == FORMAT and type(obj["version"]) is int and obj["version"] == 1,
            f"{path}: unsupported model version")
    expected = build(obj["manifest"], obj["messages"], obj["diagnostics"])
    require(encode(obj) == encode(expected), f"{path}: digest mismatch or noncanonical data")
    return expected


def compose(libraries):
    result, routes = {}, {}
    for library in libraries:
        name = library["manifest"]["library"]
        require(name not in result, f"duplicate library {name}")
        for message, item in library["messages"].items():
            r = item["route"]
            route = (r["bus"], r["extended"], r["id"])
            require(route not in routes, f"conflicting route {route} in {name} and {routes.get(route)}")
            routes[route] = name
        result[name] = library
    require(result, "no libraries supplied")
    return result


def select(libraries, selectors):
    """Resolve [library:]message[.signal] or library:* without modifying inputs."""
    requested = {}
    require(selectors, "empty selection")
    for item in sorted(set(selectors)):
        prefix, sep, target = item.partition(":")
        if not sep:
            prefix, target = "", item
        else:
            require(prefix in libraries, f"unknown library {prefix}")
        if target == "*":
            require(prefix, "qualify whole-library selection")
            lib = libraries[prefix]
            require(not lib["diagnostics"], f"{item}: blocked entries {lib['diagnostics']}")
            for msg, definition in lib["messages"].items():
                requested.setdefault((prefix, msg), set()).update(definition["signals"])
            continue
        msg, dot, field = target.partition(".")
        key(msg)
        if dot:
            key(field)
        matches = [name for name, lib in libraries.items()
                   if (not prefix or name == prefix) and
                   (msg in lib["messages"] or any(k.split(".")[0] == msg for k in lib["diagnostics"]))]
        require(len(matches) == 1, f"{item}: expected one library, found {sorted(matches)}")
        name = matches[0]
        lib = libraries[name]
        diagnostics = lib["diagnostics"]
        if msg in diagnostics:
            raise ValueError(f"{item}: {diagnostics[msg]}")
        if target in diagnostics:
            raise ValueError(f"{item}: {diagnostics[target]}")
        if not dot:
            for blocked, reason in sorted(diagnostics.items()):
                if blocked.startswith(msg + "."):
                    raise ValueError(f"{blocked}: {reason}")
        require(msg in lib["messages"], f"{item}: no usable message")
        fields = lib["messages"][msg]["signals"]
        require(not dot or field in fields, f"{item}: missing signal")
        requested.setdefault((name, msg), set()).update([field] if dot else fields)
    result = {}
    for (name, msg), keys in sorted(requested.items()):
        lib = libraries[name]
        definition = lib["messages"][msg]
        signals = definition["signals"]
        needed = keys | {signals[k]["when"]["key"] for k in keys if "when" in signals[k]}
        for k in sorted(needed):
            reason = lib["diagnostics"].get(msg + "." + k)
            require(not reason, f"{name}:{msg}.{k}: {reason}")
        subset = dict(definition, signals={k: signals[k] for k in sorted(needed)})
        result[name + ":" + msg] = deepcopy(dict(message=subset, requested=sorted(keys),
                                                 library=lib["manifest"], sha256=lib["sha256"]))
    return result

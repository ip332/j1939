"""Validate, compose and select Common Signal Model v1 protobufs."""

from decimal import Decimal
import hashlib
from pathlib import Path
import re

from google.protobuf import text_format
from . import common_signal_model_v1_pb2 as pb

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


def initialized(obj):
    require(obj.IsInitialized(), "missing fields: " + ", ".join(obj.FindInitializationErrors()))
    return obj


def read(path, cls):
    try:
        return initialized(text_format.Parse(Path(path).read_text(encoding="utf8"), cls()))
    except text_format.ParseError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def encode(obj):
    return text_format.MessageToString(initialized(obj), as_utf8=True).encode("utf8")


def key(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value),
            f"invalid stable key {value!r}")
    return value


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
    start, width = signal.start, signal.width
    if signal.order == pb.Signal.little:
        return list(range(start, start + width))
    return [i ^ 7 for i in reversed(range(start ^ 7, (start ^ 7) + width))]


def validate_signal(s, length, where):
    require(1 <= s.width <= 64 and max(bits(s)) < length * 8, f"{where}: invalid layout")
    c = s.conversion
    for attr in ("scale", "offset", "minimum", "maximum"):
        if c.HasField(attr):
            setattr(c, attr, decimal(getattr(c, attr)))
    require(c.scale != "0", f"{where}: zero scale")
    if c.HasField("minimum") and c.HasField("maximum"):
        require(Decimal(c.minimum) <= Decimal(c.maximum), f"{where}: reversed range")
    require(c.ddi < 65536, f"{where}: invalid DDI")
    for pairs in (c.enums, c.quality):
        pairs.sort(key=lambda pair: pair.raw)
        seen = set()
        for pair in pairs:
            require(pair.raw < 1 << s.width and pair.raw not in seen, f"{where}: invalid raw code")
            seen.add(pair.raw)


def validate_message(msg, where):
    route = msg.route
    require(route.bus and route.id < 1 << (29 if route.extended else 11)
            and 1 <= route.bytes <= 8, f"{where}: invalid route")
    if msg.HasField("pgn"):
        mask = 0x3FF00 if (route.id >> 16 & 255) < 240 else 0x3FFFF
        require(route.extended and msg.pgn == (route.id >> 8 & mask), f"{where}: PGN")
    require(msg.signals, f"{where}: no signals")
    msg.signals.sort(key=lambda s: s.key)
    signals = unique((key(s.key), s) for s in msg.signals)
    occupied = {}
    for name, signal in signals.items():
        location = where + "." + name
        validate_signal(signal, route.bytes, location)
        condition = signal.when if signal.HasField("when") else None
        for bit in bits(signal):
            for previous in occupied.get(bit, []):
                require(condition and previous and condition.key == previous.key
                        and condition.value != previous.value, f"{location}: overlap")
            occupied.setdefault(bit, []).append(condition)
    for signal in signals.values():
        if signal.HasField("when"):
            switch = signals.get(signal.when.key)
            require(switch and not switch.HasField("when") and not switch.conversion.signed
                    and signal.when.value < 1 << switch.width, f"{where}: missing or invalid switch")


def address(msg):
    return msg.route.bus, msg.route.extended, msg.route.id


def build(manifest, definitions):
    """Canonicalize a copy so the caller's definitions stay unchanged."""
    obj = initialized(pb.Library(format=FORMAT, version=1, manifest=manifest, definitions=definitions))
    name = key(manifest.library)
    require(all(v.strip() for _, v in manifest.ListFields() if isinstance(v, str)), "empty manifest value")
    data = obj.definitions
    require(data.messages, "no messages")
    data.messages.sort(key=lambda m: m.key)
    routes = set()
    for msg in unique((key(m.key), m) for m in data.messages).values():
        validate_message(msg, name + ":" + msg.key)
        require(address(msg) not in routes, f"{name}: conflicting route {address(msg)}")
        routes.add(address(msg))
    data.diagnostics.sort(key=lambda d: d.target)
    for target, reason in unique((d.target, d.reason) for d in data.diagnostics).items():
        require(len(target.split(".")) <= 2 and all(key(k) for k in target.split("."))
                and reason.strip(), "invalid scoped diagnostic")
    obj.sha256 = hashlib.sha256(obj.SerializeToString(deterministic=True)).hexdigest()
    return obj


def load(path):
    obj = read(path, pb.Library)
    require((obj.format, obj.version) == (FORMAT, 1), f"{path}: unsupported model version")
    expected = build(obj.manifest, obj.definitions)
    require(obj == expected, f"{path}: digest mismatch or noncanonical data")
    return expected


def compose(libraries):
    result, routes = {}, {}
    for library in libraries:
        name = library.manifest.library
        require(name not in result, f"duplicate library {name}")
        for msg in library.definitions.messages:
            route = address(msg)
            require(route not in routes, f"conflicting route {route} in {name} and {routes.get(route)}")
            routes[route] = name
        result[name] = library
    require(result, "no libraries supplied")
    return result


def select(libraries, selectors):
    """Resolve [library:]message[.signal] or library:* without modifying inputs."""
    messages = {n: {m.key: m for m in lib.definitions.messages} for n, lib in libraries.items()}
    blocked = {n: {d.target: d.reason for d in lib.definitions.diagnostics}
               for n, lib in libraries.items()}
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
            require(not blocked[prefix], f"{item}: blocked entries {blocked[prefix]}")
            for msg, definition in messages[prefix].items():
                requested.setdefault((prefix, msg), set()).update(s.key for s in definition.signals)
            continue
        msg, dot, field = target.partition(".")
        key(msg)
        if dot:
            key(field)
        matches = [n for n in libraries if (not prefix or n == prefix) and
                   (msg in messages[n] or any(k.split(".")[0] == msg for k in blocked[n]))]
        require(len(matches) == 1, f"{item}: expected one library, found {sorted(matches)}")
        name = matches[0]
        for k, reason in blocked[name].items():
            if k in (msg, target) or (not dot and k.startswith(msg + ".")):
                raise ValueError(f"{k}: {reason}")
        require(msg in messages[name], f"{item}: no usable message")
        fields = {s.key for s in messages[name][msg].signals}
        require(not dot or field in fields, f"{item}: missing signal")
        requested.setdefault((name, msg), set()).update([field] if dot else fields)
    result = pb.Selection()
    for (name, msg), keys in sorted(requested.items()):
        lib = libraries[name]
        definition = messages[name][msg]
        needed = keys | {s.when.key for s in definition.signals if s.key in keys and s.HasField("when")}
        for k in sorted(needed):
            reason = blocked[name].get(msg + "." + k)
            require(not reason, f"{name}:{msg}.{k}: {reason}")
        entry = result.entries.add(message=definition, requested=sorted(keys),
                                   library=lib.manifest, sha256=lib.sha256)
        entry.message.ClearField("signals")
        entry.message.signals.extend(s for s in definition.signals if s.key in needed)
    return result

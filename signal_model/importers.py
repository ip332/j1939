"""Host conversion adapters. No external dependencies when reading a library."""

from pathlib import Path
import subprocess
import tempfile

from . import require, unique


def dbc_export(path, proto, bus):
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory, text_format

    proto = Path(proto).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        descriptor = Path(tmp) / "model.pb"
        subprocess.run(["protoc", "-I", str(proto.parent), f"--descriptor_set_out={descriptor}",
                        str(proto)], check=True)
        files = descriptor_pb2.FileDescriptorSet.FromString(descriptor.read_bytes())
    pool = descriptor_pool.DescriptorPool()
    for item in files.file:
        pool.Add(item)
    desc = pool.FindMessageTypeByName("j1939.dbc.model.v1.Model")
    if hasattr(message_factory, "GetMessageClass"):
        cls = message_factory.GetMessageClass(desc)
    else:
        cls = message_factory.MessageFactory(pool).GetPrototype(desc)
    try:
        model = text_format.Parse(path.read_text(encoding="utf8"), cls())
    except text_format.ParseError as exc:
        raise ValueError(str(exc)) from exc
    require(model.IsInitialized() and (model.format, model.version) == ("j1939.dbc-model", 1),
            "incomplete or unsupported DBC model")
    sources = unique((s.name, s) for s in model.sources)
    messages = {}
    for msg in model.messages:
        require(msg.name not in messages, f"duplicate message {msg.name}")
        require(msg.dbc_id == (msg.can_id | (0x80000000 if msg.extended else 0)), "invalid DBC ID")
        origin = sources[msg.source]
        prov = dict(source=msg.source, line=msg.line, fnv1a64=origin.fnv1a64,
                    byte_length=origin.byte_length, transmitter=msg.transmitter)
        for attr in ("source_address", "spn", "j1939_default"):
            if msg.HasField(attr):
                prov[attr] = getattr(msg, attr)
        signals = {}
        switches = set()
        for s in msg.signals:
            require(s.name not in signals and s.source == msg.source, f"invalid signal {s.name}")
            item = dict(start=s.start_bit, width=s.width, signed=s.is_signed,
                        order="little" if s.byte_order == 0 else "motorola",
                        scale=s.scale, offset=s.offset, minimum=s.minimum, maximum=s.maximum,
                        unit=s.unit, provenance=dict(line=s.line, receivers=sorted(s.receivers)))
            if s.HasField("spn"):
                item["spn"] = s.spn
            if s.enums:
                item["enums"] = [[v.raw, v.label] for v in s.enums]
            if s.HasField("multiplex"):
                mux = s.multiplex
                if mux.role == mux.SWITCH:
                    require(not switches and not mux.HasField("value") and not mux.HasField("switch_name"),
                            "invalid multiplex switch")
                    switches.add(s.name)
                    item["provenance"]["switch"] = True
                else:
                    require(mux.HasField("value") and mux.switch_name, "incomplete multiplex branch")
                    item["when"] = dict(key=mux.switch_name, value=mux.value)
            signals[s.name] = item
        for s in signals.values():
            if "when" in s:
                require(s["when"]["key"] in switches, "unresolved switch")
        msg_item = dict(route=dict(bus=bus, id=msg.can_id, extended=msg.extended, bytes=msg.dlc),
                        signals=signals, provenance=prov)
        if msg.HasField("pgn"):
            msg_item["pgn"] = msg.pgn
        messages[msg.name] = msg_item
    return messages


def import_dbc(paths, exporter, proto, bus):
    with tempfile.TemporaryDirectory() as tmp:
        export = Path(tmp) / "input.textproto"
        command = [exporter]
        for path in paths:
            command.extend(["-in", str(path)])
        subprocess.run(command + ["-model_path", str(export)], check=True)
        return dbc_export(export, proto, bus)

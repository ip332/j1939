"""Host conversion adapters. Convert DBC v1 protobufs to common definitions."""

from pathlib import Path
import subprocess
import tempfile

from . import pb, require, unique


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
    definitions = pb.Definitions()
    for msg in model.messages:
        require(msg.dbc_id == (msg.can_id | (0x80000000 if msg.extended else 0)), "invalid DBC ID")
        origin = sources[msg.source]
        out = definitions.messages.add(key=msg.name)
        out.route.CopyFrom(pb.Route(bus=bus, id=msg.can_id, extended=msg.extended, bytes=msg.dlc))
        out.provenance.CopyFrom(pb.Provenance(source=msg.source, line=msg.line, fnv1a64=origin.fnv1a64,
                                              byte_length=origin.byte_length, transmitter=msg.transmitter))
        for attr in ("source_address", "spn", "j1939_default"):
            if msg.HasField(attr):
                setattr(out.provenance, attr, getattr(msg, attr))
        if msg.HasField("pgn"):
            out.pgn = msg.pgn
        switches = set()
        for s in msg.signals:
            require(s.source == msg.source, f"invalid signal {s.name}")
            item = out.signals.add(key=s.name, start=s.start_bit, width=s.width,
                                   order=pb.Signal.little if s.byte_order == 0 else pb.Signal.motorola)
            item.conversion.CopyFrom(pb.Conversion(signed=s.is_signed, scale=s.scale, offset=s.offset,
                                                   minimum=s.minimum, maximum=s.maximum, unit=s.unit))
            item.provenance.line = s.line
            item.provenance.receivers.extend(sorted(s.receivers))
            if s.HasField("spn"):
                item.conversion.spn = s.spn
            for v in s.enums:
                item.conversion.enums.add(raw=v.raw, label=v.label)
            if s.HasField("multiplex"):
                mux = s.multiplex
                if mux.role == mux.SWITCH:
                    require(not switches and not mux.HasField("value") and not mux.HasField("switch_name"),
                            "invalid multiplex switch")
                    switches.add(s.name)
                    item.provenance.switch = True
                else:
                    require(mux.HasField("value") and mux.switch_name, "incomplete multiplex branch")
                    item.when.CopyFrom(pb.Condition(key=mux.switch_name, value=mux.value))
        for s in out.signals:
            if s.HasField("when"):
                require(s.when.key in switches, "unresolved switch")
    return definitions


def import_dbc(paths, exporter, proto, bus):
    with tempfile.TemporaryDirectory() as tmp:
        export = Path(tmp) / "input.textproto"
        command = [exporter]
        for path in paths:
            command.extend(["-in", str(path)])
        subprocess.run(command + ["-model_path", str(export)], check=True)
        return dbc_export(export, proto, bus)

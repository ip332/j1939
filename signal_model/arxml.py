"""Single-file AUTOSAR 4 CAN layout importer with explicit, reviewed signal metadata."""

from xml.etree import ElementTree
from . import pb, require, unique


def import_arxml(path, profile, bus):
    raw = path.read_bytes()
    require(b"<!DOCTYPE" not in raw.upper() and b"\x00" not in raw, "expected UTF-8 ARXML without DTD")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise ValueError(str(exc)) from exc
    ns = "{http://autosar.org/schema/r4.0}"
    require(root.tag == ns + "AUTOSAR", "expected AUTOSAR 4 XML")
    for node in root.iter():
        require(node.tag.startswith(ns), "unexpected XML namespace")
        node.tag = node.tag[len(ns):]
    require(not any(node.tag in {"VARIATION-POINT", "UPDATE-INDICATION-BIT-POSITION",
                                 "I-SIGNAL-GROUP-REF", "TRANSFORMER-REF"} for node in root.iter()),
            "unsupported variant, group, update bit or transform")

    def text(node, tag):
        found = node.findall(tag)
        require(len(found) == 1 and (found[0].text or "").strip(), f"missing or ambiguous {tag}")
        return found[0].text.strip()

    def index(parent, prefix):
        for child in parent:
            name = child.findtext("SHORT-NAME")
            ref = prefix + "/" + name.strip() if name else prefix
            if name:
                yield ref, child
            yield from index(child, ref)

    objects = unique(index(root, ""))

    def resolve(node, tag, kind):
        ref = text(node, tag)
        require(ref in objects and objects[ref].tag == kind, f"unresolved {kind} {ref}")
        return objects[ref]

    profile = unique((s.ref, s.conversion) for s in profile.signals)
    definitions = pb.Definitions()
    messages = set()
    used = set()
    for trigger in root.iter("CAN-FRAME-TRIGGERING"):
        frame = resolve(trigger, "FRAME-REF", "CAN-FRAME")
        name = text(frame, "SHORT-NAME")
        require(name not in messages, f"duplicate frame {name}")
        mode = text(trigger, "CAN-ADDRESSING-MODE")
        require(mode in ("STANDARD", "EXTENDED"), f"addressing mode {mode}")
        length = int(text(frame, "FRAME-LENGTH"))
        mappings = frame.findall("PDU-TO-FRAME-MAPPINGS/PDU-TO-FRAME-MAPPING")
        require(len(mappings) == 1 and text(mappings[0], "START-POSITION") == "0"
                and text(mappings[0], "PACKING-BYTE-ORDER") == "MOST-SIGNIFICANT-BYTE-LAST",
                f"{name}: require one unswapped PDU at bit zero")
        pdu = resolve(mappings[0], "PDU-REF", "I-SIGNAL-I-PDU")
        require(int(text(pdu, "LENGTH")) == length, f"{name}: PDU length mismatch")
        messages.add(name)
        msg = definitions.messages.add(key=name)
        msg.provenance.source = path.name
        msg.route.CopyFrom(pb.Route(bus=bus, id=int(text(trigger, "IDENTIFIER"), 0),
                                    extended=mode == "EXTENDED", bytes=length))
        signals = set()
        for mapping in pdu.findall("I-SIGNAL-TO-PDU-MAPPINGS/I-SIGNAL-TO-I-PDU-MAPPING"):
            ref = text(mapping, "I-SIGNAL-REF")
            signal = resolve(mapping, "I-SIGNAL-REF", "I-SIGNAL")
            field = text(signal, "SHORT-NAME")
            require(field not in signals and ref in profile, f"missing profile or duplicate {ref}")
            order = text(mapping, "PACKING-BYTE-ORDER")
            require(order == "MOST-SIGNIFICANT-BYTE-LAST", f"{ref}: only little-endian supported")
            signals.add(field)
            s = msg.signals.add(key=field, start=int(text(mapping, "START-POSITION")),
                                width=int(text(signal, "LENGTH")), order=pb.Signal.little,
                                conversion=profile[ref])
            s.provenance.ref = ref
            used.add(ref)
    require(used == profile.keys(), "unused entries in ARXML profile")
    return definitions

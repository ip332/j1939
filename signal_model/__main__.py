"""Build a versioned signal library or validate a set of libraries offline."""

import argparse
from pathlib import Path
import subprocess
import sys
from . import build, compose, encode, load, read, require, select
from .importers import dbc_export, import_dbc


def emit(out, obj):
    data = encode(obj)
    if out:
        with out.open("xb") as stream:
            stream.write(data)
    else:
        sys.stdout.buffer.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("build")
    create.add_argument("--manifest", required=True, type=Path)
    create.add_argument("--out", required=True, type=Path)
    create.add_argument("--bus", default="can0")
    create.add_argument("--proto", type=Path)
    create.add_argument("--exporter", default="dbc_compiler")
    inputs = create.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--arxml", type=Path)
    create.add_argument("--profile", type=Path, help="reviewed ARXML signal conversions")
    inputs.add_argument("--definitions", type=Path)
    inputs.add_argument("--dbc", action="append", type=Path)
    inputs.add_argument("--textproto", type=Path)
    validate = commands.add_parser("validate")
    validate.add_argument("libraries", type=Path, nargs="+")
    consume = commands.add_parser("select")
    consume.add_argument("libraries", type=Path, nargs="+")
    consume.add_argument("--select", action="append", required=True)
    consume.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.action == "build":
        manifest = read(args.manifest)
        diagnostics = {}
        require(bool(args.arxml) == bool(args.profile), "--arxml and --profile must be paired")
        if args.arxml:
            from .arxml import import_arxml
            messages = import_arxml(args.arxml, read(args.profile), args.bus)
        elif args.definitions:
            doc = read(args.definitions)
            require(set(doc) <= {"messages", "diagnostics"}, "unexpected definition keys")
            messages = doc["messages"]
            diagnostics = doc.get("diagnostics", {})
        else:
            require(args.proto, "DBC input requires --proto schema/dbc_model_v1.proto")
            if args.dbc:
                messages = import_dbc(args.dbc, args.exporter, args.proto, args.bus)
            else:
                messages = dbc_export(args.textproto, args.proto, args.bus)
        emit(args.out, build(manifest, messages, diagnostics))
    else:
        libraries = compose(load(path) for path in args.libraries)
        if args.action == "select":
            emit(args.out, select(libraries, args.select))
            return
        for name, lib in sorted(libraries.items()):
            print(name, lib["manifest"]["revision"], lib["sha256"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, AttributeError, OSError, ImportError,
            subprocess.CalledProcessError) as error:
        sys.exit(f"signal_model: {error}")

import argparse
import json
from pathlib import Path

from . import __version__, compile_brief, mapping, render, validate
from .project import Project, read, write


def main():
    parser = argparse.ArgumentParser(prog="cutline")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="action", required=True)
    for kind in [
        "compile",
        "edit",
        "undo",
        "inspect",
        "render",
        "proxy",
        "studio",
        "export",
        "merge",
        "verify",
    ]:
        sub = commands.add_parser(kind)
        sub.add_argument(
            "path",
            type=Path,
            help="brief JSON" if kind == "compile" else "project JSON",
        )
        if kind in ("render", "compile", "export", "verify"):
            sub.add_argument("output", type=Path)
        if kind == "edit":
            sub.add_argument("operation", help="JSON object, or @operation.json")
        if kind in ("edit", "merge", "undo"):
            sub.add_argument("--apply", action="store_true")
        if kind == "merge":
            sub.add_argument("base", type=Path)
            sub.add_argument("incoming", type=Path)
        if kind == "studio":
            sub.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        kind = args.action
        if kind == "compile":
            if args.output.exists():
                raise ValueError("Choose a new project file")
            if args.output.resolve().parent != args.path.resolve().parent:
                raise ValueError("Keep project next to brief")
            p = compile_brief(read(args.path), args.path.resolve().parent)
            write(args.output, p)
            print(args.output)
            return
        project = Project(args.path)
        p = project.load()
        root = project.root
        if kind == "inspect":
            validate(p, root)
            result = {"mapping": list(mapping(p)), "decisions": p["decisions"]}
        elif kind == "studio":
            from .server import serve

            return serve(project, args.port)
        elif kind == "proxy":
            return print(project.proxy())
        elif kind == "render":
            return print(render(p, root, args.output))
        elif kind == "verify":
            from .verify import verify

            result = verify(p, root, args.output)
        elif kind == "export":
            from .interchange import export_otio

            if args.output.resolve().parent != root or args.output.suffix != ".otio":
                raise ValueError("Export .otio next to project")
            validate(p, root)
            export_otio(p, args.output)
            return print(args.output)
        elif kind == "merge":
            from .interchange import reconcile

            result = reconcile(p, args.base, args.incoming)
            if not result["conflicts"]:
                validate(result["project"], root)
                if args.apply:
                    project.save(p, result["project"])
        else:
            if kind == "undo":
                op = {"op": "undo"}
            elif args.operation.startswith("@"):
                op = read(Path(args.operation[1:]))
            else:
                op = json.loads(args.operation)
            result = project.edit(op, args.apply)
        result.pop("project", None)
        print(json.dumps(result, indent=2))
        if result.get("conflicts") or result.get("ok") is False:
            return 2
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        ArithmeticError,
    ) as exc:
        parser.error(str(exc))

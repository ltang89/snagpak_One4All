"""CLI: python -m elearn export --format web|scorm12|scorm2004|cmi5 course_dir out.zip"""

from __future__ import annotations

import argparse
import sys

from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web
from elearn.storyboard import export_storyboard, import_storyboard

EXPORTERS = {
    "web": export_web,
    "scorm12": export_scorm12,
    "scorm2004": export_scorm2004,
    "cmi5": export_cmi5,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="elearn", description="One4All e-learning tools")
    sub = parser.add_subparsers(dest="command", required=True)
    export_p = sub.add_parser("export", help="Export a course package")
    export_p.add_argument("--format", required=True, choices=sorted(EXPORTERS))
    export_p.add_argument("course_dir")
    export_p.add_argument("out_zip")
    story_p = sub.add_parser("storyboard", help="Write a Word storyboard for SME review")
    story_p.add_argument("course_dir")
    story_p.add_argument("out_docx")
    import_p = sub.add_parser("storyboard-import", help="Report or apply SME storyboard edits")
    import_p.add_argument("course_dir")
    import_p.add_argument("docx")
    import_p.add_argument("--apply", action="store_true", help="write the reported edits")
    args = parser.parse_args(argv)
    if args.command == "export":
        EXPORTERS[args.format](args.course_dir, args.out_zip)
        print(args.out_zip)
        return 0
    if args.command == "storyboard":
        export_storyboard(args.course_dir, args.out_docx)
        print(args.out_docx)
        return 0
    if args.command == "storyboard-import":
        try:
            report = import_storyboard(args.course_dir, args.docx, apply=args.apply)
        except Exception as exc:
            print(f"storyboard import failed: {exc}", file=sys.stderr)
            return 1
        print(report.text())
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

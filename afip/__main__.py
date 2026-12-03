"""Command line: afip brief <input.pdf> --out <output-dir>

Exit codes are in afip/pipeline.py (R14). Usage errors and missing
configuration exit 1 (KTD10), not argparse's default of 2.
"""
import argparse
import os
import sys

from afip.claude_client import AnthropicClient
from afip.config import load_config
from afip.errors import ConfigError
from afip.pipeline import run


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # KTD10: usage errors exit 1, not 2
        raise _UsageError(message)


class _UsageError(Exception):
    pass


def _build_parser():
    p = _Parser(prog="afip", description="Verified finance brief from one PDF")
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("brief", help="brief one PDF")
    b.add_argument("pdf")
    b.add_argument("--out", required=True)
    return p


def main(argv=None, environ=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    environ = os.environ if environ is None else environ
    try:
        args = _build_parser().parse_args(argv)
    except _UsageError as err:
        print(f"Usage error: {err}", file=sys.stderr)
        return 1

    try:
        cfg = load_config(environ)
    except ConfigError as err:
        print(f"Error: {err}. Set it and run again.", file=sys.stderr)
        return 1

    client = AnthropicClient(api_key=cfg.api_key.get(), model=cfg.model)
    code, result = run(args.pdf, args.out, cfg, client, audit_path=os.path.join(args.out, "audit.jsonl"))
    print(f"result: {result}")
    return code


if __name__ == "__main__":
    sys.exit(main())

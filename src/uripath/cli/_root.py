"""The root command and the run around it: exceptions become statuses."""

from __future__ import annotations

import sys as _sys
import typing as _ty

from duho import AUTO, Cli, CommandError, DefaultsFormatter
from duho import run as _run

from .cp import Cp
from .read import Read
from .rm import Rm
from .sync import Sync
from .write import Write


def _report(message: str, code: int, error: Exception) -> None:
    """The line of an error that ends a command: duho's own for an invocation
    error, `uripath: <Type>: <message>` for anything the operation raised."""
    if isinstance(error, CommandError):
        if message:
            print(f"uripath: error: {message}", file=_sys.stderr)
        return
    print(f"uripath: {type(error).__name__}: {message}", file=_sys.stderr)


class Uripath(Cli):
    """Read, write, copy, remove and sync local paths and URIs. A PATH is a local path or a URI; - is standard input or output where bytes are read or written."""

    _parsername_ = "uripath"
    _version_ = AUTO
    _distribution_ = "pathapi-uri"
    _help_formatter_ = DefaultsFormatter
    _exit_codes_ = {
        1: "the operation failed",
        2: "the invocation was wrong",
        130: "interrupted",
    }
    _errors_ = {Exception: 1}
    _report_error_ = staticmethod(_report)
    _subcommands_ = [Read, Write, Rm, Cp, Sync]


def run(argv: "_ty.Optional[_ty.Sequence[str]]") -> int:
    """Parse `argv`, run the command it names and return its exit status."""
    return _run(Uripath, None if argv is None else list(argv), exit=False)

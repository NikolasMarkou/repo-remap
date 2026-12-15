#!/usr/bin/env python3
"""Render a repo-remap run ledger as a colored terminal report.

Usage:
    python3 report.py [LEDGER.json | -] [--color auto|always|never] [--out PATH]

The ledger is JSON, read from the file or from stdin (the default):

    {"repo": "name", "version": "1.4.0", "started": "<ISO time>",
     "finished": "<ISO time>",
     "modules": [{"path": "src/a", "kind": "leaf|parent|root",
                  "status": "verified|open", "retries": 0, "purpose": "...",
                  "docs": "created|rewritten", "defects": ["..."],
                  "questions": ["..."]}]}

Only "modules" and each module's "path" are required. The report is printed and
a copy is saved (ANSI codes included) so `less -R <path>` shows it in color.
NO_COLOR in the environment turns color off in every mode, including
--color always. FORCE_COLOR (other than 0) turns it on in auto mode.
Never touches the repo. Standard library only.
"""

import argparse
import json
import os
import re
import sys
import tempfile
import textwrap
from datetime import datetime

WIDTH = 78
KINDS = ("leaf", "parent", "root")
PASSES = (("leaf", "leaves"), ("parent", "parents"), ("root", "root"))
CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


def clean(value) -> str:
    """Flatten control characters so ledger text cannot inject terminal codes."""
    return CONTROL.sub(" ", str(value)).strip()


def as_list(value, what: str) -> list:
    if not isinstance(value, list):
        raise ValueError("%s must be a list" % what)
    return [clean(v) for v in value]


def parse(text: str) -> dict:
    """Validate a ledger. Raises ValueError with a one-line reason."""
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except RecursionError:
        raise ValueError("ledger is nested too deeply")
    except ValueError as exc:
        raise ValueError("ledger is not valid JSON: %s" % exc)
    if not isinstance(data, dict) or not isinstance(data.get("modules"), list):
        raise ValueError('ledger must be an object with a "modules" list')
    mods = []
    for i, m in enumerate(data["modules"], 1):
        if not isinstance(m, dict) or not clean(m.get("path", "")):
            raise ValueError("module %d needs a path" % i)
        status, kind, retries = m.get("status", "verified"), m.get("kind", "leaf"), m.get("retries", 0)
        if status not in ("verified", "open"):
            raise ValueError("module %d: status must be verified or open" % i)
        if kind not in KINDS:
            raise ValueError("module %d: kind must be leaf, parent or root" % i)
        if isinstance(retries, bool) or not isinstance(retries, int) or not 0 <= retries <= 9:
            raise ValueError("module %d: retries must be an integer from 0 to 9" % i)
        if m.get("docs") not in (None, "created", "rewritten"):
            raise ValueError("module %d: docs must be created or rewritten" % i)
        mods.append({
            "path": clean(m["path"]), "kind": kind, "status": status, "retries": retries,
            "purpose": clean(m.get("purpose", "")), "docs": m.get("docs"),
            "defects": as_list(m.get("defects", []), "defects"),
            "questions": as_list(m.get("questions", []), "questions"),
        })
    data["modules"] = mods
    return data


def summarize(mods: list) -> dict:
    ok = [m for m in mods if m["status"] == "verified"]
    return {
        "total": len(mods),
        "first": sum(1 for m in ok if m["retries"] == 0),
        "retried": sum(1 for m in ok if m["retries"] > 0),
        "open": len(mods) - len(ok),
        "new": sum(1 for m in mods if m["docs"] == "created"),
        "by_kind": {k: (sum(1 for m in ok if m["kind"] == k), sum(1 for m in mods if m["kind"] == k))
                    for k in KINDS},
    }


def duration(data: dict) -> str:
    try:
        start, end = (datetime.fromisoformat(str(data[k]).replace("Z", "+00:00"))
                      for k in ("started", "finished"))
        secs = int((end - start).total_seconds())
    except (KeyError, ValueError, TypeError):
        return ""
    return "%dm %02ds" % divmod(secs, 60) if secs >= 0 else ""


def fit(text: str, width: int, keep_end: bool = False) -> str:
    if len(text) <= width:
        return text
    return "..." + text[-(width - 3):] if keep_end else text[:width - 3] + "..."


def bar(done: int, total: int, size: int = 20) -> str:
    filled = size if total == 0 else done * size // total
    return "[" + "#" * filled + "." * (size - filled) + "]"


def render(data: dict, color: bool) -> str:
    def paint(text, *names):
        if not color:
            return text
        return "\x1b[%sm%s\x1b[0m" % (";".join(CODES[n] for n in names), text)

    mods, s = data["modules"], summarize(data["modules"])
    out, rule = [], "=" * WIDTH
    out += [paint(rule, "cyan"), paint(" REPO REMAP RUN REPORT", "bold", "cyan"), paint(rule, "cyan")]
    for label, value in (("repo", data.get("repo")),
                         ("skill", "v%s" % clean(data["version"]).lstrip("vV") if data.get("version") else ""),
                         ("took", duration(data))):
        if value:
            out.append(" %s %s" % (paint("%-6s" % label, "dim"), fit(clean(value), WIDTH - 9, True)))

    files = "%d files written" % (2 * s["total"])
    if s["new"]:
        files += " (%d new, %d rewritten)" % (s["new"], s["total"] - s["new"])
    out += ["", paint(" SUMMARY", "bold", "cyan"),
            "   %-18s %s" % ("modules", paint(str(s["total"]), "bold")),
            "   %-18s %s" % ("PASS first try", paint(str(s["first"]), "green")),
            "   %-18s %s" % ("PASS after retry", paint(str(s["retried"]), "yellow")),
            "   %-18s %s" % ("open", paint(str(s["open"]), "red" if s["open"] else "dim")),
            "   %s" % paint(files, "dim")]

    out += ["", paint(" BY PASS", "bold", "cyan")]
    for kind, name in PASSES:
        done, total = s["by_kind"][kind]
        if total:
            tone = "green" if done == total else "red"
            out.append("   %-8s %s %d/%d verified" % (name, paint(bar(done, total), tone), done, total))

    out += ["", paint(" MODULES", "bold", "cyan"),
            paint("  %-8s %-6s %-24s %s" % ("STATUS", "KIND", "PATH", "PURPOSE"), "dim")]
    for kind, _ in PASSES:
        for m in (m for m in mods if m["kind"] == kind):
            if m["status"] == "open":
                label, tone = "OPEN", "red"
            elif m["retries"]:
                label, tone = "PASS x%d" % m["retries"], "yellow"
            else:
                label, tone = "PASS", "green"
            out.append("  %s %-6s %-24s %s" % (paint("%-8s" % label, tone), m["kind"],
                                               fit(m["path"], 24, True), fit(m["purpose"], 35)))

    items = [(m["path"], line, "red") for m in mods for line in m["defects"]]
    items += [(m["path"], line, "yellow") for m in mods for line in m["questions"]]
    if items:
        out += ["", paint(" OPEN ITEMS", "bold", "cyan")]
        for path, line, tone in items:
            out.append("   " + paint(fit(path, WIDTH - 5, True), tone))
            out += ["     " + w for w in textwrap.wrap(line, WIDTH - 5) or [""]]

    result = ("RESULT  all %d modules verified" % s["total"] if not s["open"]
              else "RESULT  %d of %d modules need attention" % (s["open"], s["total"]))
    out += ["", paint(" " + result, "bold", "red" if s["open"] else "green"), paint(rule, "cyan")]
    return "\n".join(out)


def want_color(mode: str) -> bool:
    if mode == "never" or os.environ.get("NO_COLOR"):
        return False
    if mode == "always":
        return True
    return os.environ.get("FORCE_COLOR", "0") not in ("", "0") or sys.stdout.isatty()


def read_ledger(path: str) -> str:
    """Read bytes and decode as UTF-8 so stdin and files behave the same on any locale."""
    if path == "-":
        raw = sys.stdin.buffer.read()
    else:
        with open(path, "rb") as fh:
            raw = fh.read()
    return raw.decode("utf-8-sig", errors="replace")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render a repo-remap run ledger as a colored report.")
    ap.add_argument("ledger", nargs="?", default="-", help="JSON ledger file, or - for stdin (default)")
    ap.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    ap.add_argument("--out", help="where to save the report (default: system temp dir)")
    args = ap.parse_args(argv)

    try:
        data = parse(read_ledger(args.ledger))
    except (OSError, ValueError) as exc:
        print("report.py: %s" % exc, file=sys.stderr)
        return 1

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    report = render(data, want_color(args.color))
    print(report)

    name = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.basename(clean(data.get("repo", "")).rstrip("/\\"))) or "run"
    path = args.out or os.path.join(tempfile.gettempdir(), "repo-remap-report-%s-%s.ansi" % (name, datetime.now().strftime("%Y%m%d-%H%M%S")))
    try:
        with open(path, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(report + "\n")
        print("\nSaved: %s   (view in color: less -R %s)" % (path, path))
    except (OSError, ValueError) as exc:
        print("report.py: could not save report: %s" % exc, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

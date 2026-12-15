import contextlib
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report  # noqa: E402

EM_DASH = chr(0x2014)
EMOJI = re.compile("[%s-%s%s-%s]" % tuple(chr(c) for c in (0x1F300, 0x1FAFF, 0x2600, 0x27BF)))
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def mod(path, **kw):
    return dict({"path": path}, **kw)


def ledger(*mods, **extra):
    return dict({"modules": list(mods)}, **extra)


SAMPLE = ledger(
    mod("src/a", kind="leaf", purpose="Alpha", docs="created"),
    mod("src/b", kind="leaf", retries=1, purpose="Beta"),
    mod("src/c", kind="leaf", status="open", retries=2, defects=["src/c/README.md: bad flag"],
        questions=["Is X used?"]),
    mod("src", kind="parent", purpose="Source"),
    mod(".", kind="root", purpose="Whole repo"),
    repo="/work/demo", version="1.4.0",
    started="2026-12-15T10:00:00Z", finished="2026-12-15T10:05:09Z",
)


def run_main(argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch("sys.stdin", types.SimpleNamespace(buffer=io.BytesIO(stdin if isinstance(stdin, bytes) else stdin.encode("utf-8")))):
        code = report.main(argv)
    return code, out.getvalue(), err.getvalue()


class Parse(unittest.TestCase):
    def test_minimal_ledger_gets_defaults(self):
        data = report.parse(json.dumps(ledger(mod("a"))))
        m = data["modules"][0]
        self.assertEqual((m["kind"], m["status"], m["retries"]), ("leaf", "verified", 0))

    def test_invalid_json_is_value_error(self):
        for text in ("", "{", "[]", '{"modules": 3}', "null"):
            with self.assertRaises(ValueError, msg=text):
                report.parse(text)

    def test_module_needs_path(self):
        for bad in ({}, {"path": ""}, {"path": "  "}, "src"):
            with self.assertRaises(ValueError):
                report.parse(json.dumps({"modules": [bad]}))

    def test_bad_status_kind_retries(self):
        for extra in ({"status": "done"}, {"kind": "branch"}, {"retries": -1},
                      {"retries": True}, {"retries": "1"}, {"defects": "x"}):
            with self.assertRaises(ValueError, msg=str(extra)):
                report.parse(json.dumps(ledger(mod("a", **extra))))

    def test_control_characters_are_flattened(self):
        data = report.parse(json.dumps(ledger(mod("a\x1b[31mb", purpose="x\ny"))))
        self.assertNotIn("\x1b", data["modules"][0]["path"])
        self.assertNotIn("\n", data["modules"][0]["purpose"])


class Summary(unittest.TestCase):
    def test_counts(self):
        s = report.summarize(report.parse(json.dumps(SAMPLE))["modules"])
        self.assertEqual((s["total"], s["first"], s["retried"], s["open"], s["new"]), (5, 3, 1, 1, 1))
        self.assertEqual(s["by_kind"], {"leaf": (2, 3), "parent": (1, 1), "root": (1, 1)})

    def test_duration(self):
        self.assertEqual(report.duration(SAMPLE), "5m 09s")
        self.assertEqual(report.duration({"started": "x", "finished": "y"}), "")
        self.assertEqual(report.duration({}), "")


class Render(unittest.TestCase):
    def setUp(self):
        self.data = report.parse(json.dumps(SAMPLE))

    def test_plain_report_lists_everything(self):
        text = report.render(self.data, color=False)
        for needle in ("src/a", "src/b", "src/c", "Whole repo", "PASS x1", "OPEN",
                       "bad flag", "Is X used?", "v1.4.0", "5m 09s", "10 files written",
                       "1 of 5 modules need attention"):
            self.assertIn(needle, text)
        self.assertIsNone(ANSI.search(text))

    def test_color_report_has_escapes(self):
        text = report.render(self.data, color=True)
        self.assertIn("\x1b[32m", text)
        self.assertIn("\x1b[31m", text)
        self.assertEqual(ANSI.sub("", text), report.render(self.data, color=False))

    def test_style_and_width(self):
        long = ledger(mod("a/" * 40 + "deep", purpose="word " * 40,
                          status="open", defects=["defect " * 30]))
        for data in (self.data, report.parse(json.dumps(long))):
            text = report.render(data, color=False)
            self.assertNotIn(EM_DASH, text)
            self.assertIsNone(EMOJI.search(text))
            self.assertLessEqual(max(len(line) for line in text.splitlines()), report.WIDTH)

    def test_empty_and_all_open(self):
        empty = report.render(report.parse('{"modules": []}'), color=False)
        self.assertIn("all 0 modules verified", empty)
        bad = report.parse(json.dumps(ledger(mod("a", status="open"), mod("b", status="open"))))
        self.assertIn("2 of 2 modules need attention", report.render(bad, color=False))


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "r.ansi")

    def test_stdin_to_saved_file(self):
        code, out, _ = run_main(["--color", "always", "--out", self.out], json.dumps(SAMPLE))
        self.assertEqual(code, 0)
        self.assertIn("Saved: " + self.out, out)
        with open(self.out, encoding="utf-8") as fh:
            self.assertIsNotNone(ANSI.search(fh.read()))

    def test_ledger_file_and_never_color(self):
        path = os.path.join(self.tmp.name, "l.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(SAMPLE, fh)
        code, out, _ = run_main([path, "--color", "never", "--out", self.out])
        self.assertEqual(code, 0)
        self.assertIsNone(ANSI.search(out))

    def test_auto_honors_no_color(self):
        with mock.patch.dict(os.environ, {"NO_COLOR": "1", "FORCE_COLOR": "1"}):
            self.assertFalse(report.want_color("auto"))
        with mock.patch.dict(os.environ, {"FORCE_COLOR": "1"}, clear=True):
            self.assertTrue(report.want_color("auto"))

    def test_bad_input_exits_1_without_traceback(self):
        for stdin in ("", "{", '{"modules": [{}]}'):
            code, out, err = run_main(["--out", self.out], stdin)
            self.assertEqual(code, 1)
            self.assertEqual(out, "")
            self.assertTrue(err.startswith("report.py: "))
            self.assertNotIn("Traceback", err)

    def test_missing_ledger_file_exits_1(self):
        code, _, err = run_main([os.path.join(self.tmp.name, "nope.json")])
        self.assertEqual(code, 1)
        self.assertIn("report.py:", err)

    def test_unwritable_out_still_prints(self):
        bad = os.path.join(self.tmp.name, "no", "such", "dir", "r.ansi")
        code, out, err = run_main(["--color", "never", "--out", bad], json.dumps(SAMPLE))
        self.assertEqual(code, 0)
        self.assertIn("REPO REMAP RUN REPORT", out)
        self.assertIn("could not save", err)


class Hardening(unittest.TestCase):
    """Cases found by the adversarial review."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "r.ansi")

    def test_lone_surrogate_does_not_crash(self):
        text = '{"modules": [{"path": "a", "purpose": "x\\ud800y"}]}'
        code, out, err = run_main(["--color", "never", "--out", self.out], text)
        self.assertEqual(code, 0)
        self.assertNotIn("Traceback", err)
        self.assertIn("REPO REMAP RUN REPORT", out)

    def test_c1_and_bidi_controls_are_flattened(self):
        flat = report.clean("a" + chr(0x9b) + "b" + chr(0x202e) + "c")
        self.assertEqual(flat, "a b c")

    def test_deeply_nested_json_is_a_value_error(self):
        with self.assertRaises(ValueError):
            report.parse("[" * 200000)

    def test_bom_is_accepted(self):
        data = report.parse("\ufeff" + json.dumps(ledger(mod("a"))))
        self.assertEqual(len(data["modules"]), 1)

    def test_retries_and_docs_are_bounded(self):
        for extra in ({"retries": 10}, {"docs": "x"}, {"docs": ["x"]}):
            with self.assertRaises(ValueError, msg=str(extra)):
                report.parse(json.dumps(ledger(mod("a", **extra))))

    def test_version_prefix_is_not_doubled(self):
        data = report.parse(json.dumps(ledger(mod("a"), version="v1.4.0")))
        text = report.render(data, color=False)
        self.assertIn("v1.4.0", text)
        self.assertNotIn("vv1.4.0", text)

    def test_no_color_beats_always_and_force_color_zero_is_off(self):
        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertFalse(report.want_color("always"))
        with mock.patch.dict(os.environ, {"FORCE_COLOR": "0"}, clear=True), \
                mock.patch("sys.stdout.isatty", return_value=False):
            self.assertFalse(report.want_color("auto"))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(report.want_color("always"))
            self.assertFalse(report.want_color("never"))

    def test_default_save_path_is_unique_per_run_name(self):
        with mock.patch("tempfile.gettempdir", return_value=self.tmp.name):
            code, out, _ = run_main(["--color", "never"], json.dumps(ledger(mod("a"), repo="/x/demo")))
        self.assertEqual(code, 0)
        self.assertRegex(out, r"Saved: .*repo-remap-report-demo-\d{8}-\d{6}\.ansi")

    def test_non_utf8_stdin_bytes_do_not_fail(self):
        raw = b'{"modules": [{"path": "a", "purpose": "caf\xe9"}]}'
        code, out, _ = run_main(["--color", "never", "--out", self.out], raw)
        self.assertEqual(code, 0)
        self.assertIn("REPO REMAP RUN REPORT", out)

    def test_ledger_file_with_bom(self):
        path = os.path.join(self.tmp.name, "bom.json")
        with open(path, "w", encoding="utf-8-sig") as fh:
            json.dump(SAMPLE, fh)
        code, _, _ = run_main([path, "--color", "never", "--out", self.out])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""
md2pdf - convert Markdown to PDF from the command line.

Pipeline:  Markdown --(pandoc)--> HTML --(headless Chrome)--> PDF
Requires no third-party Python packages.

Usage:
    md2pdf example.md              # -> example.pdf
    md2pdf example.md -o out.pdf
    md2pdf --check                 # report toolchain status only
"""

import argparse
import itertools
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

__version__ = "1.0.0"

STAGES = ["Read Markdown", "Check toolchain", "Markdown -> HTML", "HTML -> PDF", "Verify output"]

DEFAULT_CSS = """
@page { size: A4; margin: 20mm 18mm; }
html { font-size: 11pt; }
body {
  font-family: "Georgia","Cambria","Times New Roman","Microsoft YaHei",serif;
  line-height: 1.55; color: #1b1b1b; margin: 0; text-align: left;
  -webkit-print-color-adjust: exact; print-color-adjust: exact;
}
h1,h2,h3,h4 {
  font-family: "Helvetica Neue","Segoe UI",Arial,"Microsoft YaHei",sans-serif;
  color: #14304f; line-height: 1.25; page-break-after: avoid; break-after: avoid;
}
h1 { font-size: 20pt; margin: 0 0 10pt; padding-bottom: 8pt; border-bottom: 2.5pt solid #14304f; }
h2 { font-size: 15pt; margin: 20pt 0 8pt; padding-left: 8pt; border-left: 4pt solid #b5121b; }
h3 { font-size: 12.5pt; margin: 16pt 0 6pt; color: #0d2338; }
h4 { font-size: 11pt; margin: 12pt 0 4pt; color: #444; letter-spacing: .3pt; }
p { margin: 0 0 7pt; orphans: 2; widows: 2; }
hr { border: 0; border-top: .8pt solid #cfd6dd; margin: 14pt 0; }
table { width: 100%; border-collapse: collapse; margin: 8pt 0 12pt; font-size: 8.6pt; line-height: 1.4;
        page-break-inside: avoid; break-inside: avoid; }
thead { display: table-header-group; }
th { background: #14304f; color: #fff; font-family: "Helvetica Neue","Segoe UI",Arial,sans-serif;
     font-size: 8.6pt; text-align: left; padding: 5pt 6pt; border: .6pt solid #14304f; }
td { border: .6pt solid #c3ccd4; padding: 4.5pt 6pt; vertical-align: top; }
tbody tr:nth-child(even) td { background: #f2f5f8; }
blockquote { margin: 8pt 0 10pt; padding: 7pt 10pt 7pt 12pt; border-left: 3pt solid #8fa8bd;
             background: #f7f9fb; font-size: 10pt; }
blockquote p { margin: 0 0 6pt; } blockquote p:last-child { margin-bottom: 0; }
ul,ol { margin: 0 0 8pt; padding-left: 18pt; } li { margin: 0 0 3pt; }
li > ul, li > ol { margin-top: 3pt; margin-bottom: 2pt; }
strong { color: #0d2338; }
code { font-family: "Consolas","Courier New",monospace; font-size: 9pt; background: #eef1f4;
       padding: 0 2pt; border-radius: 2pt; }
pre { background: #f4f6f8; border: .6pt solid #dbe2e8; border-radius: 3pt; padding: 7pt 9pt;
      font-size: 8.8pt; line-height: 1.45; overflow-x: auto; page-break-inside: avoid;
      break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 8.8pt; }
a { color: #12508a; text-decoration: none; }
h2 + p, h3 + p, h4 + p { page-break-before: avoid; }
"""

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>@@TITLE@@</title>
<style>
@@CSS@@
</style>
</head>
<body>
@@BODY@@
</body>
</html>
"""


# --------------------------------------------------------------------------- UI
class UI:
    """Single-line animated progress bar; falls back to plain log lines."""

    def __init__(self, enabled=True):
        self.enabled = enabled and sys.stderr.isatty()
        self.lock = threading.Lock()
        self.stage = ""
        self.done = 0
        self.total = len(STAGES)
        self.t0 = time.time()
        self.stage_t0 = time.time()
        self._stop = False
        self._thread = None
        self._frame = itertools.cycle("|/-\\")
        self._bar_full = "#"
        self._bar_empty = "-"
        self._width = shutil.get_terminal_size((80, 24)).columns
        if self._can_unicode():
            self._frame = itertools.cycle("\u280b\u2819\u2839\u2838\u283c\u2834\u2826\u2827\u2807\u280f")
            self._bar_full, self._bar_empty = "\u2588", "\u2591"

    @staticmethod
    def _can_unicode():
        enc = (getattr(sys.stderr, "encoding", None) or "").lower()
        if not enc:
            return False
        try:
            "\u2588\u2591\u28ff".encode(enc)
            return True
        except (UnicodeEncodeError, LookupError):
            return False

    def start(self):
        if not self.enabled:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop:
            self._render()
            time.sleep(0.08)

    def _render(self):
        with self.lock:
            width = shutil.get_terminal_size((80, 24)).columns
            frac = self.done / self.total if self.total else 0
            cells = 22
            filled = int(round(frac * cells))
            bar = self._bar_full * filled + self._bar_empty * (cells - filled)
            elapsed = time.time() - self.t0
            spin = " " if self.done >= self.total else next(self._frame)
            line = "  {} {} {:3d}%  {}/{}  {:<18} {:5.1f}s".format(
                spin, bar, int(frac * 100), self.done, self.total,
                self.stage[:18], elapsed)
            self._write_line(line)

    def _write_line(self, line):
        width = self._width - 1
        line = line[:width] if len(line) > width else line.ljust(width)
        sys.stderr.write("\r" + line)
        sys.stderr.flush()

    def _clear_line(self):
        self._write_line("")

    def begin(self, stage):
        with self.lock:
            self.stage = stage
            self.stage_t0 = time.time()
        if not self.enabled:
            print("  -> {}".format(stage), file=sys.stderr)

    def finish(self, note=None):
        with self.lock:
            self.done += 1
            took = time.time() - self.stage_t0
            stage = self.stage
        if not self.enabled:
            print("  ok {}{}".format(stage, " ({})".format(note) if note else ""), file=sys.stderr)
        elif note and self.done < self.total:
            pass

    def stop(self):
        if not self.enabled:
            return
        self._stop = True
        if self._thread:
            self._thread.join(timeout=1)
        self._render()
        sys.stderr.write("\n")
        sys.stderr.flush()

    def warn(self, msg):
        if self.enabled:
            with self.lock:
                self._clear_line()
        print("  ! " + msg, file=sys.stderr)

    def info(self, msg):
        if self.enabled:
            with self.lock:
                self._clear_line()
        print("  " + msg, file=sys.stderr)


# ----------------------------------------------------------------- toolchain
BROWSER_NAMES = ("chrome", "google-chrome", "google-chrome-stable",
                 "chromium", "chromium-browser", "msedge", "microsoft-edge")


def _run(cmd, timeout=180):
    """Run a command, return (code, stdout, stderr) decoded as UTF-8."""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    out = (p.stdout or b"").decode("utf-8", "replace")
    err = (p.stderr or b"").decode("utf-8", "replace")
    return p.returncode, out, err


def find_pandoc():
    for name in ("pandoc", "pandoc.exe"):
        p = shutil.which(name)
        if p:
            return p
    for cand in (Path(os.environ.get("LOCALAPPDATA", "")) / "Pandoc" / "pandoc.exe",
                 Path("/usr/local/bin/pandoc"), Path("/opt/homebrew/bin/pandoc")):
        if cand.is_file():
            return str(cand)
    return None


def _browser_candidates():
    system = platform.system()
    env = os.environ
    if system == "Windows":
        roots = [env.get("ProgramFiles", r"C:\Program Files"),
                 env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 env.get("LocalAppData", "")]
        rel = [(r"Google\Chrome\Application\chrome.exe",),
               (r"Microsoft\Edge\Application\msedge.exe",),
               (r"Chromium\Application\chrome.exe",)]
        for root in roots:
            if not root:
                continue
            for (r,) in rel:
                yield Path(root) / r
        for name in BROWSER_NAMES:
            p = shutil.which(name)
            if p:
                yield Path(p)
    elif system == "Darwin":
        for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
            yield Path(p)
        for name in BROWSER_NAMES:
            p = shutil.which(name)
            if p:
                yield Path(p)
    else:
        for name in BROWSER_NAMES:
            p = shutil.which(name)
            if p:
                yield Path(p)


def find_browser():
    seen = set()
    for cand in _browser_candidates():
        key = str(cand).lower()
        if key in seen:
            continue
        seen.add(key)
        if cand.is_file():
            return str(cand)
    return None


def version_of(path, args=("--version",)):
    code, out, err = _run([path] + list(args), timeout=30)
    text = (out or err).strip().splitlines()
    return text[0].strip() if text else ("unknown" if code == 0 else "?")


def install_commands(tool):
    """Per-platform install commands for a missing tool."""
    system = platform.system()
    have = shutil.which
    if tool == "pandoc":
        if system == "Windows":
            if have("winget"):
                return [["winget", "install", "--id", "JohnMacFarlane.Pandoc",
                         "-e", "--accept-source-agreements", "--accept-package-agreements"]]
            if have("choco"):
                return [["choco", "install", "pandoc", "-y"]]
        elif system == "Darwin":
            if have("brew"):
                return [["brew", "install", "pandoc"]]
        else:
            if have("apt-get"):
                return [["sudo", "apt-get", "install", "-y", "pandoc"]]
            if have("dnf"):
                return [["sudo", "dnf", "install", "-y", "pandoc"]]
            if have("pacman"):
                return [["sudo", "pacman", "-S", "--noconfirm", "pandoc"]]
        return []
    if tool == "browser":
        if system == "Windows":
            if have("winget"):
                return [["winget", "install", "-e", "--id", "Google.Chrome",
                         "--accept-source-agreements", "--accept-package-agreements"]]
            if have("choco"):
                return [["choco", "install", "googlechrome", "-y"]]
        elif system == "Darwin":
            if have("brew"):
                return [["brew", "install", "--cask", "google-chrome"]]
        else:
            if have("apt-get"):
                return [["sudo", "apt-get", "install", "-y", "chromium"]]
            if have("dnf"):
                return [["sudo", "dnf", "install", "-y", "chromium"]]
            if have("pacman"):
                return [["sudo", "pacman", "-S", "--noconfirm", "chromium"]]
        return []
    return []


def fmt_cmd(cmd):
    return " ".join(cmd)


def ask_install(tool, label):
    """Ask the user before running an installer. Returns True if installed."""
    cmds = install_commands(tool)
    if not cmds:
        print("  ! {} is missing and no supported package manager was found.".format(label),
              file=sys.stderr)
        print("    Install it manually: https://pandoc.org/installing.html" if tool == "pandoc"
              else "    Install it manually: https://www.google.com/chrome/", file=sys.stderr)
        return False
    if not sys.stdin.isatty():
        print("  ! {} is missing. Non-interactive session, skipping install.".format(label),
              file=sys.stderr)
        print("    Run manually: " + fmt_cmd(cmds[0]), file=sys.stderr)
        return False
    print("  ! {} is missing.".format(label), file=sys.stderr)
    print("    Command: " + fmt_cmd(cmds[0]), file=sys.stderr)
    try:
        answer = input("    Install it now? [Y/n] ").strip().lower()
    except EOFError:
        return False
    if answer not in ("", "y", "yes"):
        print("    Skipped. Run manually: " + fmt_cmd(cmds[0]), file=sys.stderr)
        return False
    for cmd in cmds:
        print("    $ " + fmt_cmd(cmd), file=sys.stderr)
        code, out, err = _run(cmd, timeout=1800)
        tail = (out or err).strip().splitlines()[-3:]
        for line in tail:
            print("      " + line, file=sys.stderr)
        if code != 0:
            print("    Installer exited with code {}.".format(code), file=sys.stderr)
            return False
    return True


def check_toolchain(ui, interactive=True):
    """Locate pandoc + a Chromium browser, offering to install what is missing."""
    ui.begin("Check toolchain")
    pandoc = find_pandoc()
    if not pandoc:
        if interactive and ask_install("pandoc", "pandoc"):
            pandoc = find_pandoc()
    if not pandoc:
        ui.stop()
        sys.exit("error: pandoc is required (https://pandoc.org/installing.html)")
    pver = version_of(pandoc)

    browser = find_browser()
    if not browser:
        if interactive and ask_install("browser", "Chrome/Edge/Chromium"):
            browser = find_browser()
    if not browser:
        ui.stop()
        sys.exit("error: a Chromium-based browser is required (Chrome, Edge or Chromium)")
    bver = version_of(browser)

    ui.finish()
    ui.info("pandoc   {}".format(pver))
    ui.info("renderer {}  ({})".format(Path(browser).name, bver))
    return pandoc, browser


# ------------------------------------------------------------------ pipeline
def resolve_output(src, out):
    if out:
        return Path(out).expanduser().resolve()
    return src.with_suffix(".pdf")


def build_html(pandoc, src, css, workdir):
    body_path = workdir / "body.html"
    cmd = [pandoc, str(src), "-f", "gfm", "-t", "html5", "--wrap=none",
           "-o", str(body_path)]
    code, out, err = _run(cmd)
    if code != 0 or not body_path.is_file():
        tail = (err or out).strip().splitlines()[-4:]
        raise RuntimeError("pandoc failed:\n  " + "\n  ".join(tail) if tail
                           else "pandoc failed with code {}".format(code))
    body = body_path.read_text(encoding="utf-8", errors="replace")
    title = src.stem
    for line in body.splitlines():
        if line.lstrip().startswith("<h1"):
            frag = line.split(">", 1)[-1].rsplit("<", 1)[0]
            if frag.strip():
                title = frag.strip()
            break
    html = (HTML_TEMPLATE
            .replace("@@TITLE@@", title)
            .replace("@@CSS@@", css)
            .replace("@@BODY@@", body))
    html_path = workdir / "document.html"
    html_path.write_text(html, encoding="utf-8")
    return html_path


def to_pdf(browser, html_path, pdf_path):
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-sandbox",
           "--no-pdf-header-footer", "--virtual-time-budget=10000",
           "--print-to-pdf=" + str(pdf_path), html_path.as_uri()]
    code, out, err = _run(cmd, timeout=300)
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        tail = (err or out).strip().splitlines()[-4:]
        raise RuntimeError("browser failed to print PDF:\n  " + "\n  ".join(tail))


def verify(pdf_path):
    head = pdf_path.read_bytes()[:5]
    if head != b"%PDF-":
        raise RuntimeError("output is not a valid PDF (missing %PDF- signature)")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="md2pdf",
        description="Convert a Markdown file to PDF (pandoc + headless Chromium).")
    parser.add_argument("input", nargs="?", help="input Markdown file, e.g. example.md")
    parser.add_argument("-o", "--output", help="output PDF path (default: same name as input)")
    parser.add_argument("--css", help="extra CSS file appended to the built-in stylesheet")
    parser.add_argument("--check", action="store_true", help="report toolchain status and exit")
    parser.add_argument("--no-progress", action="store_true", help="plain log lines instead of a bar")
    parser.add_argument("--keep-html", action="store_true", help="keep the intermediate HTML file")
    parser.add_argument("-V", "--version", action="version", version="md2pdf " + __version__)
    args = parser.parse_args(argv)

    ui = UI(enabled=not args.no_progress)

    if args.check:
        ui.enabled = False
        pandoc = find_pandoc()
        browser = find_browser()
        print("pandoc   : " + (version_of(pandoc) if pandoc else "MISSING"))
        print("renderer : " + ("{} ({})".format(Path(browser).name, version_of(browser))
                               if browser else "MISSING"))
        print("python   : " + platform.python_version())
        print("platform : " + platform.platform())
        return 0 if (pandoc and browser) else 1

    if not args.input:
        parser.print_usage(sys.stderr)
        print("error: missing input file", file=sys.stderr)
        return 2

    src = Path(args.input).expanduser()
    if not src.is_file():
        print("error: no such file: {}".format(src), file=sys.stderr)
        return 2
    src = src.resolve()
    pdf_path = resolve_output(src, args.output)

    ui.total = len(STAGES)
    ui.start()
    try:
        ui.begin(STAGES[0])
        markdown = src.read_text(encoding="utf-8", errors="replace")
        ui.finish()

        pandoc, browser = check_toolchain(ui)

        ui.begin(STAGES[2])
        css = DEFAULT_CSS
        if args.css:
            extra = Path(args.css).expanduser().read_text(encoding="utf-8", errors="replace")
            css = css + "\n" + extra
        workdir = Path(tempfile.mkdtemp(prefix="md2pdf-"))
        html_path = build_html(pandoc, src, css, workdir)
        ui.finish()

        ui.begin(STAGES[3])
        to_pdf(browser, html_path, pdf_path)
        ui.finish()

        ui.begin(STAGES[4])
        verify(pdf_path)
        ui.finish()

        if args.keep_html:
            kept = pdf_path.with_suffix(".html")
            shutil.copyfile(html_path, kept)
            ui.info("html kept: {}".format(kept))
        shutil.rmtree(workdir, ignore_errors=True)

        ui.stop()
        size = pdf_path.stat().st_size
        print("{}  ({} chars in, {:.1f} KB out)".format(
            pdf_path, len(markdown), size / 1024.0))
        return 0
    except KeyboardInterrupt:
        ui.stop()
        print("\ninterrupted", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        ui.stop()
        print("error: {}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

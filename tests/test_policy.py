"""Guards the project's hard constraints from CLAUDE.md: no networking
anywhere except the one update-check file, no forbidden dependencies, and
no Python 3.9+-only syntax (the app must run on Python 3.8 for Windows 7).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

import derby

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DERBY_DIR = PROJECT_ROOT / "derby"
TOOLS_DIR = PROJECT_ROOT / "tools"
PATHS_FILE = DERBY_DIR / "core" / "utils" / "paths.py"
ALLOWED_NETWORKING_FILE = DERBY_DIR / "core" / "updates" / "update_check.py"
WHATSAPP_FILE = DERBY_DIR / "core" / "integrations" / "whatsapp.py"
# os.startfile/webbrowser.open are a user-initiated hand-off, not a network
# request the app makes on its own -- confined to: the WhatsApp hand-off,
# the "open the download page" button (the one other place that already
# opens an external URL), and the Phase 6 "open containing export folder"
# button (a LOCAL path, not a URL -- kept here rather than treated as a
# networking concern since it never leaves the filesystem).
ALLOWED_STARTFILE_OR_BROWSER_FILES = {
    WHATSAPP_FILE,
    DERBY_DIR / "features" / "settings" / "update_check_panel.py",
    DERBY_DIR / "features" / "reports" / "export_panel.py",
    DERBY_DIR / "features" / "settings" / "about_panel.py",
    # Phase 11 Part B: "فتح المجلد" on a backup_log row -- a LOCAL backup
    # folder path, exactly the same safety class as export_panel.py's own
    # "open containing export folder" button, never a network call.
    DERBY_DIR / "features" / "closing" / "backups_list_dialog.py",
}

FORBIDDEN_DEPENDENCIES = [
    "requests",
    "httpx",
    "aiohttp",
    "urllib3",
    "websockets",
    "firebase",
    "sentry",
    "supabase",
    "pyside6",
    "pyqt",
]

FORBIDDEN_IMPORT_SUBSTRINGS = [
    "socket",
    "ssl",
    "http.client",
    "urllib.request",
    "urllib3",
    "requests",
    "ftplib",
    "smtplib",
    "xmlrpc",
    "QtNetwork",
    "QtWebEngine",
    "QtWebSockets",
    "QtQml",
    "QtQuick",
    "QtMultimedia",
    "Qt3D",
    "QtCharts",
    "QtSvg",
]

# Real per-user Windows locations. Only derby/core/utils/paths.py is allowed
# to read these -- everything else must go through its functions (and
# honor DERBY_DATA_DIR/DERBY_DOCS_DIR), so a stray module can never leak
# into the real %APPDATA%\Derby or Documents\Derby. See the docstring at
# the top of paths.py and the "Fix: backup_folder_primary leaked into the
# real Documents\Derby folder" commit this guards against.
REAL_USER_PATH_ACCESS_PATTERN = re.compile(
    r'os\.environ(?:\.get)?\s*[\(\[]\s*["\'](APPDATA|USERPROFILE)["\']|os\.getenv\s*\(\s*["\'](APPDATA|USERPROFILE)["\']|Path\.home\(\)'
)

IMPORT_PATTERN = re.compile(r"^\s*(?:import|from)\s+([\w\.]+)", re.MULTILINE)
MATCH_STATEMENT_PATTERN = re.compile(r"^\s*match\s+.+:\s*$", re.MULTILINE)


def _all_derby_py_files():
    return sorted(DERBY_DIR.rglob("*.py"))


def test_requirements_have_no_forbidden_packages():
    for file_name in ("requirements.txt", "requirements-dev.txt"):
        text = (PROJECT_ROOT / file_name).read_text(encoding="utf-8").lower()
        for forbidden in FORBIDDEN_DEPENDENCIES:
            assert forbidden not in text, "{0} must not appear in {1}".format(forbidden, file_name)


def test_only_pyside2_is_the_gui_dependency():
    text = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "PySide2" in text
    assert "pyside6" not in text.lower()
    assert "pyqt" not in text.lower()


@pytest.mark.parametrize("file_path", _all_derby_py_files(), ids=lambda p: str(p.relative_to(PROJECT_ROOT)))
def test_no_forbidden_networking_imports(file_path: Path):
    if file_path == ALLOWED_NETWORKING_FILE:
        pytest.skip("the one allowed networking file")
    text = file_path.read_text(encoding="utf-8")
    imported_modules = IMPORT_PATTERN.findall(text)
    for module_name in imported_modules:
        for forbidden in FORBIDDEN_IMPORT_SUBSTRINGS:
            assert forbidden not in module_name, (
                "{0} imports forbidden module reference {1!r} (matched {2!r})".format(
                    file_path.relative_to(PROJECT_ROOT), module_name, forbidden
                )
            )


def test_update_check_is_the_only_file_referencing_urllib_request():
    offenders = []
    for file_path in _all_derby_py_files():
        text = file_path.read_text(encoding="utf-8")
        if "urllib.request" in text and file_path != ALLOWED_NETWORKING_FILE:
            offenders.append(str(file_path.relative_to(PROJECT_ROOT)))
    assert offenders == []


def test_version_matches_pyproject():
    pyproject_text = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, re.MULTILINE)
    assert match is not None, "pyproject.toml must declare a version"
    assert derby.__version__ == match.group(1)


def test_compileall_succeeds_on_python38():
    result = subprocess.run(
        [sys.executable, "-m", "compileall", "-q", str(DERBY_DIR)],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")


def test_startfile_and_webbrowser_confined_to_allowed_files():
    offenders = []
    for file_path in _all_derby_py_files():
        if file_path in ALLOWED_STARTFILE_OR_BROWSER_FILES:
            continue
        text = file_path.read_text(encoding="utf-8")
        if "os.startfile" in text or "webbrowser" in text:
            offenders.append(str(file_path.relative_to(PROJECT_ROOT)))
    assert offenders == []


def test_whatsapp_module_only_builds_whitelisted_url_schemes():
    text = WHATSAPP_FILE.read_text(encoding="utf-8")
    url_literals = re.findall(r'"((?:whatsapp://|https?://)[^"]*)"', text)
    assert url_literals, "expected at least one URL literal in whatsapp.py"
    for literal in url_literals:
        assert literal.startswith("whatsapp://send?") or literal.startswith("https://wa.me/"), literal


def test_urllib_parse_is_allowed_but_not_urllib_request_outside_update_check():
    # urllib.parse makes no network request (it's pure string parsing), so
    # it's fine anywhere; test_update_check_is_the_only_file_referencing_urllib_request
    # already proves urllib.request itself stays confined.
    text = WHATSAPP_FILE.read_text(encoding="utf-8")
    assert "urllib.parse" in text
    assert "urllib.request" not in text


def test_no_match_statements():
    offenders = []
    for file_path in _all_derby_py_files():
        text = file_path.read_text(encoding="utf-8")
        if MATCH_STATEMENT_PATTERN.search(text):
            offenders.append(str(file_path.relative_to(PROJECT_ROOT)))
    assert offenders == []


def _all_tools_py_files():
    if not TOOLS_DIR.exists():
        return []
    return sorted(TOOLS_DIR.rglob("*.py"))


@pytest.mark.parametrize("file_path", _all_tools_py_files(), ids=lambda p: str(p.relative_to(PROJECT_ROOT)))
def test_tools_scripts_still_forbid_real_networking(file_path: Path):
    """tools/ is dev-time only and may import QtSvg (CLAUDE.md hard
    constraint 4's one carve-out) -- but it must never make an actual
    network call, same as the rest of the project."""
    text = file_path.read_text(encoding="utf-8")
    imported_modules = IMPORT_PATTERN.findall(text)
    non_svg_forbidden = [item for item in FORBIDDEN_IMPORT_SUBSTRINGS if item != "QtSvg"]
    for module_name in imported_modules:
        for forbidden in non_svg_forbidden:
            assert forbidden not in module_name, (
                "{0} imports forbidden module reference {1!r} (matched {2!r})".format(
                    file_path.relative_to(PROJECT_ROOT), module_name, forbidden
                )
            )


def test_no_real_user_path_computed_outside_paths_py():
    """derby/core/utils/paths.py is the ONLY module allowed to read
    %APPDATA%/%USERPROFILE% (directly or via Path.home()) -- every other
    module must call its functions instead, which also honor the
    DERBY_DATA_DIR/DERBY_DOCS_DIR test/tool overrides. A module that reads
    these itself would bypass that override and risk writing into the
    real user folders during a test, preview, or --selftest run."""
    offenders = []
    for file_path in _all_derby_py_files():
        if file_path == PATHS_FILE:
            continue
        text = file_path.read_text(encoding="utf-8")
        if REAL_USER_PATH_ACCESS_PATTERN.search(text):
            offenders.append(str(file_path.relative_to(PROJECT_ROOT)))
    assert offenders == []


def test_no_removeprefix_or_removesuffix():
    offenders = []
    for file_path in _all_derby_py_files():
        text = file_path.read_text(encoding="utf-8")
        if "removeprefix" in text or "removesuffix" in text:
            offenders.append(str(file_path.relative_to(PROJECT_ROOT)))
    assert offenders == []


def _all_bat_files():
    # Only the repo's own .bat files -- never .venv/venv32, which ship
    # their own activate.bat/deactivate.bat we don't control.
    ignored_dirs = {".venv", "venv32", ".git"}
    offenders = []
    for file_path in PROJECT_ROOT.rglob("*.bat"):
        relative_parts = file_path.relative_to(PROJECT_ROOT).parts
        if ignored_dirs.intersection(relative_parts):
            continue
        offenders.append(file_path)
    return sorted(offenders)


@pytest.mark.parametrize("file_path", _all_bat_files(), ids=lambda p: str(p.relative_to(PROJECT_ROOT)))
def test_bat_files_are_ascii_crlf_no_bom(file_path: Path):
    """A .bat file with LF-only endings, a UTF-8 BOM, or non-ASCII bytes
    (e.g. Arabic text) makes cmd.exe mis-parse the file -- it reads lines
    using the console's codepage, not UTF-8, and can desync mid-word
    ("'m' is not recognized" from the middle of "build"). Keep these files
    plain ASCII with CRLF endings; put any Arabic-facing text in Python
    instead (dev tooling under tools/ should print English only -- see
    CLAUDE.md and tests/test_policy.py's networking checks for the same
    "keep tools/ plain" spirit)."""
    raw_bytes = file_path.read_bytes()
    relative_path = str(file_path.relative_to(PROJECT_ROOT))

    assert not raw_bytes.startswith(b"\xef\xbb\xbf"), "{0} has a UTF-8 BOM".format(relative_path)

    non_ascii_offsets = [i for i, b in enumerate(raw_bytes) if b > 0x7F]
    assert not non_ascii_offsets, "{0} has non-ASCII byte(s) at offset(s) {1}".format(
        relative_path, non_ascii_offsets[:10]
    )

    lone_lf_count = raw_bytes.count(b"\n") - raw_bytes.count(b"\r\n")
    assert lone_lf_count == 0, "{0} has {1} LF-only line ending(s) -- should be CRLF".format(
        relative_path, lone_lf_count
    )


@pytest.mark.parametrize("file_path", _all_bat_files(), ids=lambda p: str(p.relative_to(PROJECT_ROOT)))
def test_bat_files_do_not_self_invoke(file_path: Path):
    """A .bat wrapper that calls itself by name (directly, or via "call")
    would recurse instead of handing off to the Python orchestrator."""
    own_name = file_path.name
    text = file_path.read_text(encoding="ascii")
    pattern = re.compile(r"(?:^|[\s&|(])(?:call\s+)?\"?(?:%~dp0)?{0}\"?".format(re.escape(own_name)), re.IGNORECASE)
    lines_calling_self = [line for line in text.splitlines() if pattern.search(line) and not line.strip().startswith("rem")]
    assert lines_calling_self == [], "{0} appears to invoke itself: {1}".format(
        str(file_path.relative_to(PROJECT_ROOT)), lines_calling_self
    )

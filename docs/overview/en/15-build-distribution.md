# Derby — Build and Distribution

## Table of Contents

1. [Why a 32-bit build](#why-a-32-bit-build)
2. [tools/build.py](#toolsbuildpy)
3. [derby.spec (PyInstaller)](#derbyspec-pyinstaller)
4. [installer/derby.iss (Inno Setup)](#installerderbyiss-inno-setup)
5. [tools/build_installer.py](#toolsbuild_installerpy)
6. [tools/make_release.py — the single release command](#toolsmake_releasepy--the-single-release-command)
7. [tools/publish_release.py](#toolspublish_releasepy)
8. [release/version.json shape](#releaseversionjson-shape)
9. [Supporting scripts](#supporting-scripts)
10. [Unconfirmed](#unconfirmed)

## Why a 32-bit build

`tools/build.py`'s module docstring states the build "must run under venv32
(Python 3.8.10 32-bit) — the shipped build targets Windows 7 SP1 32-bit and
64-bit from one 32-bit interpreter/build, so a 64-bit interpreter here would
silently produce a binary that never runs on the 32-bit target." The script
enforces this with `check_32bit_interpreter()`
(`tools/build.py:72-81`, checks `struct.calcsize("P") * 8 == 32`) and aborts
immediately otherwise. `installer/derby.iss` confirms the consequence: it
has no `ArchitecturesAllowed`/`ArchitecturesInstallIn64BitMode` directive
because "the app is built as a 32-bit binary ... so it runs unmodified on
both Windows 7 SP1 32-bit and 64-bit, and on Windows 10 64-bit under WOW64"
(`installer/derby.iss:45-48`). This is also reflected in the recent commit
`93aae94` ("Build Derby as a 32-bit binary to drop the VC++ redist/UCRT
requirement") visible in git history.

## tools/build.py

Dev-time only; wraps the PyInstaller build in `derby.spec`. Steps, in
order (`tools/build.py:main`, lines 184-195):

1. `check_32bit_interpreter()` — aborts if not a 32-bit interpreter.
2. `run_quality_gates()` — `ruff check .`, then `pytest -q` (the full suite,
   including `tests/test_policy.py`); aborts the build on any failure.
3. `run_pyinstaller()` — `python -m PyInstaller --noconfirm --clean derby.spec`.
4. `ensure_ucrt_dlls()` — if `dist/Derby/api-ms-win-crt-runtime-l1-1-0.dll`
   is missing, searches the Windows 10 SDK's UCRT redist folders
   (`UCRT_REDIST_GLOBS`) and copies every DLL found there into `dist/Derby`,
   so the app works on a Windows 7 box that never installed KB2999226. If no
   redist is found, it prints a warning and continues (non-fatal).
5. `check_no_forbidden_dlls()` — walks `dist/Derby` and aborts if any file
   name contains `qtnetwork`, `qtsvg`, `qtwebengine`, or `qt3d`.
6. `report_folder_stats()` — prints file count and total size.
7. `run_frozen_selftest()` — runs `dist/Derby/Derby.exe --selftest` with
   `DERBY_DATA_DIR`/`DERBY_DOCS_DIR` pointed at a fresh temp dir and
   `QT_QPA_PLATFORM=offscreen`; aborts if it doesn't exit 0; prints the
   elapsed time as a "cold-start proxy" (selftest does more work than a
   plain launch, so this is a conservative timing).
8. `print_sha256()` — SHA-256 of `dist/Derby/Derby.exe`.

## derby.spec (PyInstaller)

One-dir (not one-file — "faster startup, easier to inspect/verify"), no
UPX ("a common false-positive trigger for AV on a cafe PC"), windowed
(`console=False`). Key contents (`derby.spec`):

- **Entry script**: `derby/__main__.py` (`derby.spec:84`).
- **Excluded PySide2 modules** (`EXCLUDED_MODULES`, `derby.spec:33-75`):
  `QtWebEngineCore/Widgets/QtWebEngine`, all `Qt3D*`, `QtMultimedia*`,
  `QtQml`, `QtQuick*`, `QtQuickControls2`, `QtNetwork`, `QtSql`,
  `QtCharts`, `QtDataVisualization`, `QtSvg`/`QtSvgWidgets`,
  `QtWebSockets`, `QtPositioning`, `QtLocation`, `QtSensors`,
  `QtSerialPort`, `QtBluetooth`, `QtNfc`, `QtTest`, `QtHelp`,
  `QtDesigner`, `QtXmlPatterns`, `QtRemoteObjects`, `QtScxml`,
  `QtWebChannel`, `QtOpenGL`, `QtPrintSupport`; also `tkinter`, `unittest`,
  `pytest`, `pydoc`. The comment notes `platforms/qwindows`, `imageformats`,
  and `styles` plugins are deliberately **not** excluded — the app needs
  them to run at all.
- **Bundled data** (`datas`, `derby.spec:77-81`): the whole `assets/`
  folder, plus `collect_data_files()` output for `tzdata`,
  `backports.zoneinfo`, `openpyxl`, and `et_xmlfile`.
- **Hidden imports**: `backports.zoneinfo`, `et_xmlfile`,
  `openpyxl.cell._writer`.
- **Version resource**: `version=build_version_info(derby.__version__)`,
  built by `tools/version_info.py` (see below), so `Derby.exe`'s Windows
  file-properties tab shows the right product name/version/copyright.
- **Icon**: `assets/derby.ico`.
- Output: `COLLECT(...)` into a one-dir bundle named `Derby` (i.e.
  `dist/Derby/Derby.exe` plus all dependent files alongside it — this is
  why `resource_path.py`'s `project_root()` resolves to
  `Path(sys.executable).resolve().parent` when frozen, with no `_MEIPASS`
  extraction step).

## installer/derby.iss (Inno Setup)

Compiled with Inno Setup 6 (not 5). Key sections:

- **`[Setup]`**: `AppId` is a fixed GUID, generated once and never meant to
  change (breaking it would break in-place upgrades). Installs to
  `{autopf}\Derby` (Program Files, shared machine, one install).
  `MinVersion=6.1sp1` (Windows 7 SP1 minimum). No architecture directives,
  per the 32-bit rationale above. `PrivilegesRequired=admin` with
  `PrivilegesRequiredOverridesAllowed=commandline` — a real end user still
  gets the normal UAC prompt, but the automated verification in
  `tools/build_installer.py` can pass `/CURRENTUSER` to skip elevation in a
  headless run.
- **`[Languages]`**: English wizard chrome only (`compiler:Default.isl`);
  an Arabic `.isl` is not bundled by Inno Setup 6 by default and the
  project never fetches it (no network access anywhere in the build).
  The app's own UI is already Arabic-only regardless of installer chrome.
- **`[CustomMessages]`**: Arabic text for three specific notices —
  `UninstallDataNotice` (explains that uninstalling never deletes
  `%APPDATA%\Derby` or `Documents\Derby`), `UCRTWarning`, and
  `AddDllDirectoryWarning` (both Windows-7-specific, non-blocking heads-up
  dialogs).
- **`[Files]`**: copies everything from `..\dist\Derby\*` into `{app}`.
- **`[Code]`** (Pascal Script):
  - `IsWindows7()` — checks `GetWindowsVersionEx` for major=6, minor=1.
  - `IsUCRTAvailable()` — checks whether this build's own payload (or the
    system directory, as a fallback) already carries
    `api-ms-win-crt-runtime-l1-1-0.dll`, since the frozen build bundles the
    UCRT forwarder DLLs itself (see `tools/build.py`'s `ensure_ucrt_dlls`).
  - `IsAddDllDirectoryAvailable()` — probes for `AddDllDirectory` on
    `kernel32.dll` via a delay-loaded external import, inside a try/except,
    since the function only exists on Windows 7 once KB2533623 is applied.
  - `InitializeSetup()` — shows the two Windows-7-specific warnings
    (non-blocking; installation proceeds regardless) if either check fails.
  - `InitializeUninstallProgressForm()` — shows `UninstallDataNotice`,
    guarded by `not UninstallSilent()` so an automated `/VERYSILENT`
    uninstall (used by `tools/build_installer.py`'s own verification) never
    blocks on an unattended `MsgBox`.
- No `[UninstallDelete]` entry for `%APPDATA%\Derby` or `Documents\Derby` —
  deliberately, so uninstall never touches user data.

## tools/build_installer.py

Dev-time only. Steps (`tools/build_installer.py:main`):

1. `regenerate_version_include()` — runs `tools/write_installer_version.py`
   to refresh `installer/version.iss` from `derby.__version__`.
2. Looks for `ISCC.exe` (`find_iscc()`, checks PATH then two default
   install locations). If not found, prints where to get Inno Setup 6 and
   the exact manual compile command, and returns exit code `2` (treated
   specially by `tools/make_release.py`, see below) without failing hard.
3. Compiles `installer/derby.iss` → `release/Derby-Setup-<version>.exe`.
4. `verify_installer()`: silently installs into a **temp** directory with
   `/CURRENTUSER /VERYSILENT /SUPPRESSMSGBOXES /NOICONS /DIR=<temp>` (never
   Program Files, never a real shortcut); runs the installed
   `Derby.exe --selftest` with its own sandboxed `DERBY_DATA_DIR`/
   `DERBY_DOCS_DIR` and `QT_QPA_PLATFORM=offscreen`; silently uninstalls via
   `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES`; polls (up to ~5 s) for the
   install directory to become empty (accounting for the uninstaller's
   self-deleting async behavior), and confirms the selftest's own sandboxed
   data directory was untouched by uninstall.
5. `print_checksums()` — SHA-256 of the installer, written to
   `release/SHA256SUMS.txt`.

## tools/make_release.py — the single release command

The project's one command for a full release
(`venv32\Scripts\python.exe tools\make_release.py`, optionally
`--publish [--yes]`). By itself it **never touches git, never pushes,
never makes a network request**; `--publish` is the sole opt-in to any of
that. Pipeline (`tools/make_release.py:main`):

1. `run_quality_gates()` — `ruff check .` then `pytest -q`.
2. `run_build()` — `tools/build.py`.
3. `run_build_installer()` — `tools/build_installer.py`; a `2` exit code
   (ISCC missing) is treated as an abort with a pointer to the manual
   compile command.
4. `write_version_json(version)` — computes the **real** SHA-256 of
   `release/Derby-Setup-<version>.exe` and writes `release/version.json`
   with `version`, `notes` (`"إصدار ديربي {version}"`), `download_url`
   (templated to this repo's GitHub Releases), and `sha256`.
5. `write_public_files(manifest)` — writes `release/public/version.json`
   (same manifest) and `release/public/README.md` (a short placeholder
   explaining the file contains no source code or cafe data) — this is the
   privacy-checked preview of what will be pushed to the `releases` branch.
6. `run_public_files_check()` — runs `tools/check_public_files.py` against
   `release/public/`; aborts on any problem.
7. `print_manual_steps(version)` — prints the exact manual
   commit/push/GitHub-Release steps, or, if `--publish` was passed, runs
   `tools/publish_release.py` (passing `--yes` through if given) and aborts
   if it fails.

## tools/publish_release.py

Dev-time only, never imported by the app, never part of the PyInstaller
build. Uses **only** `git` and `gh` via `subprocess` — no Python networking
library — matching the spirit of CLAUDE.md's "no networking" rule, as an
explicit dev tool the owner runs by hand. It **never switches branches or
touches the main checkout's working tree**: all git work happens in a
separate clone under `build/releases-clone/`.

Preconditions checked by `check_preconditions()` (aborts with a plain
English `PublishError` on the first failure):
- `release/Derby-Setup-<version>.exe`, `release/SHA256SUMS.txt`, and
  `release/public/version.json` all exist.
- The manifest's `version` matches `derby.__version__`.
- The manifest's `sha256` matches the real installer file's hash.
- `tools/check_public_files.check_public_dir()` reports no problems.
- `gh --version` and `gh auth status` both succeed.
- The tag `v<version>` does **not** already exist on
  `Dabash99/derpy_cashier` (refuses to publish the same version twice).

Publish sequence once confirmed (prompted unless `--yes`; `--dry-run`
prints the summary and stops):
1. `clone_or_update_working_copy()` — `gh repo clone` if the clone doesn't
   exist yet, then `_ensure_releases_branch_checked_out()`, which checks
   out the local `releases` branch if present (pulling `--ff-only` if it
   also exists on the remote), checks it out from `origin/releases` if only
   remote, or creates it fresh as an **orphan** branch (no history, no
   source code) if neither exists.
2. `update_working_copy_files(manifest)` — merges this version into
   `releases-history.json` (`merge_history()` replaces any existing row for
   the same version, so retries never duplicate it), rewrites
   `version.json`, and rebuilds `README.md` from `README_TEMPLATE` (download
   link, SHA-256, Windows 7 SP1/10 64-bit requirement, SmartScreen
   "More info → Run anyway" note, and a table of all prior releases).
3. `commit_and_push_if_needed(version)` — skips the commit entirely if
   `git status --porcelain` is empty (idempotent retry after a partial
   failure), otherwise commits `"Release {version}"` and pushes.
4. `create_github_release(version, manifest)` — `gh release create` with
   the installer and `SHA256SUMS.txt` as assets, titled `"Derby {version}"`,
   notes from the manifest's `notes` field.
5. `verify_release(version, manifest)` — `gh release view ... --json
   assets,url` and compares each published asset's size against the local
   file, raising if they differ.

## release/version.json shape

Current real file (`release/version.json`):

```json
{
  "version": "1.2.0",
  "notes": "إصدار ديربي 1.2.0",
  "download_url": "https://github.com/Dabash99/derpy_cashier/releases/download/v1.2.0/Derby-Setup-1.2.0.exe",
  "sha256": "69be4a266ff4a03736d6e499690879e40dd33582da66f52722241226f9c222ca"
}
```

| Field | Meaning |
|---|---|
| `version` | The release version string; must equal `derby.__version__` at publish time (enforced by `tools/publish_release.py:check_preconditions`). |
| `notes` | Short Arabic release note, templated as `"إصدار ديربي {version}"`. |
| `download_url` | Direct link to the installer `.exe` asset on this repo's tagged GitHub Release; must be on an allowed host (`derby/core/updates/version_logic.py:ALLOWED_DOWNLOAD_HOSTS`, referenced from `tools/write_version_json.py`). |
| `sha256` | SHA-256 of the installer `.exe`, recomputed from the real file (never hand-edited) — the only thing Derby's manual "فحص التحديثات" button verifies the download against. |

This exact file (or its `release/public/` copy) is also what
`tools/check_public_files.py` restricts to exactly
`{"version", "notes", "download_url", "sha256"}` keys, scanning `notes` and
`download_url` for anything that looks like a real Windows user path,
`%APPDATA%`, an email address, or a 10+ digit run (a phone number) — see
`tools/check_public_files.py:_SUSPICIOUS_PATTERNS`.

## Supporting scripts

| Script | Role |
|---|---|
| `tools/version_info.py` | Builds the PyInstaller Windows version-info resource (`CompanyName`, `FileDescription`, `FileVersion`, etc.) from `derby.__version__`, consumed by `derby.spec`. |
| `tools/write_installer_version.py` | Writes `installer/version.iss` (`#define MyAppVersion "..."`) from `derby.__version__`; run automatically by `tools/build_installer.py`. |
| `tools/write_version_json.py` | A quick dev-time preview tool that writes `release/version.json` directly (using a placeholder all-zero SHA-256 if no installer has been built yet) — explicitly **not** for real releases; `tools/make_release.py` is the real path. |
| `tools/check_public_files.py` | Privacy guard, usable standalone or as a library (`check_public_dir()`), used by both `make_release.py` and `publish_release.py` against `release/public/` and the `releases` branch clone respectively. |

## Unconfirmed

- `tools/make_installer_images.py`, `tools/make_user_guide_pdf.py`,
  `tools/preview_screens.py`, and `tools/render_assets.py`/`make_icon.py`
  were listed in CLAUDE.md's folder structure but not read in this pass —
  their exact behavior is not documented here.
- The precise PySide2/Qt runtime version bundled (vs. the 5.15.2.1 pin
  stated in CLAUDE.md) was not independently verified against a
  requirements/lock file.
- `installer/redist/` contents were not inspected.

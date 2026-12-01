"""The single release command for Derby: prompts for the new version,
bumps it everywhere it is hard-coded, runs the full build + installer
pipeline (tools/make_release.py, without --publish), commits that bump
to master, pushes it, then publishes the GitHub Release + update
manifest (tools/publish_release.py). release.bat is the thin wrapper
that locates venv32 and calls this script -- see it for why a 32-bit
interpreter is mandatory (tools/build.py enforces it transitively via
tools/make_release.py anyway, but this script checks it first, before
touching anything, so a wrong interpreter fails fast with a clear
message instead of halfway through a build).

This script is the only place in the project that pushes to `master`
or creates a release commit -- tools/make_release.py never touches git
at all, and tools/publish_release.py only ever touches a separate
clone under build/releases-clone/ plus GitHub via `gh`. Never a force-
push, never a history rewrite, never an amend: a release that fails
after the commit is pushed is reported, not undone.

Order of operations:
  1. Preflight (changes nothing): 32-bit interpreter, git/gh/ISCC.exe
     present, gh authenticated, branch is master, origin is this repo,
     working tree clean (or confirmed to include as part of the
     release commit), local master not behind origin/master.
  2. Resolve the new version: CLI arg, or prompt (re-prompting on
     invalid input) -- strictly greater than both derby.__version__
     and the locally published release/version.json, and not already
     tagged locally or on origin.
  3. One-screen summary + final confirmation (skipped with --yes).
  4. Bump the version everywhere it is hard-coded (derby/__init__.py,
     pyproject.toml, installer/version.iss via
     tools/write_installer_version.py, and the two places
     README.md/docs/overview state the current version) -- the
     original text of every file touched is kept in memory and
     restored verbatim on any failure before the release commit.
  5. tools/make_release.py (quality gates, PyInstaller build, Inno
     Setup installer + verification, release/version.json,
     release/public/, tools/check_public_files.py) -- *without*
     --publish, since publishing happens only after master is pushed
     (see below).
  6. --dry-run stops here and restores every bumped file -- nothing
     was committed, pushed, or published.
  7. Commit the version bump (git add -f release/version.json since
     release/ is otherwise gitignored) -- plus every other change in
     the working tree if step 1 confirmed including them -- then push
     to origin/master. A failure here restores the bumped files (the
     commit never happened) or, if the commit itself succeeded but the
     push failed, leaves it in place for the owner to push by hand.
  8. tools/publish_release.py --yes (the final confirmation already
     covered this). A failure here is reported as "partially done":
     master is already pushed, re-run publish_release.py to retry.

Usage (always via release.bat, which locates venv32 for you):
    release.bat
    release.bat 1.3.0
    release.bat 1.3.0 /y
    release.bat /dry-run

Direct (must already be venv32):
    venv32\\Scripts\\python.exe tools\\release.py [version] [--dry-run] [--yes]
"""
from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
TOOLS_DIR = PROJECT_ROOT / "tools"
RELEASE_DIR = PROJECT_ROOT / "release"
REPO = "Dabash99/derpy_cashier"
REQUIRED_BRANCH = "master"

sys.path.insert(0, str(PROJECT_ROOT))

import derby  # noqa: E402
from derby.core.updates import version_logic  # noqa: E402

VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")


class ReleaseError(RuntimeError):
    """A plain English message -- never a raw traceback, caught by main()
    to decide whether to restore the in-memory file backups."""


def _run(args, **kwargs):
    print("+ {0}".format(" ".join(str(a) for a in args)))
    return subprocess.run(args, cwd=str(PROJECT_ROOT), **kwargs)


def _abort(message: str) -> None:
    """Only for use BEFORE anything has been modified (preflight, version
    resolution, the final confirmation) -- nothing to restore yet."""
    print("RELEASE ABORTED: {0}".format(message))
    sys.exit(1)


def _normalize_argv(argv):
    """release.bat forwards Windows-style /flags -- translate the ones we
    accept into argparse's --flags so both `release.bat 1.3.0 /y` and
    `tools/release.py 1.3.0 --yes` work."""
    mapping = {"/dry-run": "--dry-run", "/dryrun": "--dry-run", "/y": "--yes", "/yes": "--yes"}
    return [mapping.get(token, token) for token in argv]


# ---------------------------------------------------------------------------
# 1. Preflight -- read-only, aborts loudly on the first failing check.
# ---------------------------------------------------------------------------


def check_interpreter() -> None:
    bits = struct.calcsize("P") * 8
    if bits != 32 or sys.version_info[:2] != (3, 8):
        _abort(
            "this must run under the 32-bit venv32 interpreter (Python 3.8.10 32-bit), "
            "but the running interpreter ({0}) is {1}-bit Python {2}. Use release.bat, which "
            "locates venv32 automatically.".format(PYTHON, bits, ".".join(map(str, sys.version_info[:3])))
        )
    print("Confirmed: running under the 32-bit interpreter ({0}).".format(PYTHON))


def check_git_gh_iscc() -> None:
    import shutil

    if shutil.which("git") is None:
        _abort("git was not found on PATH.")

    gh_version = _run(["gh", "--version"], capture_output=True, text=True)
    if gh_version.returncode != 0:
        _abort("gh (GitHub CLI) is not installed or not working -- get it from https://cli.github.com then run: gh auth login")

    gh_auth = _run(["gh", "auth", "status"], capture_output=True, text=True)
    if gh_auth.returncode != 0:
        _abort("Not logged in to gh -- run: gh auth login")

    sys.path.insert(0, str(TOOLS_DIR))
    import build_installer

    if build_installer.find_iscc() is None:
        _abort("ISCC.exe (Inno Setup 6) was not found -- get it from https://jrsoftware.org/isdl.php")

    print("Confirmed: git, gh (authenticated), and Inno Setup 6 (ISCC.exe) are all available.")


def check_branch_and_remote() -> None:
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True).stdout.strip()
    if branch != REQUIRED_BRANCH:
        _abort(
            "current branch is {0!r}, not {1!r} -- switch to {1} before releasing "
            "(nothing was pushed).".format(branch, REQUIRED_BRANCH)
        )

    remote_url = _run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    if REPO not in remote_url:
        _abort("origin ({0}) does not point at {1}".format(remote_url, REPO))

    print("Confirmed: on branch {0}, origin is {1}.".format(REQUIRED_BRANCH, REPO))


def check_clean_tree(auto_yes: bool) -> bool:
    """Returns True if there are (now-approved) uncommitted changes to fold
    into the release commit, False if the tree was already clean."""
    status = _run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout
    if not status.strip():
        print("Confirmed: working tree is clean.")
        return False

    print("Uncommitted changes:")
    print(status)
    if auto_yes:
        print("/y given -- including these changes in the release commit.")
        return True

    answer = input("Commit all of them as part of this release? (y/N): ").strip().lower()
    if answer != "y":
        _abort("working tree is not clean and the changes were not approved for inclusion -- nothing was done.")
    return True


def check_not_behind_origin() -> None:
    fetch = _run(["git", "fetch", "origin", "--tags"])
    if fetch.returncode != 0:
        _abort("git fetch origin failed.")

    behind = _run(
        ["git", "rev-list", "--count", "HEAD..origin/{0}".format(REQUIRED_BRANCH)],
        capture_output=True,
        text=True,
    )
    count = behind.stdout.strip()
    if count != "0":
        _abort(
            "local {0} is {1} commit(s) behind origin/{0} -- pull/merge first "
            "(never force-pushed automatically).".format(REQUIRED_BRANCH, count)
        )
    print("Confirmed: local {0} is not behind origin/{0}.".format(REQUIRED_BRANCH))


# ---------------------------------------------------------------------------
# 2. Version resolution.
# ---------------------------------------------------------------------------


def _read_local_manifest_version():
    path = RELEASE_DIR / "version.json"
    if not path.exists():
        return None
    import json

    try:
        return json.loads(path.read_text(encoding="utf-8")).get("version")
    except (ValueError, OSError):
        return None


def _validate_version(candidate: str, current: str, published) -> "str | None":
    """Returns an error message, or None if `candidate` is acceptable."""
    if not VERSION_PATTERN.match(candidate):
        return "must be MAJOR.MINOR.PATCH digits, e.g. 1.3.0"
    if not version_logic.is_newer(current, candidate):
        return "must be strictly greater than the current version ({0})".format(current)
    if published and not version_logic.is_newer(published, candidate):
        return "must be strictly greater than the last published manifest version ({0})".format(published)
    return None


def _tag_exists(version: str) -> bool:
    tag = "v{0}".format(version)
    local = _run(["git", "tag", "-l", tag], capture_output=True, text=True).stdout.strip()
    if local:
        return True
    remote = _run(
        ["git", "ls-remote", "--tags", "origin", "refs/tags/{0}".format(tag)], capture_output=True, text=True
    ).stdout.strip()
    return bool(remote)


def resolve_version(cli_version) -> str:
    current = derby.__version__
    published = _read_local_manifest_version()
    print("Current version: {0}".format(current))
    if published:
        print("Last published manifest version: {0}".format(published))

    if cli_version is not None:
        error = _validate_version(cli_version, current, published)
        if error:
            _abort("invalid version {0!r}: {1}".format(cli_version, error))
        candidate = cli_version
    else:
        while True:
            candidate = input("Enter the new version (e.g. 1.3.0): ").strip()
            error = _validate_version(candidate, current, published)
            if error:
                print("Invalid version: {0}".format(error))
                continue
            break

    if _tag_exists(candidate):
        _abort("tag v{0} already exists (locally or on origin) -- a version can only be released once.".format(candidate))
    return candidate


# ---------------------------------------------------------------------------
# 3. Summary + final confirmation.
# ---------------------------------------------------------------------------


def show_summary(version: str, dry_run: bool, including_dirty: bool) -> None:
    print()
    print("=" * 70)
    print("Derby release summary")
    print("=" * 70)
    print("  New version:  v{0}  (current: {1})".format(version, derby.__version__))
    print("  Branch:       {0}".format(REQUIRED_BRANCH))
    print("  Repository:   {0}".format(REPO))
    if including_dirty:
        print("  Note:         uncommitted changes will be folded into the release commit.")
    if dry_run:
        print("  Mode:         DRY RUN -- build + installer only, nothing committed, pushed, or published.")
    else:
        print("  Will publish: Derby-Setup-{0}.exe + SHA256SUMS.txt as GitHub Release v{0}".format(version))
        print("                version.json/README.md/releases-history.json on the orphan 'releases' branch")
        print("  Will push:    the version bump commit to origin/{0}".format(REQUIRED_BRANCH))
    print("=" * 70)
    print()


def confirm_or_abort(version: str, auto_yes: bool) -> None:
    if auto_yes:
        return
    answer = input("Publish release v{0} and push to master? (y/N): ".format(version)).strip().lower()
    if answer != "y":
        _abort("not confirmed -- nothing was done.")


# ---------------------------------------------------------------------------
# 4. Bump the version everywhere it is hard-coded.
# ---------------------------------------------------------------------------


def _bump_file(path: Path, backups: dict, substitutions) -> None:
    """substitutions: list of (pattern, replacement, flags). Backs up the
    file's original text the first time it is touched; raises ReleaseError
    if any pattern fails to match (better a loud failure here than a
    silently stale version string somewhere)."""
    if path not in backups:
        backups[path] = path.read_text(encoding="utf-8")
    text = backups[path]
    for pattern, replacement, flags in substitutions:
        new_text, count = re.subn(pattern, replacement, text, flags=flags)
        if count == 0:
            raise ReleaseError(
                "version pattern not found while bumping {0}: {1!r}".format(
                    path.relative_to(PROJECT_ROOT), pattern
                )
            )
        text = new_text
    path.write_text(text, encoding="utf-8")


def bump_version_everywhere(new_version: str) -> dict:
    old = re.escape(derby.__version__)
    backups = {}

    _bump_file(
        PROJECT_ROOT / "derby" / "__init__.py",
        backups,
        [(r'__version__ = "{0}"'.format(old), '__version__ = "{0}"'.format(new_version), 0)],
    )
    _bump_file(
        PROJECT_ROOT / "pyproject.toml",
        backups,
        [(r'^version = "{0}"'.format(old), 'version = "{0}"'.format(new_version), re.MULTILINE)],
    )
    _bump_file(
        PROJECT_ROOT / "README.md",
        backups,
        [
            (r"badge/version-{0}-orange".format(old), "badge/version-{0}-orange".format(new_version), 0),
            (r"Current version: \*\*{0}\*\*".format(old), "Current version: **{0}**".format(new_version), 0),
        ],
    )
    for lang, label in (("ar", "الإصدار الحالي"), ("en", "Current version")):
        path = PROJECT_ROOT / "docs" / "overview" / lang / "01-overview-and-architecture.md"
        _bump_file(
            path,
            backups,
            [(r"(\| {0} \| `){1}(`)".format(re.escape(label), old), r"\g<1>{0}\g<2>".format(new_version), 0)],
        )

    # installer/version.iss: regenerate via the existing tool rather than
    # hand-editing it (tools/build_installer.py would overwrite it anyway).
    version_iss_path = PROJECT_ROOT / "installer" / "version.iss"
    if version_iss_path not in backups:
        backups[version_iss_path] = version_iss_path.read_text(encoding="utf-8")
    result = _run([PYTHON, str(TOOLS_DIR / "write_installer_version.py")])
    if result.returncode != 0:
        raise ReleaseError("tools/write_installer_version.py failed")

    print("Bumped {0} -> {1} in {2} file(s).".format(derby.__version__, new_version, len(backups)))
    return backups


def restore_backups(backups: dict) -> None:
    for path, text in backups.items():
        path.write_text(text, encoding="utf-8")
    print("Restored {0} file(s) to their original contents.".format(len(backups)))


# ---------------------------------------------------------------------------
# 5/6. Build via tools/make_release.py (never --publish here -- see module
# docstring for why publishing waits until after master is pushed).
# ---------------------------------------------------------------------------


def run_make_release() -> None:
    result = _run([PYTHON, str(TOOLS_DIR / "make_release.py")])
    if result.returncode != 0:
        raise ReleaseError("tools/make_release.py failed -- see its output above")


# ---------------------------------------------------------------------------
# 7. Commit the version bump and push to master.
# ---------------------------------------------------------------------------


def commit_release(version: str, including_dirty: bool) -> None:
    bumped_paths = [
        "derby/__init__.py",
        "pyproject.toml",
        "README.md",
        "docs/overview/ar/01-overview-and-architecture.md",
        "docs/overview/en/01-overview-and-architecture.md",
        "installer/version.iss",
    ]

    add = _run(["git", "add", "-A"] if including_dirty else ["git", "add"] + bumped_paths)
    if add.returncode != 0:
        raise ReleaseError("git add failed")

    # release/ is gitignored except version.json, which the project commits
    # deliberately (see CLAUDE.md's folder structure notes) -- needs -f.
    add_release_json = _run(["git", "add", "-f", "release/version.json"])
    if add_release_json.returncode != 0:
        raise ReleaseError("git add -f release/version.json failed")

    status = _run(["git", "status", "--porcelain"], capture_output=True, text=True)
    if not status.stdout.strip():
        raise ReleaseError("nothing staged for the release commit -- this should not happen; aborting rather than guessing")

    commit = _run(["git", "commit", "-m", "Release v{0}".format(version)])
    if commit.returncode != 0:
        raise ReleaseError("git commit failed")


def push_master() -> None:
    result = _run(["git", "push", "origin", REQUIRED_BRANCH])
    if result.returncode != 0:
        raise ReleaseError(
            "git push origin {0} failed -- the release commit is saved locally; fix the push "
            "and re-run it by hand (never force-push).".format(REQUIRED_BRANCH)
        )


# ---------------------------------------------------------------------------
# 8. Publish (GitHub Release + update manifest).
# ---------------------------------------------------------------------------


def run_publish() -> None:
    result = _run([PYTHON, str(TOOLS_DIR / "publish_release.py"), "--yes"])
    if result.returncode != 0:
        raise ReleaseError(
            "tools/publish_release.py failed -- master is already pushed; re-run "
            "venv32\\Scripts\\python.exe tools\\publish_release.py --yes to retry (it is safe to re-run)."
        )


def print_success(version: str) -> None:
    print()
    print("=" * 70)
    print("Released v{0} successfully.".format(version))
    print("  Pushed to origin/{0}".format(REQUIRED_BRANCH))
    print("  GitHub Release: https://github.com/{0}/releases/tag/v{1}".format(REPO, version))
    print("  Update manifest: https://raw.githubusercontent.com/{0}/releases/version.json".format(REPO))
    print("=" * 70)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", nargs="?", default=None, help="e.g. 1.3.0 (omit to be prompted)")
    parser.add_argument("--dry-run", action="store_true", help="build and verify the installer only; publish/push/commit nothing")
    parser.add_argument("--yes", action="store_true", help="skip every confirmation prompt (for unattended runs)")
    args = parser.parse_args(_normalize_argv(argv if argv is not None else sys.argv[1:]))

    check_interpreter()
    check_git_gh_iscc()
    check_branch_and_remote()
    including_dirty = check_clean_tree(args.yes)
    check_not_behind_origin()

    version = resolve_version(args.version)

    show_summary(version, args.dry_run, including_dirty)
    confirm_or_abort(version, args.yes)

    backups = {}
    committed = False
    try:
        backups = bump_version_everywhere(version)

        version_json_path = RELEASE_DIR / "version.json"
        if version_json_path.exists():
            backups.setdefault(version_json_path, version_json_path.read_text(encoding="utf-8"))

        run_make_release()

        if args.dry_run:
            restore_backups(backups)
            print()
            print("DRY RUN complete for v{0}: build and installer verified, nothing committed, "
                  "pushed, or published -- every touched file was restored.".format(version))
            return 0

        commit_release(version, including_dirty)
        committed = True
        push_master()
    except ReleaseError as error:
        print("RELEASE ABORTED: {0}".format(error))
        if committed:
            print("The release commit was already made -- fix the issue above and push/retry by "
                  "hand; files were NOT reverted (no destructive git commands are run on a commit "
                  "that already exists).")
        else:
            _run(["git", "reset"])  # unstage only -- never touches the working tree or history
            restore_backups(backups)
            print("Nothing was committed or pushed.")
        return 1

    try:
        run_publish()
    except ReleaseError as error:
        print("RELEASE PARTIALLY DONE: {0}".format(error))
        return 1

    print_success(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Networking & the Update Check

Derby is offline by design (`CLAUDE.md` hard constraint #1). This
document traces the single outbound request the app can ever make, and
gives the grep evidence that no other networking exists in `derby/`.

## Table of Contents
- [1. The one outbound request](#1-the-one-outbound-request-derbycoreupdatesupdate_checkpy)
- [2. Confirmed: networking stays confined](#2-confirmed-networking-stays-confined)
- [3. Sequence diagram — update-check flow](#3-sequence-diagram--update-check-flow)
- [4. Unconfirmed](#4-unconfirmed)

## 1. The one outbound request (`derby/core/updates/update_check.py`)

### Trigger

Only ever started by the owner clicking "فحص التحديثات" in Settings.
`UpdateCheckPanel._on_check_clicked()`
(`derby/features/settings/update_check_panel.py`) is the sole caller
that constructs an `UpdateCheckWorker` and calls `.start()`. There is
no scheduler, no timer, and no app-startup call anywhere in
`update_check.py` or `update_check_panel.py` — the module's own
docstring states this ("It is only ever triggered by the owner
clicking ... — never automatically").

### Endpoint / method

- **URL**: `derby.core.updates.version_logic.DEFAULT_UPDATE_MANIFEST_URL`
  = `https://raw.githubusercontent.com/Dabash99/derpy_cashier/releases/version.json`
  — a `version.json` manifest published on an orphan `releases` branch
  of the same GitHub repo (never source code), per
  `tools/publish_release.py`'s description in `CLAUDE.md`. `settings_repo`
  has an `update_manifest_url` key seeded with this same default (see
  `10-settings.md`), but it is **not actually settings-configurable
  today**: `update_check_panel.py` always constructs `UpdateCheckWorker`
  with the hardcoded `DEFAULT_UPDATE_MANIFEST_URL` constant, never by
  reading `settings_repo`'s value — confirmed by reading the panel in
  full, not just the comment in `version_logic.py` that implies
  otherwise.
- **Method**: plain `GET` via `urllib.request.Request` +
  `urllib.request.urlopen()` (`update_check.py:_fetch_manifest_text()`),
  with a custom `User-Agent: Derby-Update-Check` header.
- **Scheme enforcement**: `_fetch_manifest_text()` raises `ValueError`
  up front if `urlparse(url).scheme != "https"` — an `http://` manifest
  URL is rejected before any request is attempted.
- **Timeout**: `TIMEOUT_SECONDS = 5`, passed to `urlopen(..., timeout=5)`.
  No retries.
- **Threading**: the whole fetch+parse runs on `UpdateCheckWorker`
  (`QThread.run()`), off the UI thread, so a slow/dead connection never
  freezes the app.

### What it parses (`derby/core/updates/version_logic.py`)

`parse_manifest(raw_json)` — pure, no I/O, independently unit-testable:
1. `json.loads()` the response body; `JSONDecodeError`/`TypeError` →
   `ManifestError("invalid JSON")`.
2. Must be a JSON object (dict), else `ManifestError`.
3. Must contain all four string fields `version`, `notes`,
   `download_url`, `sha256`; a missing or non-string field →
   `ManifestError("missing or invalid field: ...")`.
4. `version` must parse as `parse_version()` (dot-separated integers,
   e.g. `"1.10.0"` → `(1, 10, 0)`); a non-numeric part → `ManifestError`.
5. `download_url` must pass `is_allowed_download_url()` — scheme
   `https` AND hostname in `ALLOWED_DOWNLOAD_HOSTS = ("github.com",
   "objects.githubusercontent.com", "raw.githubusercontent.com")`; any
   other host (even a valid HTTPS URL) → `ManifestError`.
6. `sha256` must match `^[0-9a-f]{64}$` (exactly 64 lowercase hex
   chars) → otherwise `ManifestError`.

Version comparison: `is_newer(current, candidate)` = tuple-compares
`parse_version(candidate) > parse_version(current)` — so a candidate
with a different number of version segments than the current version
still compares correctly as a Python tuple comparison (e.g. `(1, 2) <
(1, 2, 1)`), though a malformed string (non-digit segment) raises
`ValueError` rather than comparing.

### Every branch traced (`UpdateCheckWorker.run()`)

```
try: fetch manifest text
  except ssl.SSLError                     -> failed("ssl")
  except (URLError, socket.timeout,
          OSError, ValueError)            -> failed("offline")
try: parse_manifest(raw_text)
  except ManifestError                    -> failed("invalid")
else:
  up_to_date = not is_newer(derby.__version__, manifest["version"])
  succeeded(UpdateCheckResult(up_to_date, version, notes,
                               download_url, sha256))
```

- **`ValueError`** is caught in the *offline* branch, not a separate
  one — this covers `_fetch_manifest_text()`'s own
  `raise ValueError(...)` for a non-https manifest URL, folded in with
  genuine connectivity failures.
- **Malformed JSON manifest** (bad JSON, missing field, bad version
  string, disallowed download host, bad sha256 shape) all fall under
  the single `"invalid"` category via `ManifestError` — the panel does
  not distinguish *why* the manifest was invalid, just that it was.

### UI outcomes (`UpdateCheckPanel`)

- **Success, up to date** (`result.up_to_date`): shows
  `ar.UPDATE_CHECK_UP_TO_DATE`; audit-logs
  `audit_repo.log(conn, "update_check", details="up_to_date")`.
- **Success, newer version available**: shows "new version X available"
  + release notes + the SHA-256 (as text, for the owner to verify
  manually after downloading); if `is_allowed_download_url(download_url)`
  is true (re-checked here, not just trusted from the parse step), the
  "افتح صفحة التنزيل" button is shown — clicking it calls
  `webbrowser.open(self._download_url)` (opens the owner's **own**
  browser to a page; the app itself still issues no further request).
  Audit-logs `details="new_version:<version>"`.
- **Failure** (`_on_failed(category)`): maps `FAILURE_OFFLINE` /
  `FAILURE_SSL` / `FAILURE_INVALID` to
  `UPDATE_CHECK_FAILED_OFFLINE` / `_FAILED_SSL` / `_FAILED_INVALID_RESPONSE`
  Arabic messages (unknown category falls back to the offline message);
  audit-logs `details="failed:<category>"`.
- Either way, the check button is re-enabled
  (`self._check_button.setEnabled(True)`) so the owner can retry
  immediately.
- No download is ever performed by the app itself — the "open download
  page" button only opens the *page* in a real browser; fetching and
  running the installer is entirely the owner's manual action outside
  Derby.

## 2. Confirmed: networking stays confined

Evidence gathered by grepping the whole `derby/` package tree (not
just the files read for this doc):

**`urllib.request` appears in exactly one file:**

```
$ grep -rl "urllib\.request" derby/
derby/core/updates/update_check.py
```

No other file imports or references `urllib.request`. (`urllib.parse`
is used elsewhere — e.g. `whatsapp.py`'s `quote()` — but that's pure
string encoding, no network I/O; `tests/test_policy.py`'s
`test_urllib_parse_is_allowed_but_not_urllib_request_outside_update_check`
asserts exactly this split.)

**No `QtNetwork`, raw sockets, or HTTP client libraries anywhere:**

```
$ grep -rl "import (socket|ssl|http|requests)|QtNetwork" derby/
<no matches>
```

(`update_check.py` itself imports `socket` and `ssl`, but only to
*catch* `socket.timeout`/`ssl.SSLError` raised by `urllib.request`
under the hood — it opens no socket directly.)

**`whatsapp.py` never makes an HTTP request itself** — confirmed by
reading `derby/core/integrations/whatsapp.py` in full (see
`docs/overview/en/09-closing-backup-reports.md` §6 for the exact
branch-by-branch trace): every code path either calls
`os.startfile(whatsapp_url)` (hands off a `whatsapp://` URL to the OS's
registered WhatsApp Desktop handler), `webbrowser.open(wa_me_url)`
(hands off an `https://wa.me/...` URL to the owner's own default
browser), or copies text to the clipboard. There is no
`urllib`/`socket`/`http.client` import in the file at all.

**`os.startfile`/`webbrowser` confinement — grep result, with one
correction to `CLAUDE.md`'s prose:**

```
$ grep -rn "os\.startfile|webbrowser\.open" derby/
derby/core/integrations/whatsapp.py:102   os.startfile(url)              # whatsapp:// hand-off
derby/core/integrations/whatsapp.py:104   webbrowser.open(build_web_url(...))
derby/features/closing/backups_list_dialog.py:117   os.startfile(str(folder))   # local backup folder
derby/features/reports/export_panel.py:113   os.startfile(str(self._last_folder))  # local export folder
derby/features/settings/about_panel.py:68   os.startfile(str(folder))   # (local folder; see note)
derby/features/settings/update_check_panel.py:100   webbrowser.open(self._download_url)  # opens download page
```

`CLAUDE.md`'s hard-constraint prose names only three files as allowed
(`whatsapp.py`, `update_check_panel.py`, `export_panel.py`). The
**actual enforced policy**, `tests/test_policy.py`'s
`ALLOWED_STARTFILE_OR_BROWSER_FILES` set, lists **five**: those three
plus `derby/features/settings/about_panel.py` and
`derby/features/closing/backups_list_dialog.py` — both commented in
the test as opening a local folder (the same safety class as
`export_panel.py`'s "open containing export folder" button), never a
network call. This is a **documentation gap, not a behavioral risk**:
the test (`test_startfile_and_webbrowser_confined_to_allowed_files`)
is the actual guard, both added files use `os.startfile` on a local
path exactly like the already-allowed ones, and all five uses were
individually inspected above — none makes a network request. Still,
`CLAUDE.md`'s own text is stale relative to its own test and should
probably be updated to name all five files explicitly.

## 3. Sequence diagram — update-check flow

```mermaid
sequenceDiagram
    participant Owner
    participant Panel as UpdateCheckPanel
    participant Worker as UpdateCheckWorker (QThread)
    participant Logic as version_logic.py
    participant Server as raw.githubusercontent.com

    Owner->>Panel: click "فحص التحديثات"
    Panel->>Worker: start()
    Worker->>Server: GET version.json (https, 5s timeout,\nUser-Agent: Derby-Update-Check)

    alt network/SSL/offline failure
        Server--xWorker: timeout / URLError / SSLError
        Worker->>Panel: failed("offline" | "ssl")
        Panel->>Owner: show Arabic failure message
        Panel->>Panel: audit_repo.log("update_check", "failed:<category>")
    else manifest received
        Server->>Worker: 200 OK + JSON body
        Worker->>Logic: parse_manifest(raw_text)
        alt malformed manifest
            Logic--xWorker: ManifestError
            Worker->>Panel: failed("invalid")
            Panel->>Owner: show "invalid response" message
            Panel->>Panel: audit_repo.log("update_check", "failed:invalid")
        else manifest valid
            Logic->>Worker: {version, notes, download_url, sha256}
            Worker->>Logic: is_newer(derby.__version__, version)
            alt up to date
                Worker->>Panel: succeeded(up_to_date=True)
                Panel->>Owner: show "up to date"
                Panel->>Panel: audit_repo.log("update_check", "up_to_date")
            else newer version exists
                Worker->>Panel: succeeded(up_to_date=False, version, notes,\ndownload_url, sha256)
                Panel->>Panel: re-check is_allowed_download_url(download_url)
                Panel->>Owner: show version + notes + sha256,\nshow "open download page" button
                Panel->>Panel: audit_repo.log("update_check", "new_version:<version>")
                opt owner clicks "open download page"
                    Owner->>Panel: click
                    Panel->>Owner: webbrowser.open(download_url)\n(owner's own browser, not Derby)
                end
            end
        end
    end
```

## 4. Unconfirmed

- `CLAUDE.md`'s hard-constraint list of files allowed to use
  `os.startfile`/`webbrowser.open` (three names) does not match the
  actual enforced test allow-list (five names) — see §2. Treated here
  as a documentation discrepancy in `CLAUDE.md` itself, not a code
  defect; the extra two files (`about_panel.py`,
  `backups_list_dialog.py`) were individually confirmed to only open
  local folders.
- Whether anything downstream of a successful "new version available"
  result ever fetches/verifies the `sha256` automatically was not
  found — the panel only *displays* the SHA-256 as text next to the
  notes; verifying the downloaded installer against it appears to be
  a manual step for the owner, but no code path that performs or
  prompts for that verification was located in the files read.

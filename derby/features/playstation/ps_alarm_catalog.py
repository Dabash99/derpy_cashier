"""Catalog of sound files the PlayStation prepaid alarm can play: the
ones shipped under assets/alarm (bundled with the app, see derby.spec
and installer/derby.iss -- the whole assets/ folder is bundled/installed
wholesale, so assets/alarm needs no special-casing there) plus any file
the owner has browsed in from their own PC/USB stick.

A browsed-in file is COPIED into %APPDATA%\\Derby\\alarms\\ (via
derby.core.utils.paths.app_data_dir -- this module never computes
%APPDATA% itself, same convention as derby/features/menu/images.py and
derby/features/expenses/receipts.py) so the chosen alarm keeps working
even if the original file or USB stick is gone later.

Keys stored in the ps_alarm_sound setting are prefixed with "bundled:"
or "custom:" plus the file's own name, so a bundled file and a
same-named custom one can never be confused with each other.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import List, NamedTuple, Optional, Union

from derby.core.utils.paths import app_data_dir
from derby.core.utils.resource_path import resource_path

SUPPORTED_EXTENSIONS = (".wav", ".mp3", ".wma")
FILE_DIALOG_FILTER = "Audio (*.wav *.mp3 *.wma)"

_BUNDLED_PREFIX = "bundled:"
_CUSTOM_PREFIX = "custom:"


class AlarmSoundOption(NamedTuple):
    key: str
    display_name: str
    path: Path


def bundled_alarm_dir() -> Path:
    return resource_path("assets", "alarm")


def alarms_dir() -> Path:
    folder = app_data_dir() / "alarms"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def _friendly_name(path: Path) -> str:
    """A readable label for the combo box -- not the raw filename: drops
    the extension and turns "-"/"_" separators into spaces."""
    cleaned = path.stem.replace("_", " ").replace("-", " ")
    cleaned = " ".join(cleaned.split())
    return cleaned or path.name


def _list_dir(folder: Path, prefix: str) -> List[AlarmSoundOption]:
    if not folder.exists():
        return []
    options = []
    for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if path.is_file() and _is_supported(path):
            options.append(AlarmSoundOption(key=prefix + path.name, display_name=_friendly_name(path), path=path))
    return options


def list_bundled_sounds() -> List[AlarmSoundOption]:
    return _list_dir(bundled_alarm_dir(), _BUNDLED_PREFIX)


def list_custom_sounds() -> List[AlarmSoundOption]:
    return _list_dir(alarms_dir(), _CUSTOM_PREFIX)


def list_all_sounds() -> List[AlarmSoundOption]:
    return list_bundled_sounds() + list_custom_sounds()


def default_sound_key() -> Optional[str]:
    """The first/best bundled sound -- alphabetical by filename is the
    simplest deterministic rule, and there are only ever a handful of
    bundled files."""
    bundled = list_bundled_sounds()
    return bundled[0].key if bundled else None


def default_bundled_path() -> Optional[Path]:
    bundled = list_bundled_sounds()
    return bundled[0].path if bundled else None


def resolve_sound_path(key: Optional[str]) -> Optional[Path]:
    """Returns the file for a stored ps_alarm_sound key, or None if that
    key is empty/unknown/its file has gone missing -- the caller
    (ps_alarm_sound.play_alarm) falls back to the bundled default and
    then to a beep in that case."""
    if not key:
        return None
    for option in list_all_sounds():
        if option.key == key:
            return option.path if option.path.exists() else None
    return None


def import_custom_sound(source_path: Union[str, Path]) -> AlarmSoundOption:
    """Copies a browsed-in file into %APPDATA%\\Derby\\alarms\\, giving it
    a unique name if one already exists there, and returns the option to
    remember as the owner's chosen sound (settings_repo "ps_alarm_sound").
    """
    source = Path(source_path)
    destination_folder = alarms_dir()
    destination = destination_folder / source.name
    counter = 1
    while destination.exists():
        destination = destination_folder / "{0}_{1}{2}".format(source.stem, counter, source.suffix)
        counter += 1
    shutil.copyfile(str(source), str(destination))
    return AlarmSoundOption(key=_CUSTOM_PREFIX + destination.name, display_name=_friendly_name(destination), path=destination)

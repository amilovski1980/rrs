"""Version affichée de l'application.

En production, le fichier VERSION est substitué par git archive
(``$Format:%cs$-$Format:%h$``). En développement, on lit le commit courant
et on ajoute ``-dirty`` si des fichiers ne sont pas encore commités.
"""
from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=3,
        check=False,
    )
    return (result.stdout or "").strip()


@lru_cache(maxsize=1)
def get_version() -> str:
    try:
        raw = VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        raw = ""
    if raw and "$Format" not in raw:
        return raw
    try:
        sha = _git("rev-parse", "--short", "HEAD")
        date = _git("show", "-s", "--format=%cs", "HEAD")
        if sha:
            dirty = subprocess.run(
                ["git", "diff", "--quiet", "--ignore-submodules"],
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            ).returncode != 0
            return f"V{date}-{sha}{'-dirty' if dirty else ''}"
    except (OSError, subprocess.SubprocessError):
        pass
    return raw if raw and "$Format" not in raw else "Vdev"


APP_VERSION = get_version()

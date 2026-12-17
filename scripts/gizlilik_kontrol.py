#!/usr/bin/env python3
"""KVKK guard: stops real documents or real-looking personal data from entering the repository.

Usage:
  gizlilik_kontrol.py            -> checks staged files (pre-commit)
  gizlilik_kontrol.py --tum      -> checks all tracked and untracked files in the working directory
  gizlilik_kontrol.py --dal X    -> checks the files changed between main and branch X
Exit code 1 means a violation.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

# Document/image files are only allowed in these folders
BELGE_IZINLI = ("sablonlar/", "veri/sentetik/", "tests/fixtures/", "docs/")
BELGE_UZANTI = {".pdf", ".docx", ".doc", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".xlsx", ".xls"}
# Synthetic T.C. numbers are only allowed under these folders
TC_IZINLI = ("tests/", "veri/sentetik/", "scripts/gizlilik_kontrol.py")
TC_DESEN = re.compile(r"(?<![0-9A-Za-z])[1-9]\d{10}(?![0-9A-Za-z])")
# Kilit dosyaları hash dizileri içerir; T.C. taraması yapılmaz
TARANMAYAN = ("uv.lock", "package-lock.json", "pnpm-lock.yaml")


def tc_gecerli(s: str) -> bool:
    d = [int(c) for c in s]
    if d[0] == 0:
        return False
    on = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    return on == d[9] and sum(d[:10]) % 10 == d[10]


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout
    return [s for s in out.splitlines() if s.strip()]


def dosyalar(argv: list[str]) -> list[str]:
    if "--tum" in argv:
        return git("ls-files", "--cached", "--others", "--exclude-standard")
    if "--dal" in argv:
        dal = argv[argv.index("--dal") + 1]
        return git("diff", "--name-only", "--diff-filter=AM", f"main...{dal}")
    return git("diff", "--cached", "--name-only", "--diff-filter=AM")


def main(argv: list[str]) -> int:
    ihlaller: list[str] = []
    for yol in dosyalar(argv):
        if "gercek/" in yol:
            ihlaller.append(f"{yol}: gerçek veri klasörü")
            continue
        p = Path(yol)
        if p.suffix.lower() in BELGE_UZANTI and not yol.startswith(BELGE_IZINLI):
            ihlaller.append(f"{yol}: belge/görüntü dosyası izinli klasör dışında")
            continue
        if (p.suffix.lower() in BELGE_UZANTI or not p.is_file() or yol.startswith(TC_IZINLI)
                or p.name in TARANMAYAN):
            continue
        try:
            metin = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in TC_DESEN.finditer(metin):
            if tc_gecerli(m.group()):
                ihlaller.append(f"{yol}: geçerli T.C. kimlik no deseni ({m.group()[:3]}********)")
                break
    if ihlaller:
        print("GİZLİLİK İHLALİ:")
        print("\n".join(f"  - {i}" for i in ihlaller))
        return 1
    print("gizlilik: temiz")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

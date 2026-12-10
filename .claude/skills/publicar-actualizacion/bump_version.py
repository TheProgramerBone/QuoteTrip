# -*- coding: utf-8 -*-
"""Sube la versión de QuoteTrip en los tres sitios que deben coincidir y
reescribe version.json para el tipo de release indicado.

Uso (desde la raíz del repo):
  python bump_version.py version  X.Y.Z
      -> APP_VERSION (quotetrip/config.py) + MyAppVersion (installer.iss)
  python bump_version.py manifest X.Y.Z parche|completo "notas" [sha256]
      -> version.json (url correcta según tipo; sha256 obligatorio en parche)
  python bump_version.py check
      -> imprime las tres versiones y sale con código 1 si no coinciden
"""

import json
import re
import sys
from pathlib import Path

RAIZ = Path.cwd()
CONFIG = RAIZ / "quotetrip" / "config.py"
ISS = RAIZ / "installer.iss"
MANIFEST = RAIZ / "version.json"
BASE_URL = "https://github.com/TheProgramerBone/QuoteTrip/releases/latest/download/"
URLS = {"parche": BASE_URL + "QuoteTrip-Patch.zip", "completo": BASE_URL + "QuoteTrip-Setup.exe"}


def _sub(path, patron, reemplazo):
    texto = path.read_text(encoding="utf-8")
    nuevo, n = re.subn(patron, reemplazo, texto, count=1, flags=re.M)
    if n != 1:
        sys.exit(f"ERROR: no encontré el patrón en {path}")
    path.write_text(nuevo, encoding="utf-8")


def leer():
    cfg = re.search(r'^APP_VERSION = "([^"]+)"', CONFIG.read_text(encoding="utf-8"), re.M)
    iss = re.search(r'^#define MyAppVersion "([^"]+)"', ISS.read_text(encoding="utf-8"), re.M)
    man = json.loads(MANIFEST.read_text(encoding="utf-8")).get("version")
    return cfg and cfg.group(1), iss and iss.group(1), man


def main(argv):
    if not argv:
        sys.exit(__doc__)
    cmd = argv[0]
    if cmd == "check":
        cfg, iss, man = leer()
        print(f"config.py={cfg}  installer.iss={iss}  version.json={man}")
        sys.exit(0 if cfg == iss == man else 1)
    if cmd == "version":
        v = argv[1]
        if not re.fullmatch(r"\d+\.\d+\.\d+", v):
            sys.exit("ERROR: versión debe ser X.Y.Z")
        _sub(CONFIG, r'^APP_VERSION = "[^"]+"', f'APP_VERSION = "{v}"')
        _sub(ISS, r'^#define MyAppVersion "[^"]+"', f'#define MyAppVersion "{v}"')
        print(f"config.py / installer.iss -> {v}")
        return
    if cmd == "manifest":
        v, tipo, notas = argv[1], argv[2], argv[3]
        if tipo not in URLS:
            sys.exit("ERROR: tipo debe ser parche o completo")
        data = {"version": v, "tipo": tipo, "url": URLS[tipo]}
        if tipo == "parche":
            if len(argv) < 5 or not re.fullmatch(r"[0-9a-f]{64}", argv[4]):
                sys.exit("ERROR: un parche necesita el sha256 real del .zip")
            data["sha256"] = argv[4]
        data["notas"] = notas
        MANIFEST.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"version.json -> {v} ({tipo})")
        return
    sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

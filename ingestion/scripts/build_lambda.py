"""
Arma ingestion/build/lambda.zip para AWS Lambda (Python 3.13, x86_64):

  - dependencias de requirements.txt compiladas para Linux (manylinux), aunque se ejecute en Windows
  - el paquete `ingestion` sin datos, herramientas, pruebas ni configuracion local
  - el codigo generado de los contratos (se regenera antes con gen_proto.py)

Uso (desde la raiz del backend):
    ingestion\\.venv\\Scripts\\python ingestion\\scripts\\build_lambda.py
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

INGESTA = Path(__file__).resolve().parents[1]
BUILD = INGESTA / "build"
STAGING = BUILD / "lambda"
ZIP = BUILD / "lambda.zip"
EXCLUIR = {".venv", "build", "config", "data", "scripts", "tests", "tools", "__pycache__",
           ".pytest_cache", ".gitignore", "README.md", "pyproject.toml",
           "requirements.txt", "requirements-dev.txt"}


def main():
    subprocess.run([sys.executable, str(INGESTA / "scripts" / "gen_proto.py")], check=True)

    shutil.rmtree(STAGING, ignore_errors=True)
    STAGING.mkdir(parents=True)
    subprocess.run([
        sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
        "-r", str(INGESTA / "requirements.txt"), "--target", str(STAGING),
        "--platform", "manylinux2014_x86_64", "--implementation", "cp",
        "--python-version", "3.13", "--only-binary=:all:",
    ], check=True)

    def ignorar(_dir, nombres):
        return [n for n in nombres if n in EXCLUIR or n.endswith((".pyc", ".tmp"))]

    shutil.copytree(INGESTA, STAGING / "ingestion", ignore=ignorar)

    ZIP.unlink(missing_ok=True)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(STAGING.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                # Fecha fija: el mismo codigo produce el mismo zip (Terraform no lo redepliega).
                info = zipfile.ZipInfo(str(p.relative_to(STAGING)).replace("\\", "/"), (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, p.read_bytes())
    print(f"{ZIP} ({ZIP.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()

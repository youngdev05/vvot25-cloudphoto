"""Создать исполняемый Python-архив. Зависимости устанавливаются в окружение."""
import shutil
import tempfile
import zipapp
from pathlib import Path

root = Path(__file__).resolve().parent
output = root / "dist" / "cloudphoto"
output.parent.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as work:
    package = "cloudphoto_src"
    shutil.copytree(root / package, Path(work) / package, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(root / "cloudphoto", Path(work) / "__main__.py")
    zipapp.create_archive(work, output, interpreter="/usr/bin/env python3")
print(output)

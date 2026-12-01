# -*- mode: python ; coding: utf-8 -*-
# Build a self-contained onedir distribution. Mutable data/config are created
# beside the executable at first launch, never inside PyInstaller's _internal.

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path.cwd()
ICON = ROOT / "assets" / "universitypurchase.ico"
if not ICON.is_file():
    raise FileNotFoundError(f"Application icon not found: {ICON}")
packages = [
    "django",
    "rest_framework",
    "waitress",
    "psycopg",
    "psycopg_binary",
    "asgiref",
    "sqlparse",
    "tzdata",
    "cryptography",
    "openpyxl",
    "psutil",
    "accounts",
    "organization",
    "purchasing",
    "web",
    "notifications",
    "procurement",
]

datas = []
binaries = []
hiddenimports = []
for package in packages:
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden
    hiddenimports += collect_submodules(package)

# Explicitly include Django templates and the Persian font/static assets.
datas += [
    (str(ROOT / "web" / "templates"), "web/templates"),
    (str(ROOT / "web" / "static"), "web/static"),
]

a = Analysis(
    ["serve.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="UniversityPurchase",
    icon=str(ICON),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

portable = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Portable",
)

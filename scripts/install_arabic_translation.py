#!/usr/bin/env python3
"""Install the local offline English->Arabic translation model (Argos Translate).

No patient data is sent anywhere. This downloads a public translation package
once; runtime translation is local. Required only for full Arabic rendering of
arbitrary source/user text; built-in medical + app terms work without it.

    python scripts/install_arabic_translation.py
"""
from __future__ import annotations

import sys


def main() -> int:
    try:
        import argostranslate.package
    except Exception as exc:  # pragma: no cover
        print("argostranslate is not installed. pip install -r requirements.txt first.", exc)
        return 1

    argostranslate.package.update_package_index()
    packages = argostranslate.package.get_available_packages()
    package = next((pkg for pkg in packages if pkg.from_code == "en" and pkg.to_code == "ar"), None)
    if package is None:
        print("No en->ar package found in the Argos package index.")
        return 1

    # Skip re-download if already installed.
    installed = argostranslate.package.get_installed_packages()
    if any(pkg.from_code == "en" and pkg.to_code == "ar" for pkg in installed):
        print("English->Arabic model already installed.")
        return 0

    download_path = package.download()
    argostranslate.package.install_from_path(download_path)
    print(f"Installed English->Arabic model from {download_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

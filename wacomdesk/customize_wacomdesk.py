#!/usr/bin/env python3
"""
WacomDesk Customization Script for upstream rustdesk/rustdesk.

Run this inside a rustdesk/rustdesk repository (typically in GitHub Actions
right before `build.py`) to:
  1. Thoroughly remove user-facing "RustDesk" branding and rename to WacomDesk
     (while preserving internal crate / bridge / config identifiers so compilation
     and runtime stay 100% stable)
  2. Keep ID/Relay Server and Key completely editable in the UI (NOT hardcoded)
  3. Disable upstream RustDesk auto-update prompts
  4. Optionally replace icons later if `assets/icon.ico` / `assets/icon.png` exist
"""

import os
from pathlib import Path
import re
import shutil
import sys


APP_DISPLAY_NAME = os.environ.get("APP_DISPLAY_NAME", "WacomDesk").strip() or "WacomDesk"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def write_text(path: Path, content: str):
    path.write_text(content, encoding="utf-8", newline="\n")


def patch_hbb_config(repo_root: Path):
    cfg = repo_root / "libs" / "hbb_common" / "src" / "config.rs"
    if not cfg.is_file():
        print(f"[WARN] {cfg} not found — make sure submodules are checked out (submodules: recursive).")
        return

    text = read_text(cfg)
    changed = []

    # Rebrand APP_NAME display string (do NOT hardcode RENDEZVOUS_SERVERS or RS_PUB_KEY)
    new_text, count = re.subn(
        r'(pub\s+static\s+ref\s+APP_NAME:\s*RwLock<String>\s*=\s*RwLock::new\(")[^"]*("\.to_owned\(\)\);)',
        rf'\g<1>{APP_DISPLAY_NAME}\g<2>',
        text,
    )
    if count > 0:
        text = new_text
        changed.append(f"APP_NAME -> {APP_DISPLAY_NAME}")

    if changed:
        write_text(cfg, text)
        print(f"[OK] Patched {cfg}: {', '.join(changed)}")


def patch_windows_metadata(repo_root: Path):
    # 0. Compiled Windows executable / process name (BINARY_NAME -> WacomDesk.exe)
    cmake_file = repo_root / "flutter" / "windows" / "CMakeLists.txt"
    if cmake_file.is_file():
        text = read_text(cmake_file)
        new_text = re.sub(
            r'set\(\s*BINARY_NAME\s+"[^"]*"\s*\)',
            f'set(BINARY_NAME "{APP_DISPLAY_NAME}")',
            text,
        )
        if new_text != text:
            write_text(cmake_file, new_text)
            print(f"[OK] Patched BINARY_NAME -> {APP_DISPLAY_NAME} in {cmake_file}")

    # 1. Window title in Flutter Windows runner
    main_cpp = repo_root / "flutter" / "windows" / "runner" / "main.cpp"
    if main_cpp.is_file():
        text = read_text(main_cpp)
        new_text = text.replace('L"RustDesk"', f'L"{APP_DISPLAY_NAME}"').replace(
            'L"rustdesk"', f'L"{APP_DISPLAY_NAME}"'
        )
        if new_text != text:
            write_text(main_cpp, new_text)
            print(f"[OK] Patched window title in {main_cpp}")

    # 2. Windows PE version info & file description
    for rc_rel in [
        Path("flutter") / "windows" / "runner" / "Runner.rc",
        Path("res") / "rustdesk.rc",
    ]:
        rc_file = repo_root / rc_rel
        if not rc_file.is_file():
            continue
        text = read_text(rc_file)
        new_text = re.sub(
            r'(VALUE\s+"(?:FileDescription|ProductName|CompanyName|LegalCopyright)",\s*")[^"]*("\\0")',
            rf'\g<1>{APP_DISPLAY_NAME}\g<2>',
            text,
        )
        if new_text != text:
            write_text(rc_file, new_text)
            print(f"[OK] Patched PE metadata in {rc_file}")

    # 3. Disable upstream GitHub release update check in src/common.rs
    common_rs = repo_root / "src" / "common.rs"
    if common_rs.is_file():
        text = read_text(common_rs)
        new_text = text.replace(
            "https://api.github.com/repos/rustdesk/rustdesk/releases/latest",
            "",
        )
        if new_text != text:
            write_text(common_rs, new_text)
            print(f"[OK] Disabled upstream update URL in {common_rs}")


def _replace_visible_brand_in_dart(text: str) -> str:
    """
    Replace user-visible 'RustDesk' text in Dart files while preserving
    import paths, package names, and internal identifiers.
    """
    lines = text.splitlines(keepends=True)
    out = []
    for line in lines:
        stripped = line.lstrip()
        # Never touch Dart import/export/part directives
        if stripped.startswith(("import ", "export ", "part ")):
            out.append(line)
            continue

        # Replace exact 'RustDesk' (case-sensitive brand casing) inside string literals,
        # avoiding URLs like rustdesk.com or filenames like rustdesk.exe / rustdesk.toml
        updated = re.sub(
            r"(?<!['\"/._-])RustDesk(?![A-Za-z0-9_.-])",
            APP_DISPLAY_NAME,
            line,
        )
        out.append(updated)
    return "".join(out)


def patch_flutter_ui_branding(repo_root: Path):
    flutter_lib = repo_root / "flutter" / "lib"
    if not flutter_lib.is_dir():
        print(f"[WARN] {flutter_lib} not found.")
        return

    patched_files = 0
    for dart_file in flutter_lib.rglob("*.dart"):
        # Skip generated flutter_rust_bridge bindings
        name = dart_file.name
        if "generated_bridge" in name or name.endswith(".g.dart") or name.endswith(".freezed.dart"):
            continue
        text = read_text(dart_file)
        if "RustDesk" not in text:
            continue
        new_text = _replace_visible_brand_in_dart(text)
        if new_text != text:
            write_text(dart_file, new_text)
            patched_files += 1

    print(f"[OK] Rebranded user-facing 'RustDesk' -> '{APP_DISPLAY_NAME}' in {patched_files} Flutter UI/i18n files.")


def replace_icons_if_present(repo_root: Path, assets_dir: Path):
    if not assets_dir.is_dir():
        print("[INFO] No custom icon assets provided yet (skipping icon replacement).")
        return

    custom_ico = assets_dir / "icon.ico"
    if custom_ico.is_file():
        targets = [
            repo_root / "res" / "icon.ico",
            repo_root / "res" / "tray-icon.ico",
            repo_root / "flutter" / "windows" / "runner" / "resources" / "app_icon.ico",
        ]
        for dst in targets:
            if dst.parent.is_dir():
                shutil.copy2(custom_ico, dst)
                print(f"[OK] Replaced icon: {dst}")

    custom_png = assets_dir / "icon.png"
    if custom_png.is_file():
        targets = [
            repo_root / "res" / "icon.png",
            repo_root / "flutter" / "assets" / "icon.png",
        ]
        for dst in targets:
            if dst.parent.is_dir():
                shutil.copy2(custom_png, dst)
                print(f"[OK] Replaced PNG icon: {dst}")


def main():
    repo_root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
    assets_dir = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else (repo_root / "wacomdesk" / "assets")

    print("==============================================")
    print(f" WacomDesk Customizer (Dynamic Key Mode)")
    print(f" Target repo : {repo_root}")
    print(f" App name    : {APP_DISPLAY_NAME}")
    print(f" Key/Server  : Editable in UI (not hardcoded)")
    print("==============================================")

    patch_hbb_config(repo_root)
    patch_windows_metadata(repo_root)
    patch_flutter_ui_branding(repo_root)
    replace_icons_if_present(repo_root, assets_dir)
    print("[DONE] WacomDesk customization finished.")


if __name__ == "__main__":
    main()

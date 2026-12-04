from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/desktop"


def run(*args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(args, cwd=ROOT, check=True, env=env)


def main() -> None:
    if sys.platform not in {"win32", "darwin"}:
        raise SystemExit("Build Windows on Windows or macOS on macOS.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    OUT.mkdir(parents=True, exist_ok=True)
    from collect_licenses import collect
    collect(OUT / 'licenses')
    from repdf.icon_layout import fitted_icon
    if sys.platform == 'darwin':
        from PIL import Image
        with Image.open(ROOT / 'src/repdf/assets/repdf-macos.png') as image:
            image.save(OUT / 'repdf.icns',format='ICNS')
    else:
        image=fitted_icon(ROOT / 'src/repdf/assets/repdf.png')
        image.save(OUT / 'repdf.ico',format='ICO',sizes=[(n,n) for n in (16,20,24,32,40,48,64,128,256)])
        from windows_version import version_info_text
        (OUT / 'windows-version.txt').write_text(version_info_text(version), encoding='utf-8')
    build_env = os.environ.copy()
    if sys.platform == "win32":
        # Prevent unrelated tools on PATH from supplying incompatible native DLLs.
        system_root = Path(os.environ["SystemRoot"])
        build_env["PATH"] = os.pathsep.join(map(str, (
            Path(sys.executable).parent, Path(sys.base_prefix),
            system_root / "System32", system_root,
        )))
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(OUT / "dist"), "--workpath", str(OUT / "build"),
        str(ROOT / "packaging/repdf.spec"), env=build_env)
    executable = (OUT / "dist/RePDF.app/Contents/MacOS/repdf"
                  if sys.platform == "darwin" else OUT / "dist/RePDF/repdf.exe")
    if sys.platform == "darwin":
        from PyInstaller.utils.osx import get_macos_sdk_version
        sdk = get_macos_sdk_version(str(executable))
        if sdk < (26, 0, 0):
            raise RuntimeError(f"Packaged launcher uses SDK {sdk}; macOS SDK 26 or later is required.")
        run("codesign", "--verify", "--deep", "--strict", str(OUT / "dist/RePDF.app"))
    report = OUT / "smoke-report.json"
    report.unlink(missing_ok=True)
    result = subprocess.run([str(executable), "--self-test", str(report)], cwd=OUT, timeout=240)
    if not report.is_file():
        raise RuntimeError(f"Packaged smoke test produced no report (exit {result.returncode})")
    smoke = json.loads(report.read_text(encoding="utf-8"))
    if result.returncode != 0 or not smoke.get("ok") or smoke.get("version") != version:
        raise RuntimeError(f"Packaged smoke test failed: {smoke}")
    release = OUT / "release"
    release.mkdir(exist_ok=True)
    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(ROOT / name, release / f"{name}.txt")
    arch = {"AMD64": "x86_64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
    system = "macos" if sys.platform == "darwin" else "windows"
    suffix = "dmg" if sys.platform == "darwin" else "zip"
    artifact = release / f"repdf-{version}-{system}-{arch}.{suffix}"
    shutil.make_archive(str(release / f"repdf-{version}-{system}-{arch}-licenses"),
                        'zip', root_dir=OUT / 'licenses')
    if sys.platform == "darwin":
        with tempfile.TemporaryDirectory(prefix="dmg-", dir=OUT) as staging:
            stage = Path(staging)
            run("ditto", str(OUT / "dist/RePDF.app"), str(stage / "RePDF.app"))
            (stage / "Applications").symlink_to("/Applications", target_is_directory=True)
            run("hdiutil", "create", "-volname", f"RePDF {version}", "-srcfolder",
                str(stage), "-format", "UDZO", "-ov", str(artifact))
        run("hdiutil", "verify", str(artifact))
    else:
        bundle = OUT / 'dist/RePDF'
        for name in ('LICENSE', 'NOTICE'):
            shutil.copy2(ROOT / name, bundle / f'{name}.txt')
        shutil.make_archive(str(artifact.with_suffix('')), 'zip', root_dir=bundle.parent, base_dir=bundle.name)
    with artifact.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    artifact.with_suffix(artifact.suffix + ".sha256").write_text(
        f"{digest}  {artifact.name}\n", encoding="utf-8")
    print(f"Built and verified {artifact}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3

from __future__ import annotations

import argparse
import hashlib
import ssl
import sys
import urllib.request
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).parent.parent.parent
IMAGES_DIR = REPO_ROOT / "test" / "images"
DISTROS_PATH = REPO_ROOT / "distros.yaml"


def _checksum_path(distro_id: str, checksum_url: str) -> Path:
    return IMAGES_DIR / f"{distro_id}-{Path(checksum_url).name}"


def _hash_name_for(sums_path: Path) -> str:
    name = sums_path.name.upper()
    if "SHA512" in name:
        return "sha512"
    if "SHA256" in name:
        return "sha256"
    raise ValueError(f"unsupported checksum manifest: {sums_path.name}")


def _hashes_from_manifest(sums_path: Path) -> set[str]:
    hashes = set()
    for raw_line in sums_path.read_text().splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if " = " in line and line.upper().startswith(("SHA256 (", "SHA512 (")):
            hashes.add(line.rsplit(" = ", 1)[1].strip())
            continue
        parts = line.split()
        if len(parts) >= 2:
            hashes.add(parts[0])
    return hashes


def _download(url: str, dest: Path, label: str) -> None:
    context = ssl.create_default_context()
    with urllib.request.urlopen(url, context=context, timeout=120) as resp:
        total = int(resp.headers.get("Content-Length", "0") or "0")
        downloaded = 0
        with open(dest, "wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = downloaded * 100 // total
                    print(f"\r{label}... {pct}%", end="", flush=True)
                else:
                    mib = downloaded // (1024 * 1024)
                    print(f"\r{label}... {mib} MiB", end="", flush=True)
    print()


def _verify_image(image_path: Path, sums_path: Path) -> None:
    valid_hashes = _hashes_from_manifest(sums_path)
    digest = hashlib.new(_hash_name_for(sums_path), image_path.read_bytes()).hexdigest()
    if digest not in valid_hashes:
        raise ValueError(f"checksum mismatch: {image_path.name} hash not found in {sums_path.name}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare local VM test assets (cloud images from distros.yaml)."
    )
    parser.parse_args()

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    distros = yaml.safe_load(DISTROS_PATH.read_text())

    for distro, targets in distros.items():
        for target in targets:
            version = target["version"]
            distro_id = f"{distro}{version}"
            image_path = IMAGES_DIR / f"{distro_id}-cloudimg.qcow2"
            sums_url = target["vm_image_checksum_url"]
            sums_path = _checksum_path(distro_id, sums_url)

            print(f"\n[{distro_id}]")

            print(f"Downloading {sums_path.name} from {sums_url}")
            _download(sums_url, sums_path, f"Downloading {sums_path.name}")

            image_url = target["vm_image_url"]

            if image_path.exists():
                print(f"Cloud image already present: {image_path}")
                print("Verifying checksum...")
                try:
                    _verify_image(image_path, sums_path)
                    print("OK")
                    continue
                except ValueError:
                    print("Checksum mismatch — re-downloading.")
                    image_path.unlink()

            print(f"Downloading cloud image to {image_path}")
            tmp = image_path.with_suffix(image_path.suffix + ".tmp")
            try:
                _download(image_url, tmp, "Downloading cloud image")
                tmp.replace(image_path)
            except Exception:
                if tmp.exists():
                    tmp.unlink()
                raise

            print("Verifying checksum...")
            _verify_image(image_path, sums_path)
            print("OK")

    print("\nVM setup complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

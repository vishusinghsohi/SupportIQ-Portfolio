"""Download a pinned public SupportIQ training dataset.

The script uses only the Python standard library so acquisition does not depend
on the application runtime. It downloads the source data and dataset card at a
specific Hugging Face commit, records SHA-256 checksums, and writes a manifest.

Example (PowerShell):
    c:/SupportIQ/backend/.venv312/Scripts/python.exe scripts/acquire_dataset.py

The default revision and file are intentionally pinned to the Phase 2 dataset
selection decision. Use --revision explicitly when creating a new approved
acquisition.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_REPO_ID = "Dennis290/polaris-support-tickets-v2"
DEFAULT_REVISION = "9e014c72b6383d7bedfb63dc6004ff805ecae64e"
DEFAULT_DATA_FILE = "polaris_tickets_v2.csv"
DEFAULT_OUTPUT_DIR = Path("data/raw/polaris-support-tickets-v2")
USER_AGENT = "SupportIQ-data-acquisition/1.0"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-id", default=DEFAULT_REPO_ID)
    parser.add_argument("--revision", default=DEFAULT_REVISION)
    parser.add_argument("--data-file", default=DEFAULT_DATA_FILE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--license", default="cc-by-sa-4.0")
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace existing downloaded files after checking their paths",
    )
    return parser.parse_args()


def source_url(repo_id: str, revision: str, filename: str) -> str:
    return f"https://huggingface.co/datasets/{repo_id}/resolve/{revision}/{filename}"


def download_file(url: str, destination: Path, force: bool) -> tuple[str, int]:
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not force:
        raise FileExistsError(
            f"Refusing to overwrite existing file: {destination}. Use --force to replace it."
        )

    request = Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    byte_count = 0
    temporary_path: Path | None = None
    try:
        with urlopen(request, timeout=120) as response:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{destination.name}.",
                suffix=".part",
                dir=destination.parent,
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    temporary_file.write(chunk)
                    digest.update(chunk)
                    byte_count += len(chunk)
        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

    return digest.hexdigest(), byte_count


def main() -> int:
    args = parse_args()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    files = {
        "data": args.data_file,
        "dataset_card": "README.md",
    }
    downloaded: dict[str, dict[str, str | int]] = {}

    try:
        for artifact_name, filename in files.items():
            url = source_url(args.repo_id, args.revision, filename)
            destination = output_dir / filename
            sha256, size_bytes = download_file(url, destination, args.force)
            downloaded[artifact_name] = {
                "filename": filename,
                "url": url,
                "sha256": sha256,
                "size_bytes": size_bytes,
            }
            print(f"Downloaded {filename}: {size_bytes} bytes, sha256={sha256}")
    except (FileExistsError, HTTPError, URLError, TimeoutError) as exc:
        print(f"Dataset acquisition failed: {exc}", file=sys.stderr)
        return 1

    manifest = {
        "dataset": {
            "repo_id": args.repo_id,
            "revision": args.revision,
            "license": args.license,
            "source": f"https://huggingface.co/datasets/{args.repo_id}",
        },
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "artifacts": downloaded,
        "script": "scripts/acquire_dataset.py",
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


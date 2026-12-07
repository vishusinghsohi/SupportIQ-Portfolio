"""Validate tracked Markdown inline relative links and public export boundaries."""
import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

root = Path(__file__).resolve().parents[1]
tracked = set(subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")) - {""}
errors = []
for name in sorted(tracked):
    if name.startswith(".github/workflows/") and name != ".github/workflows/ci.yml":
        errors.append(f"Unexpected workflow: {name}")
    if name.startswith(("data/", "ml/artifacts/", "notebooks/", "infrastructure/beta/")):
        errors.append(f"Excluded material: {name}")
    if not name.endswith(".md"):
        continue
    text = (root / name).read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)\n]+)\)", text):
        target = target.strip().split(" ", 1)[0].strip("<>")
        url = urlsplit(target)
        if url.scheme or url.netloc or not url.path:
            continue
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(url.path)))
        if resolved not in tracked and not any(p.startswith(resolved.rstrip("/") + "/") for p in tracked):
            errors.append(f"{name}: missing relative target {target}")
for item in errors:
    print(item)
if not errors:
    print("Tracked Markdown relative links and portfolio workflow boundary passed.")
raise SystemExit(bool(errors))

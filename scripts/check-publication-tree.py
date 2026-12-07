"""Prevent private release materials and oversized files from entering Git."""
import re
import subprocess
from pathlib import PurePosixPath


def git(*args: str) -> bytes:
    return subprocess.check_output(("git", *args))


def main() -> int:
    problems = []
    for record in git("ls-files", "--stage", "-z").decode("utf-8").split("\0"):
        if not record:
            continue
        metadata, name = record.split("\t", 1)
        mode, blob, _stage = metadata.split()
        path = PurePosixPath(name)
        if not re.fullmatch(r"100(?:644|755)", mode):
            problems.append(f"{name}: expected an ordinary file")
            continue
        excluded = {".cache", ".venv", "node_modules", "__pycache__", ".azure", ".aws", ".codex"}
        sensitive = re.search(
            r"(?i)(?:\.pem|\.pfx|\.key|\.cms|\.backup|\.dump|\.joblib|\.safetensors|\.p12|\.ppk|\.db|\.sqlite3?|\.pkl|\.pickle|\.onnx|\.pt|\.tar(?:\.gz)?|\.zip)$",
            name,
        )
        environment = path.name in {"portfolio.env", "release.env", "runtime.env", "account-mail.env", "beta.env", "recovery.dpapi"} or path.name.startswith(".env") and path.name not in {
            ".env.example", ".env.portfolio.example", ".env.test.example",
        }
        if excluded.intersection(path.parts) or sensitive or environment:
            problems.append(f"{name}: excluded release or machine material")
        elif int(git("cat-file", "-s", blob)) > 8 * 1024 * 1024:
            problems.append(f"{name}: exceeds the 8 MiB source-file limit")
    for problem in problems:
        print(problem)
    if not problems:
        print("Tracked source path and size policy passed.")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())

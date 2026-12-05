"""Build a reproducible, source-only Taiga archive and verify its extracted tree."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import os
import subprocess
import sys

NAME = "chessworkshop"
ROOT = Path(__file__).resolve().parents[1]
METADATA = {".gitignore", "NOTICE", "README.md"}
WEB = {"index.html", "style.css", "board.js"}


@dataclass(frozen=True)
class Size:
    files: int
    python: int
    javascript: int
    interface: int

    @property
    def total(self):
        return self.python + self.javascript + self.interface


def allowed(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        return False
    if name in METADATA:
        return True
    if any(part.startswith(".") or part == "__pycache__" for part in path.parts):
        return False
    if len(path.parts) == 2 and path.parts[0] in (NAME, "tests", "delivery"):
        return path.suffix == ".py"
    return len(path.parts) == 3 and path.parts[:2] == (NAME, "web") and path.name in WEB


def manifest(root):
    entries = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if allowed(rel):
            if p.is_symlink() or not p.is_file():
                raise ValueError(f"Unexpected source file type: {rel}")
            entries[rel] = p.read_bytes()
    required = (
        METADATA
        | {f"{NAME}/__main__.py", "delivery/package.py"}
        | {f"{NAME}/web/{n}" for n in WEB}
    )
    absent = required - entries.keys()
    if absent:
        raise ValueError("Missing inputs: " + ", ".join(sorted(absent)))
    return entries


def write_zip(destination, entries):
    with ZipFile(destination, "w") as archive:
        for name, data in sorted(entries.items()):
            member = ZipInfo(f"{NAME}/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            member.external_attr = 0o100644 << 16
            archive.writestr(member, data, compress_type=ZIP_DEFLATED)


def inspect(path):
    with ZipFile(path) as archive:
        if archive.testzip():
            raise ValueError("ZIP integrity check failed")
        names = set()
        counts = {".py": 0, ".js": 0, ".css": 0, ".html": 0}
        for member in archive.infolist():
            prefix, sep, name = member.filename.partition("/")
            if prefix != NAME or not sep or not allowed(name) or name in names:
                raise ValueError(f"Unexpected member {member.filename!r}")
            names.add(name)
            suffix = PurePosixPath(name).suffix
            if suffix in counts:
                counts[suffix] += len(archive.read(member).decode("utf-8").splitlines())
        if not METADATA <= names:
            raise ValueError("Missing project notice, instructions or root ignore file")
        return Size(
            len(names), counts[".py"], counts[".js"], counts[".css"] + counts[".html"]
        )


def verify_clean(path, interpreter):
    inspect(path)
    with TemporaryDirectory() as temp, ZipFile(path) as archive:
        archive.extractall(temp)
        root = Path(temp) / NAME
        env = dict(os.environ, PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        commands = [
            (["-m", "unittest", "discover", "-s", "tests", "-q"], ""),
            (["-m", NAME, "--audit"], ""),
            (["-m", NAME, "--simulate", "2", "--seed", "4", "--limit", "6"], ""),
            (["-m", NAME], "f3\ne5\ng4\nQh4\nquit\n"),
        ]
        for args, inputs in commands:
            run = subprocess.run(
                [str(interpreter), "-S", *args],
                input=inputs,
                text=True,
                capture_output=True,
                cwd=root,
                env=env,
                timeout=180,
            )
            if run.returncode:
                raise RuntimeError(run.stdout + run.stderr)
            if inputs and "0-1 checkmate" not in run.stdout:
                raise RuntimeError("Interactive game did not reach expected checkmate")
            print(
                "PASS",
                " ".join(args),
                run.stderr.strip() if args[1] == "unittest" else "",
            )


def build(root, destination, interpreter=None):
    files = manifest(root)
    destination = destination.resolve()
    with TemporaryDirectory(dir=destination.parent) as temp:
        candidate = Path(temp) / "upload.zip"
        write_zip(candidate, files)
        size = inspect(candidate)
        if size.total < 5000:
            raise ValueError(f"Only {size.total} source lines in the archive")
        if interpreter:
            verify_clean(candidate, interpreter)
        os.replace(candidate, destination)
    return size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.check:
        size = inspect(args.destination)
        if args.verify:
            verify_clean(args.destination, sys.executable)
    else:
        size = build(ROOT, args.destination, sys.executable if args.verify else None)
    print(
        f"{size.total} source lines: {size.python} Python (including tests and packaging), "
        f"{size.javascript} JavaScript, {size.interface} HTML/CSS"
    )
    print(f"{size.files} files, {args.destination.stat().st_size} bytes")
    print("SHA-256", sha256(args.destination.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()

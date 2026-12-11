"""Write the runtime-only Option A archive after the Web build succeeds."""

import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
SENSE_VOICE = "models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
DIRECTORIES = (
    "src",
    "prompts",
    "avatars",
    "backgrounds",
    "live2d-models",
    "frontend-src/dist/web",
    SENSE_VOICE,
    "models/state_intent_onnx",
)
FILES = (
    "run_server.py",
    "pyproject.toml",
    "requirements.txt",
    "config_templates/conf.prod.example.yaml",
    "scripts/check_prod_config.py",
    "scripts/manage_admin.py",
    "deploy/vps/setup_venv.sh",
    "deploy/vps/xinji.service",
    "deploy/vps/backup_and_cleanup.sh",
    "deploy/vps/frps.toml.example",
    "deploy/vps/frps.service",
    "deploy/vps/README.md",
)
EXCLUDED_NAMES = {
    ".git", ".venv", "__pycache__", "api_keys.py", "chat_history", "conf.yaml",
    "conf.prod.yaml", "credentials.json", "logs", "mental_health_memory",
    "node_modules", "private", "user_credentials.json", "work",
}
EXCLUDED_SUFFIXES = (
    ".breeze", ".gguf", ".key", ".p12", ".pem", ".pfx", ".pyc",
)
TEXT_SUFFIXES = {
    ".css", ".html", ".js", ".json", ".map", ".md", ".py", ".service", ".sh",
    ".toml", ".txt", ".yaml", ".yml", ".example",
}
SECRET_PATTERN = re.compile(rb"sk-[A-Za-z0-9]{24,}|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")
MAX_BYTES = 650_000_000


def excluded(path: Path) -> bool:
    name = path.name.lower()
    return (
        name in EXCLUDED_NAMES
        or name.startswith(".env")
        or name.endswith(EXCLUDED_SUFFIXES)
        or name.startswith(("conf.yaml.", "conf.prod.yaml."))
        or any(part in name for part in (".tar.bz2", ".sqlite", ".db", ".gguf"))
        or path.as_posix().lower() in {"models/dialogue", "models/decision"}
    )


def checked_path(relative: Path) -> Path:
    # Windows directory junctions can point outside the worktree just like symlinks.
    current = ROOT
    for part in relative.parts:
        current /= part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Refusing to package a link or junction: {relative}")
    return current


def add_directory(archive: tarfile.TarFile, relative: Path, secrets):
    directory = checked_path(relative)
    if not directory.is_dir():
        raise ValueError(f"Expected a directory: {relative}")
    archive.add(directory, arcname=relative.as_posix(), recursive=False)
    for entry in sorted(directory.iterdir()):
        subpath = entry.relative_to(ROOT)
        if excluded(subpath) or subpath == Path("live2d-models/model_dict.json"):
            continue
        checked_path(subpath)
        if entry.is_dir():
            add_directory(archive, subpath, secrets)
        else:
            add_file(archive, subpath, subpath.as_posix(), secrets)


def add_file(archive, relative, member, secrets):
    source = checked_path(relative)
    if not source.is_file():
        raise ValueError(f"Expected a regular file: {relative}")
    if source.suffix.lower() in TEXT_SUFFIXES:
        content = source.read_bytes()
        if SECRET_PATTERN.search(content) or any(secret in content for secret in secrets):
            raise ValueError(f"Possible credential in bundle input: {relative}")
        if source.suffix in {".sh", ".service"} and b"\r" in content:
            raise ValueError(f"Expected LF line endings: {relative}")

    def normalize_metadata(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mode = 0o755 if source.suffix == ".sh" else 0o644
        return info

    archive.add(source, arcname=member, recursive=False, filter=normalize_metadata)


def main():
    variables = list(os.environ.items())
    for directory in (ROOT, ROOT / "frontend-src"):
        for candidate in directory.glob(".env*"):
            if candidate.is_file():
                variables.extend(dotenv_values(candidate, interpolate=False).items())
    secrets = {
        value.encode()
        for name, value in variables
        if value and len(value) >= 8
        and (
            name in {"FRP_TOKEN", "LOCAL_ORPO_API_KEY", "DEEPSEEK_API_KEY"}
            or name.startswith("VITE_") and re.search(r"KEY|TOKEN|SECRET|PASSWORD", name)
        )
    }
    for required in (
        "frontend-src/dist/web/index.html",
        f"{SENSE_VOICE}/model.int8.onnx",
        f"{SENSE_VOICE}/tokens.txt",
        "models/state_intent_onnx/model_fp32.onnx",
        "models/state_intent_onnx/model_config.json",
        "models/state_intent_onnx/vocab.txt",
    ):
        if not checked_path(Path(required)).is_file():
            raise ValueError(f"Missing required bundle file: {required}")

    # Character overrides can contain workstation-only settings and secrets.
    characters = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "characters"], cwd=ROOT
    ).decode("utf-8").split("\0")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    checked_path(Path("dist"))
    target = dist / "xinji-vps-bundle.tar.gz"
    temp = NamedTemporaryFile(dir=dist, prefix="xinji-vps-", suffix=".part", delete=False)
    partial = Path(temp.name)
    try:
        with temp as stream:
            with tarfile.open(fileobj=stream, mode="w:gz", compresslevel=4) as archive:
                for directory in DIRECTORIES:
                    add_directory(archive, Path(directory), secrets)
                for path in FILES:
                    add_file(archive, Path(path), path, secrets)
                for path in filter(None, characters):
                    relative = Path(path)
                    if not any(excluded(Path(part)) for part in relative.parts):
                        add_file(archive, relative, path, secrets)
                add_file(
                    archive, Path("model_dict.json"),
                    "live2d-models/model_dict.json", secrets,
                )
        size = partial.stat().st_size
        if size >= MAX_BYTES:
            raise ValueError(f"Bundle must be <650 MB (got {size / 1_000_000:.1f} MB)")
        partial.replace(target)
        print(f"{target} ({size / 1_000_000:.1f} MB)")
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Packaging failed: {error}") from None

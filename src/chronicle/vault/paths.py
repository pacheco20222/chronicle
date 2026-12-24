import hashlib
import re
import unicodedata
from pathlib import Path

MARKER = "chronicle"
CONTROL_CHARACTERS = frozenset(map(chr, (
    *range(0x20), *range(0x7f, 0xa0), 0x200e, 0x200f,
    *range(0x2028, 0x202f), *range(0x2066, 0x206a),
)))
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$", re.IGNORECASE)


def safe_name(text: str, max_length: int) -> str:
    if max_length < 1:
        raise ValueError("max_length must be positive")
    text = "".join(" " if char in CONTROL_CHARACTERS else char for char in text)
    name = re.sub(r"\s+", "-", text.strip())
    name = "".join(
        char for char in name
        if char not in '<>:"/\\|?*[]#^' and unicodedata.category(char) != "Cc"
    )
    name = re.sub(r"\.{2,}", "-", name).strip(" .-") or "untitled"
    name = name[:max_length].rstrip(" .-") or "untitled"[:max_length]
    if _RESERVED.fullmatch(name.split(".", 1)[0]):
        base, dot, extension = name[:max_length - 1].partition(".")
        name = f"{base}_{dot}{extension}"
    return name


def memory_title(content: str) -> str:
    title = next((line.strip() for line in content.splitlines() if line.strip()), "untitled")
    return re.sub(r"^#{1,6}\s+", "", title)[:80]


def memory_stem(type_: str, content: str, memory_id: str) -> str:
    title = memory_title(content)
    type_name = safe_name(type_, 24)
    suffix = safe_name(memory_id[:8], 8)
    title = safe_name(title, 80 - len(type_name) - len(suffix) - 2)
    return f"{type_name}-{title}-{suffix}"


def file_stem(title: str, source_id: str) -> str:
    suffix = safe_name(source_id[:8], 8)
    name = safe_name(title.removesuffix(".md").replace("/", "-"), 80 - len(suffix) - 1)
    return f"{name}-{suffix}"


def chronicle_root(vault: Path) -> Path:
    return inside_root(vault, vault.expanduser().resolve() / "Chronicle")


def project_folder_name(project: str) -> str:
    name = safe_name(project, 80)
    if name != project or any(char.isupper() for char in name):
        name += "-" + hashlib.sha256(project.encode("utf-8")).hexdigest()[:8]
    return name


def project_dir(vault: Path, project: str) -> Path:
    return inside_root(vault, chronicle_root(vault) / project_folder_name(project))


def memory_file(vault: Path, project: str, stem: str, folder: str = "memories") -> Path:
    return inside_root(vault, project_dir(vault, project) / folder / f"{safe_name(stem, 80)}.md")


def strip_controls(text: str) -> str:
    return "".join(char for char in text if char not in CONTROL_CHARACTERS)


def wikilink(vault_relative_target: str, alias: str) -> str:
    delimiters = str.maketrans("", "", "|[]")
    target = strip_controls(vault_relative_target).translate(str.maketrans("", "", "|[]#^"))
    title = strip_controls(alias).translate(delimiters) or target.rstrip("/").rsplit("/", 1)[-1]
    return f"[[{target}|{title}]]"


def inside_root(vault: Path, candidate: Path) -> Path:
    root = vault.expanduser().resolve() / "Chronicle"
    resolved = candidate.expanduser().resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"path {candidate} is outside {root}")
    return resolved

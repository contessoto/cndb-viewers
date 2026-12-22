"""Apply a stable release tag to the temporary checkout used for packaging."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"


def stamp(tag, root=ROOT):
    if not re.fullmatch("v" + VERSION, tag):
        raise ValueError("Expected a stable tag such as v1.2.3")
    updates = {}
    for module, prefix, suffix in (("cndb_viewers", '__version__ = "', '"'),
                                   ("pymol_plugin", "# Version: ", "")):
        path = root / module / "__init__.py"
        pattern = rf"^{re.escape(prefix)}{VERSION}{suffix}$"
        text, count = re.subn(pattern, prefix + tag[1:] + suffix,
                              path.read_text(encoding="utf-8"), flags=re.M)
        if count != 1:
            raise ValueError(f"Expected one version in {path}")
        updates[path] = text
    for path, text in updates.items():
        path.write_bytes(text.encode("utf-8"))


if __name__ == "__main__":
    stamp(sys.argv[1])

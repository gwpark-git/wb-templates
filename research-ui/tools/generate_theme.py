"""Generate only namespaced color variables from the maintained JSON token owner."""
from pathlib import Path
import json

root = Path(__file__).resolve().parents[1]
tokens = json.loads((root / "paper-and-ink.tokens.json").read_text())
css = "/* Generated from paper-and-ink.tokens.json by tools/generate_theme.py. */\n:root {\n"
for name, color in tokens["colors"].items():
    css += f"  --wb-{name}: {color};\n"
css += "}\n"
(root / "src/paper-and-ink.css").write_text(css)

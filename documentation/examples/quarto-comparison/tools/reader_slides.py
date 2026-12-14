"""Remove presenter utilities from this kit's two local Quarto 1.8.26 decks.

Only for a fresh self-contained build. This formatter checks the selected
plugin bodies. It cannot validate arbitrary or untrusted HTML.
"""
from hashlib import sha256
from pathlib import Path
import argparse
import re


OPTIONAL = {
    "3836371bc9127a4cae23fed308792c58cabd83615eed64b7c3e9d98e221b0961",
    "3b8e7f0d2eafb554860445691cade11ed60fb9727f45f8411f94e636ec061b65",
    "59d19e22548af11dfcb8bb94ef737ce83b734540d444be8640571d98dc4dba58",
    "56eb56742ba8eaafc59a31505a3634959266d420eda1cdd242d69d65a7193c5b",
    "3ef0e20407ac3cb0768b86afc722d98aeb0820346a1eb5b40cff155ebbc7fb4e",
    "692b24d7f3007b802ee39d33bd91bb98a1ac51d50fc69728fb187d322c2ad06d",
}
SETUP = ("plugins: [QuartoLineHighlight, PdfExport, RevealMenu, QuartoSupport,\n\n"
         "          RevealNotes,\n          RevealSearch,\n          RevealZoom\n        ]")


def format_slides(text):
    found = set()

    def trim(match):
        digest = sha256(match[1].strip().encode()).hexdigest()
        if digest in OPTIONAL:
            if digest in found:
                raise ValueError("Duplicated plugin in deck")
            found.add(digest)
            return ""
        return match[0]

    text = re.sub(r"<script\b[^>]*>(.*?)</script\s*>", trim, text, flags=re.S | re.I)
    if found != OPTIONAL or text.count(SETUP) != 1:
        raise ValueError("Check the Quarto edition and review any changed browser libraries")
    text = text.replace(SETUP, "plugins: [QuartoLineHighlight, QuartoSupport]")
    text, menu = re.subn(r"^'menu': \{.*\},\n", "", text, flags=re.M)
    text, style = re.subn(r"<style[^>]*>\s*\.slide-menu-wrapper \{.*?</style>", "", text, flags=re.S)
    text, link = re.subn(r'<link href="data:text/css,%2Eslide%2Dmenu%2Dwrapper[^"]*" rel="stylesheet">', "", text)
    if (menu, style, link) != (1, 1, 1) or "RevealMenu" in text or "RevealNotes" in text:
        raise ValueError("Check the generated menu and notes before distributing")
    return text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slides", type=Path)
    target = parser.parse_args().slides.absolute()
    if target.name != "slides.html" or target.resolve(strict=True) != target or target.stat().st_nlink != 1:
        parser.error("Expected the regular slides.html from the fresh build")
    result = format_slides(target.read_text(encoding="utf-8"))
    target.write_text(result, encoding="utf-8")

"""Render the two English views from selected, saved inputs with Quarto. MIT license."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
COLLECTION = HERE.parents[1]
KIT = COLLECTION / "documentation/examples/quarto-comparison"
REF = COLLECTION / "ontology/reference"


def read(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Expected a regular file at {path.name}")
    return path.read_bytes()


def render(quarto, output):
    if output.exists() or output.is_symlink() or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("Choose a fresh directory inside an existing physical directory")
    if subprocess.check_output([quarto, "--version"], text=True).strip() != "1.8.26":
        raise ValueError("This edition uses Quarto 1.8.26")
    data = read(HERE / "observations.json")
    saved = json.loads(data)
    files = {"reference/" + k: sha256(read(REF / k)).hexdigest()
             for k in ("records.json", "template.json", "question.json")}
    if {"reference/" + k: v for k, v in saved["files"].items()} != files:
        raise ValueError("Review the changed register inputs and replay before rendering")
    files["observations.json"] = sha256(data).hexdigest()
    files["reference/reading.svg"] = sha256(read(REF / "reading.svg")).hexdigest()
    for label in ("reference/template.json", "reference/records.json", "observations.json"):
        if files[label][:8] not in read(HERE / "report.qmd").decode():
            raise ValueError("Update the short file identities in the worksheet")
    # The formatter is fixed by the trusted collection, independent of the records.
    table = subprocess.check_output([sys.executable, "-IB", KIT / "tools/digest_table.py"],
                                    input=json.dumps(files), text=True)
    with TemporaryDirectory() as name:
        work = Path(name)
        for file in ("report.qmd", "slides.qmd", "panel.js", "worksheet.css", "LICENSE"):
            (work / file).write_bytes(read(HERE / file))
        for file in ("reader.scss", "software-notices.css", "title-slide.html", "THIRD_PARTY_NOTICES.md"):
            (work / file).write_bytes(read(KIT / file))
        (work / "reading.svg").write_bytes(read(REF / "reading.svg"))
        (work / "NOTICE.md").write_bytes(read(REF.parent / "NOTICE.md"))
        notices = work / "THIRD_PARTY_NOTICES.md"
        source = notices.read_text(encoding="utf-8")
        lead, separator, body = source.partition("## Quarto 1.8.26")
        if not separator or "DejaVu Sans" not in lead:
            raise ValueError("Check the comparison notices before preparing the worksheet")
        notices.write_text("# Display notices for the ontology exercise\n\n"
                           "Quarto 1.8.26 rendered the worksheet and embedded Reveal.js in the slides. "
                           "The following notices are retained from the comparison kit. They include "
                           "components used by other kit outputs. This exercise includes no figure PDF. "
                           "Keep the [Template notice](NOTICE.md) with the example.\n\n"
                           + separator + body, encoding="utf-8")
        (work / "observations.json").write_bytes(data)
        (work / "_hashes.qmd").write_text(table, encoding="utf-8")
        payload = json.dumps(saved, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
        (work / "_data.qmd").write_text('```{=html}\n<script id="observations" type="application/json">'
                                        + payload + '</script>\n```\n', encoding="utf-8")
        for stem in ("report", "slides"):
            subprocess.run([quarto, "render", stem + ".qmd", "--no-execute", "--quiet"],
                           cwd=work, check=True, timeout=120)
        subprocess.run([sys.executable, "-IB", KIT / "tools/reader_slides.py", work / "slides.html"],
                       check=True, timeout=30)
        output.mkdir()
        for file in ("report.html", "slides.html", "observations.json", "LICENSE", "NOTICE.md", "THIRD_PARTY_NOTICES.md"):
            shutil.copyfile(work / file, output / file)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--quarto", type=Path, required=True, help="Trusted Quarto executable")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the linked pair")
    args = parser.parse_args()
    try:
        render(args.quarto.resolve(strict=True), args.output.absolute())
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Render refused: {error}\n")
    print("Open", args.output / "report.html")
    print("Gunwoo Park · MIT. Keep LICENSE and THIRD_PARTY_NOTICES.md with the display.")

"""Export the course notes from Markdown to A4 PDF on macOS."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


TOOLS = Path(__file__).resolve().parent
NOTES = TOOLS.parent


def inline_runs(line):
    runs = []
    for part in re.split(r"(\*\*.+?\*\*|`[^`]+`)", line):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            runs.append(["bold", part[2:-2].replace("`", "")])
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            runs.append(["mono", part[1:-1]])
        elif part:
            runs.append(["normal", part])
    return runs


def read_markdown(source):
    pages, diagrams = [[]], []
    code = None
    language = ""
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            if code is None:
                code = []
                language = line[3:].strip()
            else:
                contents = "\n".join(code)
                if language == "mermaid":
                    pages[-1].append(["diagram", len(diagrams)])
                    diagrams.append(contents)
                elif contents:
                    pages[-1].append(["code", [["mono", contents]]])
                code = None
        elif code is not None:
            code.append(line)
        elif line == "<!-- pagebreak -->":
            if pages[-1]:
                pages.append([])
        elif line.startswith("# "):
            pages[-1].append(["title", inline_runs(line[2:])])
        elif line.startswith(("## ", "### ")):
            level = "heading" if line.startswith("## ") else "subheading"
            pages[-1].append([level, inline_runs(line.split(" ", 1)[1])])
        elif line.startswith("- "):
            pages[-1].append(["bullet", inline_runs("•  " + line[2:])])
        elif line.startswith("Основа ·") or (line.strip() and line.isupper()):
            pages[-1].append(["note", inline_runs(line)])
        elif line.strip():
            pages[-1].append(["body", inline_runs(line)])
    if code is not None:
        raise ValueError(f"{source.name}: незакрытый блок кода")
    if not pages[-1]:
        pages.pop()
    if not pages:
        raise ValueError(f"{source.name}: пустой документ")
    return pages, diagrams


def render_diagrams(diagrams, work):
    if not diagrams:
        return []
    mmdc = os.environ.get("MMDC") or shutil.which("mmdc")
    if not mmdc:
        raise ValueError("Для диаграмм нужен Mermaid CLI (mmdc). См. CW2/README.md.")
    browser_args = []
    chrome = os.environ.get("CHROME_PATH")
    if chrome:
        config = work / "puppeteer.json"
        config.write_text(json.dumps({"executablePath": chrome}), encoding="utf-8")
        browser_args = ["-p", str(config)]
    exports = []
    for index, diagram in enumerate(diagrams):
        input_path = work / f"diagram-{index}.mmd"
        output_path = input_path.with_suffix(".pdf")
        input_path.write_text(diagram, encoding="utf-8")
        subprocess.run(
            [mmdc, "-q", "-c", str(TOOLS / "mermaid.json"), *browser_args,
             "-i", str(input_path), "-o", str(output_path)],
            check=True,
        )
        exports.append(str(output_path))
    return exports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("markdown", nargs="*", type=Path, help="Defaults to both course notes")
    args = parser.parse_args()
    sources = args.markdown or sorted(NOTES.glob("КР-2 — *.md"))
    if not sources or any(path.suffix.lower() != ".md" for path in sources):
        parser.error("Укажите один или несколько файлов .md.")

    try:
        with TemporaryDirectory(prefix="cw2-pdf-") as directory:
            work = Path(directory)
            renderer = work / "print"
            subprocess.run(
                ["clang", "-fobjc-arc", "-framework", "AppKit", "-framework", "CoreText",
                 str(TOOLS / "print.m"), "-o", str(renderer)],
                check=True,
            )
            for source in sources:
                pages, diagrams = read_markdown(source)
                blocks = work / "blocks.json"
                blocks.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
                assets = render_diagrams(diagrams, work)
                output = source.with_suffix(".pdf")
                with TemporaryDirectory(prefix=".cw2-pdf-", dir=output.parent) as staging:
                    staged = Path(staging) / output.name
                    subprocess.run([str(renderer), str(blocks), str(staged), *assets], check=True)
                    staged.replace(output)
                print(output, flush=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Ошибка сборки PDF. {error}\n")


if __name__ == "__main__":
    main()

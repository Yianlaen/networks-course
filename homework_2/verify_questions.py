"""Compare quoted questions with the original PDF; run from any directory.

Requires PyMuPDF (the Python package used to read the course PDFs).
"""

from pathlib import Path
import re

import pymupdf


ROOT = Path(__file__).resolve().parent


def normalize(text):
    # Undo PDF line wrapping, Markdown emphasis, and subpart labels.
    text = re.sub(r"-\s*\n\s*", "-", text)
    text = text.replace("**", "")
    text = re.sub(r"\((?:a|b|i|ii)\)\s*", "", text)
    return " ".join(text.split())


with pymupdf.open(ROOT / "cs305_homework2_2026.pdf") as document:
    pdf_text = "\n".join(
        re.sub(r"\n\s*\d+\s*$", "", page.get_text(sort=True))
        for page in document
    )

pdf_parts = re.split(r"Q\s+(\d+)\.\s*", pdf_text)
pdf_questions = dict(zip(pdf_parts[1::2], pdf_parts[2::2]))
markdown = (ROOT / "answer.md").read_text()
md_parts = re.split(r"^## Q(\d+)\s*$", markdown, flags=re.MULTILINE)
md_questions = dict(zip(md_parts[1::2], md_parts[2::2]))

# Q6 was excluded from grading in the Homework 2 Grading Update.
for number in map(str, range(1, 6)):
    original = pdf_questions[number]
    quoted = "\n".join(
        line[1:].strip()
        for line in md_questions[number].splitlines()
        if line.startswith(">")
    )
    expected, actual = normalize(original), normalize(quoted)
    if expected != actual:
        import difflib
        print("\n".join(difflib.unified_diff(
            expected.split(), actual.split(), fromfile="PDF", tofile="Markdown"
        )))
        raise AssertionError(f"Q{number}: question text differs")
    print(f"Q{number}: PASS — question wording matches")

print("Q6: excluded following the grading update")
print("Ignored: whitespace, PDF line wrapping, Markdown formatting, and subpart labels.")
print("Answers are excluded from this comparison.")

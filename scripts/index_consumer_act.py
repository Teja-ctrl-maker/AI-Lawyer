"""Build the searchable section index from the existing official Gazette PDF."""
import hashlib
import json
from pathlib import Path
import re

import pymupdf


DATA = Path(__file__).resolve().parents[1] / "data"
PDF = DATA / "consumer.pdf"
SOURCE = "https://ncdrc.nic.in/backend/uploads/pdfs/bareActsPDF/CPA2019.pdf"
SHA256 = "0ae7f82ab5b77d50087cd4cd2dd2dbc12755c0bdb31371fdefd042b020d50756"


def build_index():
    if hashlib.sha256(PDF.read_bytes()).hexdigest() != SHA256:
        raise ValueError("The input must match the verified Gazette PDF.")
    sections = []
    with pymupdf.open(PDF) as document:
        for page_number, page in enumerate(document, 1):
            blocks = page.get_text("blocks", sort=True)
            for x, y, right, _, raw, *_ in blocks:
                # Body column only. Headings and statutory cross-reference notes
                # occupy the side margins in this edition.
                if not (116 < x and right < 479 and y > 85):
                    continue
                paragraph = " ".join(raw.split())
                if paragraph.isupper() or paragraph.startswith("————") or (page_number == 40 and y >= 175):
                    continue
                match = re.match(r"^(\d{1,3})\.\s", paragraph)
                if match:
                    number = int(match[1])
                    if number != len(sections) + 1:
                        raise ValueError(f"Unexpected section {number} on page {page_number}.")
                    # The PDF merges two headings at 97/98 and places the
                    # Section 107 heading above its body. Use the visible headings.
                    corrections = {
                        97: "Manner of crediting penalty.",
                        98: "Protection of action taken in good faith.",
                        107: "Repeal and savings.",
                    }
                    headings = [
                        " ".join(block[4].split()) for block in blocks
                        if (block[2] < 116 or block[0] > 480)
                        and abs(block[1] - y) < 7 and not re.match(r"^\s*\d", block[4])
                    ]
                    heading = corrections.get(number) or (headings[0] if len(headings) == 1 else None)
                    if not heading:
                        raise ValueError(f"Missing or ambiguous heading for section {number}.")
                    sections.append({"number": number, "heading": heading, "page": page_number, "paragraphs": []})
                if sections and paragraph:
                    sections[-1]["paragraphs"].append(paragraph)
    if len(sections) != 107 or not sections[-1]["paragraphs"][-1].startswith("(3)"):
        raise ValueError("The complete Act must contain sections 1–107 and the final saving clause.")
    for section in sections:
        section["text"] = "\n\n".join(section.pop("paragraphs"))
    return {
        "title": "Consumer Protection Act, 2019",
        "edition": "Gazette of India, 9 August 2019, Act No. 35 of 2019",
        "source": SOURCE,
        "sha256": SHA256,
        "sections": sections,
    }


if __name__ == "__main__":
    (DATA / "consumer_act.json").write_text(
        json.dumps(build_index(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

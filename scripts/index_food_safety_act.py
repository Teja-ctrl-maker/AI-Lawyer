"""Index the 101 sections and two schedules in the verified FSSAI publication."""
import hashlib
import json
from pathlib import Path
import re

import pymupdf


DATA = Path(__file__).resolve().parents[1] / "data"
PDF = DATA / "food.pdf"
SOURCE = "https://fssai.gov.in/docs/food-law/act-2006/Food_Safety_and_Standards_Act_2006.pdf"
SHA256 = "4af5224f4a0e8e506919ea1659d5066e6fc0bc3372859ca4eda60442f3be0e6a"
SCHEDULES = {"THE FIRST SCHEDULE": "First Schedule", "THE SECOND SCHEDULE": "Second Schedule"}
AMENDMENT = "https://fssai.gov.in/upload/uploadfiles/files/THE%20JAN%20VISHWAS%20%28AMENDMENT%20OF%20PROVISIONS%29%20ACT2023.pdf#page=64"
COMMENCEMENT = "https://www.fssai.gov.in/upload/uploadfiles/files/Jan%20Vishwas_Amendment%20of%20Provisions_%20Act%202023-Notification%20by%20MoHFW.pdf"
SUBSTITUTIONS = {
    59: (
        "imprisonment for a term which may extend to six months and also with fine which may extend to one lakh rupees",
        "imprisonment for a term which may extend to three months and also with fine which may extend to three lakh rupees",
    ),
    61: (
        "punishable with imprisonment for a term which may extend to three months and also with fine which may extend to two lakh rupees",
        "liable to penalty which may extend to ten lakh rupees",
    ),
    63: (
        "punishable with imprisonment for a term which may extend to six months and also with a fine which may extend to five lakh rupees",
        "liable to penalty which may extend to ten lakh rupees",
    ),
}


def build_index():
    if hashlib.sha256(PDF.read_bytes()).hexdigest() != SHA256:
        raise ValueError("The input must match the verified FSSAI PDF.")
    sections, schedules = [], []
    entry = None
    in_heading = skip_chapter_title = False
    with pymupdf.open(PDF) as document:
        for page_number, page in enumerate(document, 1):
            for block in page.get_text("dict", sort=True)["blocks"]:
                for line in block.get("lines", []):
                    spans = line["spans"]
                    text = "".join(span["text"] for span in spans).strip()
                    if not text or text == str(page_number):
                        continue
                    if text in SCHEDULES:
                        entry = {"number": len(schedules) + 1, "heading": SCHEDULES[text],
                                 "page": page_number, "lines": []}
                        schedules.append(entry)
                        in_heading = False
                        continue
                    if schedules:
                        if text.startswith("K.N.CHATURVEDI"):
                            break
                        if text == "Secy. To the Govt. Of India":
                            continue
                        entry["lines"].append(text)
                        continue
                    if skip_chapter_title:
                        skip_chapter_title = False
                        continue
                    if re.fullmatch(r"CHAPTER [IVX]+", text):
                        skip_chapter_title = True
                        continue
                    match = re.fullmatch(r"(\d{1,3})\.\s*(\S.*)", text)
                    if match:
                        number = int(match[1])
                        if number != len(sections) + 1:
                            raise ValueError(f"Unexpected section {number} on page {page_number}.")
                        entry = {"number": number, "heading": match[2], "page": page_number, "lines": []}
                        sections.append(entry)
                        in_heading = True
                    elif entry:
                        if in_heading and all(span["flags"] & 16 for span in spans if span["text"].strip()):
                            entry["heading"] += " " + text
                        else:
                            entry["lines"].append(text)
                            in_heading = False
    if len(sections) != 101 or len(schedules) != 2:
        raise ValueError("Expected sections 1–101 and both schedules.")
    for entry in sections + schedules:
        entry["text"] = "\n".join(entry.pop("lines"))
        if not entry["text"]:
            raise ValueError(f"Missing text for {entry['heading']}.")
    for number, (before, after) in SUBSTITUTIONS.items():
        entry = sections[number - 1]
        pattern = r"\s+".join(re.escape(word) for word in before.split())
        entry["text"], substitutions = re.subn(pattern, after, entry["text"])
        if substitutions != 1:
            raise ValueError(f"Expected one verified amendment match for section {number}.")
        if number in (61, 63):
            entry["heading"] = entry["heading"].replace("Punishment", "Penalty", 1)
        entry["amendment"] = {
            "effective_from": "8 November 2023",
            "source": AMENDMENT,
            "commencement": COMMENCEMENT,
        }
    return {
        "title": "Food Safety and Standards Act, 2006",
        "edition": "Act No. 34 of 2006, official FSSAI publication",
        "source": SOURCE, "sha256": SHA256,
        "sections": sections, "schedules": schedules,
    }


if __name__ == "__main__":
    (DATA / "food_safety_act.json").write_text(
        json.dumps(build_index(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

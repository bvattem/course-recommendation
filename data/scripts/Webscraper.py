import requests
from bs4 import BeautifulSoup
import re
import json
from pathlib import Path

BASE_DOMAIN = "https://academiccalendars.romcmaster.ca"
BASE_PATH = "/content.php?catoid=58&navoid=12627&filter%5Bitem_type%5D=3&filter%5Bonly_active%5D=1&filter%5B3%5D=1&filter%5Bcpage%5D="
# Paths are resolved relative to this file so the script works from any clone location.
SCRIPT_DIR = Path(__file__).resolve().parent
CERT_PATH = SCRIPT_DIR / "certs" / "romcmaster_chain.pem"
OUTPUT_PATH = SCRIPT_DIR.parent / "processed" / "courses.json"

def get_text_from_siblings(start_tag, stop_tags=("strong", "h1", "h2", "h3", "h4", "h5", "h6")):
    """Collect text from siblings until we hit a stop tag."""
    parts = []
    for sib in start_tag.next_siblings:
        if getattr(sib, "name", None) in stop_tags:
            break
        if isinstance(sib, str):
            text = sib.strip()
        else:
            text = sib.get_text(" ", strip=True)
        if text:
            parts.append(text)
    return " ".join(parts)

def extract_units(title_tag):
    """Extract number of units robustly from a tag's next_sibling."""
    unit_tag = title_tag.next_sibling
    while unit_tag and (not getattr(unit_tag, 'strip', None) and not getattr(unit_tag, 'get_text', None)):
        unit_tag = unit_tag.next_sibling
    if unit_tag:
        unit_text = unit_tag.get_text() if hasattr(unit_tag, "get_text") else str(unit_tag)
        match = re.search(r'(\d+)\s*unit\(s\)', unit_text)
        return int(match.group(1)) if match else None
    return None

def extract_req(tag_name, linksoup):
    """Extract Prerequisite or Antirequisite text."""
    req_tag = linksoup.find("strong", string=lambda x: x and tag_name in x)
    parts = []
    if req_tag:
        for sib in req_tag.next_siblings:
            if getattr(sib, "name", None) == "strong":
                break
            if isinstance(sib, str):
                parts.append(sib.strip())
            else:
                parts.append(" ")
                parts.append(sib.get_text(" ", strip=True))
        return " ".join(parts).replace(f"{tag_name}(s):", "").strip()
    return None

courses = []

for page in range(1, 34):
    page_url = f"{BASE_DOMAIN}{BASE_PATH}{page}"
    soup = BeautifulSoup(requests.get(page_url, verify=str(CERT_PATH), timeout=30).text, "lxml")
    print(f"Fetched page {page} successfully")

    for a in soup.select("td.width a"):
        text = a.get_text(strip=True)
        href = a["href"]

        # Split code + title
        code, title = text.split(" - ", 1)
        detail_url = f"{BASE_DOMAIN}/{href}"

        match = re.search(r'\b[A-Z]+\s+(\d)([A-Z]{1,2})(\d)\b', code)
        level, letters, sequence = (int(match.group(1)), match.group(2), int(match.group(3))) if match else (None, None, None)

        linksoup = BeautifulSoup(requests.get(detail_url, verify=str(CERT_PATH), timeout=30).text, "html.parser")
        title_tag = linksoup.find("h1", id="course_preview_title")
        hr_tag = title_tag.find_next("hr")

        desc = get_text_from_siblings(hr_tag)
        units_text = extract_units(title_tag)
        prereq = extract_req("Prerequisite", linksoup)
        antireq = extract_req("Antirequisite", linksoup)

        courses.append({
            "code": code,
            "title": title,
            "desc": desc,
            "units": units_text, 
            "level": level,
            "letters": letters,
            "sequence": sequence,
            "prereq": prereq,
            "antireq": antireq
        })

# Write JSON once at the end
OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
with OUTPUT_PATH.open("w", encoding="utf-8") as f:
    json.dump(courses, f, indent=2, ensure_ascii=False)

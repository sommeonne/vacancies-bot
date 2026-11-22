"""Probe the DOU and Djinni feeds. Exit 1 on any failure."""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vacancies_bot.http import FetchError, fetch

DOU = "https://jobs.dou.ua/vacancies/feeds/?category=QA"
FEEDS = [
    DOU,
    DOU + "&exp=0-1",
    DOU + "&exp=1-3",
    DOU + "&exp=3-5",
    DOU + "&exp=5plus",
    "https://djinni.co/jobs/rss/?primary_keyword=QA",
    "https://djinni.co/jobs/rss/?primary_keyword=QA+Automation",
]
JSON_LD = re.compile(r'"@type"\s*:\s*"JobPosting"')


def main() -> int:
    failed = False
    first_djinni_link = None
    for url in FEEDS:
        try:
            body = fetch(url)
            items = ET.fromstring(body).findall(".//item")
        except (FetchError, ET.ParseError) as exc:
            print(f"FAIL {exc} {url}")
            failed = True
            continue
        print(f"OK {len(body.encode('utf-8'))} {len(items)} {url}")
        if not items:
            failed = True
        if first_djinni_link is None and "djinni.co" in url and items:
            first_djinni_link = items[0].findtext("link")
    if not first_djinni_link:
        print("FAIL no Djinni item link to probe")
        return 1
    try:
        page = fetch(first_djinni_link)
    except FetchError as exc:
        print(f"FAIL {exc} {first_djinni_link}")
        return 1
    found = bool(JSON_LD.search(page))
    print(f"{'OK' if found else 'FAIL'} JSON-LD JobPosting "
          f"{'present' if found else 'missing'} {first_djinni_link}")
    return 1 if failed or not found else 0


if __name__ == "__main__":
    sys.exit(main())

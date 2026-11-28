"""
Completes missing department, duration, and study_mode in ucc_undergraduate_programmes.csv
by fetching each programme_url (one request at a time, polite delay, disk-cached) for rows
with department_status == "NOT SHOWN on list page", and matches department names strictly
against ucc_departments.csv. Writes review_report.csv for any missing/unmatched rows or
flagged "Possibly same as ..." duplicates.
"""
import argparse
import csv
import html
import json
import re
import time
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_FILE = Path(__file__).resolve().parent / ".ucc_page_cache.json"


def norm_ws(val: str) -> str:
    return re.sub(r"\s+", " ", (val or "").strip())


def _strip_tags(raw_html: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", "\n", text)
    return html.unescape(text)


def _extract_from_programme_page(raw_html: str) -> tuple[str, str, str]:
    m_main = re.search(r"<main[^>]*>(.*?)</main>", raw_html, flags=re.I | re.S)
    sub = m_main.group(1) if m_main else raw_html

    dept = ""
    m_dept = re.search(
        r'<a\b[^>]*href=["\'][^"\']*/catalogue/department/[^"\']*["\'][^>]*>(.*?)</a>',
        sub,
        flags=re.I | re.S,
    )
    if m_dept:
        dept = norm_ws(html.unescape(re.sub(r"<[^>]+>", " ", m_dept.group(1))))

    duration = ""
    study_mode = ""
    badges = re.findall(
        r'<span\b[^>]*bg-white/10[^>]*>(.*?)</span>',
        sub,
        flags=re.I | re.S,
    )
    for b in badges:
        b_text = norm_ws(html.unescape(re.sub(r"<[^>]+>", " ", b)))
        if not b_text:
            continue
        if re.search(r"\b\d+\s*(?:-\s*\d+\s*)?years?\b", b_text, flags=re.I):
            if not duration:
                duration = b_text
        elif not study_mode and b_text.lower() not in ("undergraduate", "postgraduate", "degree", "diploma", "certificate"):
            study_mode = b_text

    return dept, duration, study_mode


def fetch_programme_page(url: str, cache: dict, delay: float = 0.6) -> str:
    if url in cache:
        return cache[url]
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "AttendX-UCC-Catalog-Importer/1.0 (+https://ucc.edu.gh)"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    cache[url] = body
    time.sleep(delay)
    return body


def complete_programmes(
    programmes_csv: Path,
    departments_csv: Path,
    output_csv: Path,
    review_csv: Path,
    delay: float = 0.6,
):
    with departments_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        dept_rows = list(csv.DictReader(fh))
    exact_dept_names = {norm_ws(r.get("name") or r.get("department") or "") for r in dept_rows}
    exact_dept_names.discard("")

    cache = {}
    if CACHE_FILE.exists():
        try:
            cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    with programmes_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    review_rows = []
    for row in rows:
        status = norm_ws(row.get("department_status", ""))
        url = norm_ws(row.get("programme_url") or row.get("url") or "")
        note = norm_ws(row.get("note", ""))
        prog_label = norm_ws(row.get("programme_name") or row.get("name") or row.get("programme_title") or "")

        if status.startswith("NOT SHOWN on list page") and url:
            try:
                raw_html = fetch_programme_page(url, cache, delay=delay)
                dept, duration, study_mode = _extract_from_programme_page(raw_html)
                if dept:
                    row["department"] = dept
                    row["department_status"] = "from programme page"
                else:
                    row["department"] = ""
                    review_rows.append(
                        {
                            "issue_type": "MISSING_DEPARTMENT_ON_PAGE",
                            "programme": prog_label,
                            "department": "",
                            "url": url,
                            "note": "Programme page did not list a department.",
                        }
                    )
                if duration and not norm_ws(row.get("duration", "")):
                    row["duration"] = duration
                if study_mode and not norm_ws(row.get("study_mode", "")):
                    row["study_mode"] = study_mode
            except Exception as exc:
                review_rows.append(
                    {
                        "issue_type": "FETCH_ERROR",
                        "programme": prog_label,
                        "department": norm_ws(row.get("department", "")),
                        "url": url,
                        "note": str(exc),
                    }
                )

        dept_name = norm_ws(row.get("department", ""))
        if dept_name and dept_name not in exact_dept_names:
            review_rows.append(
                {
                    "issue_type": "UNMATCHED_DEPARTMENT",
                    "programme": prog_label,
                    "department": dept_name,
                    "url": url,
                    "note": "Department name does not match ucc_departments.csv exactly.",
                }
            )
        if note.lower().startswith("possibly same as"):
            review_rows.append(
                {
                    "issue_type": "POSSIBLE_DUPLICATE",
                    "programme": prog_label,
                    "department": dept_name,
                    "url": url,
                    "note": note,
                }
            )

    CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")

    with output_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    with review_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["issue_type", "programme", "department", "url", "note"]
        )
        writer.writeheader()
        writer.writerows(review_rows)

    print(f"Wrote {len(rows)} rows to {output_csv} and {len(review_rows)} review items to {review_csv}.")


def main():
    parser = argparse.ArgumentParser(description="Complete missing UCC programme departments from catalogue pages.")
    parser.add_argument("--programmes", default=str(BASE_DIR / "seeds" / "ucc_undergraduate_programmes.csv"))
    parser.add_argument("--departments", default=str(BASE_DIR / "seeds" / "ucc_departments.csv"))
    parser.add_argument("--output", default=str(BASE_DIR / "seeds" / "ucc_undergraduate_programmes_completed.csv"))
    parser.add_argument("--review", default=str(BASE_DIR / "seeds" / "review_report.csv"))
    parser.add_argument("--delay", type=float, default=0.6)
    args = parser.parse_args()
    complete_programmes(
        Path(args.programmes),
        Path(args.departments),
        Path(args.output),
        Path(args.review),
        delay=args.delay,
    )


if __name__ == "__main__":
    main()


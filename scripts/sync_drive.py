#!/usr/bin/env python3
"""
Google Drive '국회 원자력 입법 동향' 폴더의 리포트 HTML 및 '입법 추적 DB' 시트를
로컬 GitHub Pages 저장소(reports/, data/)로 자동 동기화하는 스크립트.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

DRIVE_FOLDER_ID = "16_O1HW2SFq_W0ymHpY0IU3cWamcpGhpy"
SHEET_ID = "1hWPL-TxhPbnVvQVHuGC9KjJ2BE0W6J1RvDB4JuByQQY"
SHEET_RANGE = "법안 추적 목록!A1:L1000"

REPO_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = REPO_ROOT / "reports"
DATA_DIR = REPO_ROOT / "data"

KST = timezone(timedelta(hours=9))

# 리포트 파일로 인식할 패턴 (sites-embed 등 보조 파일 제외)
EXCLUDE_KEYWORDS = ("sites-embed", "embed", "index", "template")


class ReportMetaParser(HTMLParser):
    """개별 동향 리포트 HTML에서 제목, 소개, 핵심 수치(.fact), 요약(.callout)을 추출."""

    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.h1 = ""
        self.intro = ""
        self.facts: list[dict[str, str]] = []
        self.callout_title = ""
        self.callout_body = ""

        self._in_title = False
        self._in_h1 = False
        self._in_intro = False
        self._in_fact = False
        self._in_fact_b = False
        self._in_fact_span = False
        self._cur_fact: dict[str, str] = {}

        self._in_callout = False
        self._callout_done = False
        self._in_callout_title = False
        self._callout_depth = 0
        self._callout_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        classes = set((attr_map.get("class") or "").split())

        if tag == "title" and not self.title:
            self._in_title = True
        elif tag == "h1" and not self.h1:
            self._in_h1 = True
        elif tag == "p" and "intro" in classes and not self.intro:
            self._in_intro = True
        elif "fact" in classes and "facts" not in classes:
            self._in_fact = True
            self._cur_fact = {"value": "", "label": ""}
        elif self._in_fact and tag in ("b", "strong"):
            self._in_fact_b = True
        elif self._in_fact and tag == "span":
            self._in_fact_span = True
        elif "callout" in classes and not self._callout_done:
            self._in_callout = True
            self._callout_depth = 1
        elif self._in_callout:
            self._callout_depth += 1
            if "callout-title" in classes:
                self._in_callout_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "h1":
            self._in_h1 = False
        elif tag == "p" and self._in_intro:
            self._in_intro = False
        elif self._in_fact and tag in ("b", "strong"):
            self._in_fact_b = False
        elif self._in_fact and tag == "span":
            self._in_fact_span = False
        elif self._in_fact and tag == "div":
            val = self._cur_fact.get("value", "").strip()
            lbl = self._cur_fact.get("label", "").strip()
            if val or lbl:
                self.facts.append({"value": val, "label": lbl})
            self._in_fact = False
            self._cur_fact = {}

        if self._in_callout:
            if self._in_callout_title and tag in ("span", "div", "p", "strong", "h3"):
                self._in_callout_title = False
            self._callout_depth -= 1
            if self._callout_depth <= 0:
                self._in_callout = False
                self._callout_done = True
                self.callout_body = re.sub(r"\s+", " ", "".join(self._callout_parts)).strip()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._in_h1:
            self.h1 += data
        if self._in_intro:
            self.intro += data
        if self._in_fact_b:
            self._cur_fact["value"] += data
        elif self._in_fact_span:
            self._cur_fact["label"] += data
        if self._in_callout:
            if self._in_callout_title:
                self.callout_title += data
            else:
                self._callout_parts.append(data)


def run_cli(args: list[str]) -> str:
    proc = subprocess.run(args, capture_output=True, text=True, check=True)
    return proc.stdout


def extract_period_and_sort_key(filename: str, modified_time: str) -> tuple[str, str]:
    """파일명에서 날짜(YYYY-MM-DD 또는 YYYY-MM)를 추출하고 정렬 키를 생성."""
    stem = Path(filename).stem
    m_full = re.search(r"(\d{4}-\d{2}-\d{2})", stem)
    if m_full:
        date_str = m_full.group(1)
        return date_str, f"{date_str}T23:59:59Z"
    m_ym = re.search(r"(\d{4}-\d{2})", stem)
    if m_ym:
        ym = m_ym.group(1)
        # modifiedTime에서 날짜 부분을 보정해 같은 월 안에서도 순서 보장
        mod_day = modified_time[:10] if len(modified_time) >= 10 else f"{ym}-01"
        if mod_day.startswith(ym):
            return ym, modified_time
        return ym, f"{ym}-01T00:00:00Z"
    return modified_time[:10], modified_time


def is_report_html(item: dict[str, Any]) -> bool:
    name = (item.get("name") or "").lower()
    mime = (item.get("mimeType") or "").lower()
    if not (name.endswith(".html") or name.endswith(".htm") or mime == "text/html"):
        return False
    if any(kw in name for kw in EXCLUDE_KEYWORDS):
        return False
    return True


def sync_reports() -> list[dict[str, Any]]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    raw = run_cli(["gdrive", "readonly", "ls", DRIVE_FOLDER_ID, "--json"])
    items: list[dict[str, Any]] = json.loads(raw)

    # 동일 파일명이 여러 개 있으면 modifiedTime 최신 1건만 유지
    by_name: dict[str, dict[str, Any]] = {}
    for item in items:
        if not is_report_html(item):
            continue
        name = item["name"]
        prev = by_name.get(name)
        if prev is None or (item.get("modifiedTime", "") > prev.get("modifiedTime", "")):
            by_name[name] = item

    reports: list[dict[str, Any]] = []
    for name, item in by_name.items():
        dest = REPORTS_DIR / name
        run_cli(["gdrive", "readonly", "download", item["id"], "--out", str(dest)])

        html_text = dest.read_text(encoding="utf-8", errors="replace")
        parser = ReportMetaParser()
        parser.feed(html_text)

        title = re.sub(r"\s+", " ", (parser.h1 or parser.title or Path(name).stem)).strip()
        intro = re.sub(r"\s+", " ", parser.intro).strip()
        callout_title = re.sub(r"\s+", " ", parser.callout_title).strip()
        callout_body = parser.callout_body
        period, sort_key = extract_period_and_sort_key(name, item.get("modifiedTime", ""))

        reports.append(
            {
                "id": Path(name).stem,
                "filename": name,
                "path": f"reports/{name}",
                "driveId": item["id"],
                "driveUrl": f"https://drive.google.com/file/d/{item['id']}/view",
                "modifiedTime": item.get("modifiedTime", ""),
                "size": int(item.get("size", 0) or 0),
                "period": period,
                "sortKey": sort_key,
                "title": title,
                "intro": intro,
                "facts": parser.facts[:4],
                "callout": {
                    "title": callout_title,
                    "body": callout_body,
                }
                if (callout_title or callout_body)
                else None,
            }
        )

    # 최신 리포트가 맨 위로 오도록 정렬
    reports.sort(key=lambda r: (r["sortKey"], r["modifiedTime"], r["filename"]), reverse=True)
    return reports


def parse_hyperlink_formula(raw_val: str) -> tuple[str, str]:
    """=HYPERLINK("url", "label") 수식에서 (label, url) 추출."""
    val = (raw_val or "").strip()
    m = re.match(r'^=HYPERLINK\(\s*"([^"]+)"\s*[,;]\s*"([^"]+)"\s*\)$', val, re.IGNORECASE)
    if m:
        return m.group(2).strip(), m.group(1).strip()
    if val.startswith("http://") or val.startswith("https://"):
        return "원문 보기", val
    return val, ""


def sync_bills() -> list[dict[str, str]]:
    formatted_raw = run_cli(
        [
            "gsheets",
            "readonly",
            "read",
            SHEET_ID,
            SHEET_RANGE,
            "--value-render-option",
            "FORMATTED_VALUE",
            "--json",
        ]
    )
    formula_raw = run_cli(
        [
            "gsheets",
            "readonly",
            "read",
            SHEET_ID,
            SHEET_RANGE,
            "--value-render-option",
            "FORMULA",
            "--json",
        ]
    )

    formatted_rows: list[list[Any]] = json.loads(formatted_raw)
    formula_rows: list[list[Any]] = json.loads(formula_raw)

    if not formatted_rows:
        return []

    bills: list[dict[str, str]] = []
    for idx in range(1, len(formatted_rows)):
        row = formatted_rows[idx]
        if not any(str(cell).strip() for cell in row):
            continue
        f_row = formula_rows[idx] if idx < len(formula_rows) else []

        def col(i: int, src: list[Any] = row) -> str:
            return str(src[i]).strip() if i < len(src) and src[i] is not None else ""

        source_label, source_url = parse_hyperlink_formula(col(11, f_row))
        if not source_label:
            source_label = col(11)

        bills.append(
            {
                "month": col(0),
                "type": col(1),
                "proposedDate": col(2),
                "billNo": col(3),
                "billName": col(4),
                "proposer": col(5),
                "topic": col(6),
                "summary": col(7),
                "initialStatus": col(8),
                "latestStatus": col(9),
                "statusUpdated": col(10),
                "sourceLabel": source_label,
                "sourceUrl": source_url,
            }
        )

    return bills


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    reports = sync_reports()
    bills = sync_bills()
    now_kst = datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")

    manifest = {
        "updatedAt": now_kst,
        "driveFolderUrl": f"https://drive.google.com/drive/folders/{DRIVE_FOLDER_ID}",
        "sheetUrl": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
        "reportCount": len(reports),
        "billCount": len(bills),
        "reports": reports,
    }

    (DATA_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (DATA_DIR / "bills.json").write_text(
        json.dumps({"updatedAt": now_kst, "count": len(bills), "bills": bills}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Synced {len(reports)} reports and {len(bills)} bills at {now_kst}.")


if __name__ == "__main__":
    main()

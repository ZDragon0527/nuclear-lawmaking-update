# 국회 원자력·원전 입법 동향 아카이브

제22대 국회 원자력·원전 관련 입법 동향 리포트와 누적 입법 추적 DB를 자동으로 아카이빙하는 GitHub Pages 포털입니다.

- **아카이브 포털**: https://zdragon0527.github.io/nuclear-lawmaking-update/
- **원본 Google Drive 폴더**: [국회 원자력 입법 동향](https://drive.google.com/drive/folders/16_O1HW2SFq_W0ymHpY0IU3cWamcpGhpy)
- **누적 DB**: [입법 추적 DB (Google Sheets)](https://docs.google.com/spreadsheets/d/1hWPL-TxhPbnVvQVHuGC9KjJ2BE0W6J1RvDB4JuByQQY/edit)

## 구조

- `index.html`: 동적 아카이브 포털 (최신 동향, 월별 아카이브, 누적 입법 추적 DB 검색·필터)
- `viewer.html`: 개별 리포트 전용 뷰어 (리포트 간 빠른 전환 지원)
- `reports/`: Google Drive에서 동기화된 개별 리포트 HTML 원본
- `data/manifest.json`: 리포트 목록 및 메타데이터 (자동 생성)
- `data/bills.json`: `입법 추적 DB` 시트 기반 누적 법안 데이터 (자동 생성)
- `scripts/sync_drive.py`: Google Drive 및 Google Sheets → GitHub 저장소 동기화 스크립트

## 자동 동기화 일정

- **제미나이 예약작업**: 매월 28일 18:00 (KST) — Google Drive 폴더에 신규 리포트 저장 및 시트 업데이트
- **아카이브 자동 동기화**: 매월 28일 19:00 (KST) — `python3 scripts/sync_drive.py` 실행 후 변경분 자동 커밋·푸시 → GitHub Pages 자동 배포

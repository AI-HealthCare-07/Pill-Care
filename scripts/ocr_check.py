"""실제 CLOVA로 사진을 인식해 약 이름 추출 결과를 비교한다 (OCR 개선 확인용).

사용법 (프로젝트 폴더, 서버 DB가 켜져 있어야 함):
    uv run python scripts/ocr_check.py 사진1.jpg 사진2.jpg --type DRUG_PACKAGE
    uv run python scripts/ocr_check.py 사진*.jpg --type DRUG_PACKAGE --save-json "Claude outputs/clova"
출력: 사진별 v9.7 약 후보 / 포장 제품명 후보(점수) / DB 매칭 결과.
--save-json: CLOVA 원본 응답을 저장 (규칙 조정용). 처방전·약봉투처럼 개인정보가 있는 사진은 저장하지 말 것.
"""

import argparse
import asyncio
import json
from pathlib import Path

from tortoise import Tortoise

from app.core import config
from app.core.db.databases import TORTOISE_ORM
from app.services import ocr_v97
from app.services.drug_matching import match_drug_name
from app.services.ocr_client import ClovaOcrClient
from app.services.package_name import resolve_package_names

MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="+", type=Path)
    ap.add_argument("--type", default="DRUG_PACKAGE", choices=["PRESCRIPTION", "PILL_ENVELOPE", "DRUG_PACKAGE"])
    ap.add_argument("--save-json", type=Path)
    args = ap.parse_args()
    if not (config.CLOVA_OCR_URL and config.CLOVA_OCR_SECRET):
        raise SystemExit(".env에 CLOVA_OCR_URL, CLOVA_OCR_SECRET이 필요합니다.")
    await Tortoise.init(config=TORTOISE_ORM)
    client = ClovaOcrClient(config.CLOVA_OCR_URL, config.CLOVA_OCR_SECRET)
    try:
        for path in args.images:
            out = await client.recognize(path.read_bytes(), MIME.get(path.suffix.lower(), "image/jpeg"))
            clova = out.raw_response["clova"]
            v97 = ocr_v97.parse_payload(clova) or {}
            print(f"\n=== {path.name} (자동 분류: {v97.get('detected_type')}) ===")
            print("v9.7 약 후보:", [m["drug_name"] for m in v97.get("medications", [])])
            if args.type == "DRUG_PACKAGE" or v97.get("detected_type") == "packaging":
                for n in await resolve_package_names(clova, limit=5):
                    match = await match_drug_name(n.text)
                    top = match.candidates[0]["item_name"] if match.candidates else "-"
                    print(
                        f"  제품명 후보 {n.text!r} 점수 {n.score} (글자 {n.prominence}, DB {n.db_score}) → {match.status} {top}"
                    )
            if args.save_json:
                args.save_json.mkdir(parents=True, exist_ok=True)
                target = args.save_json / f"{path.stem}.json"
                target.write_text(json.dumps(clova, ensure_ascii=False), encoding="utf-8")
                print("  저장:", target)
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(main())

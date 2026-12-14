"""실제 CLOVA로 사진을 인식해 약 이름 후보를 확인한다 (OCR 파트 Raw V2.2 엔진 + 팀 DB).

사용법 (프로젝트 폴더, DB가 켜져 있어야 함):
    uv run python -m scripts.ocr_check 사진1.jpg 사진2.jpg
    uv run python -m scripts.ocr_check 사진*.jpg --save-json "Claude outputs/clova"
출력: 사진별 v9.7 약 후보 / 엔진 후보(품목코드·점수·함량 대조). 저장한 JSON은 scripts.ocr_eval로 일괄 평가 가능.
--save-json: CLOVA 원본 응답 저장. 처방전·약봉투처럼 개인정보가 있는 사진은 저장하지 말 것.
"""

import argparse
import asyncio
import json
from pathlib import Path

from tortoise import Tortoise

from app.core import config
from app.core.db.databases import TORTOISE_ORM
from app.services import ocr_v97, ocr_yejin
from app.services.ocr_client import ClovaOcrClient

MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="+", type=Path)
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
            hits, pages = await ocr_yejin.name_candidates(clova)
            for h in hits[:5]:
                b = ocr_yejin.brief(h)
                flag = " (함량 불일치로 선택 막힘)" if b["selection_blocked"] else ""
                print(
                    f"  {ocr_yejin.ocr_name(h, pages)!r} → {b['name']} [{b['item_seq']}] 점수 {b['score']} 함량 {b['strength_status']}{flag}"
                )
            if not hits:
                print("  엔진 후보 없음 (DB에 없는 약이거나 이름 글자를 못 읽음)")
            if args.save_json:
                args.save_json.mkdir(parents=True, exist_ok=True)
                (args.save_json / f"{path.stem}.json").write_text(
                    json.dumps(clova, ensure_ascii=False), encoding="utf-8"
                )
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(main())

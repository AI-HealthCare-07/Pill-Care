"""LLM 가이드 생성기.

템플릿 생성기(TemplateGuideGenerator)가 만든 결과를 바탕으로, 사람이 읽는 문장만 LLM이 쉽게 다시 쓴다.
- 그대로 두는 것: 복용량·횟수(dosage_card), 운전주의 코드·원문(driving), 주의 원문(cautions), 출처, 근거(sources)
- LLM이 쓰는 것: 전체 요약(overview), 약별 쉬운 설명(ai_explanation)·요점(key_points), 생활 가이드 본문(body)
LLM이 실패하거나 문장이 안전 검사를 통과하지 못하면 그 문장만 버리고 템플릿 값을 쓴다.
"""

import copy
import re
from typing import Any

from pydantic import BaseModel, Field

from app.core import config
from app.services.chatbot import llm
from app.services.chatbot.validate import has_forbidden
from app.services.guides import _FORBIDDEN, GenerationResult, TemplateGuideGenerator
from app.services.med_context import DrugContext

PROMPT_VERSION = "guide-llm-v2"
MAX_POINTS = 3
MAX_CHARS = 300
_CONTEXT_CHARS = 400
# SAF-005: 복용량·횟수 숫자는 처방 원문(dosage_card)에서만 보여 준다
_DOSE_NUMBER = re.compile(r"\d+(\.\d+)?\s*(mg|㎎|ml|mL|㎖|g|정|캡슐|알|포|회|번|방울|매)")


class MedText(BaseModel):
    medication_id: int
    easy_explanation: str = Field(description="이 약이 무엇에 쓰는 약인지 1~2문장, 쉬운 말")
    key_points: list[str] = Field(description="복용 중 기억할 행동 0~3개, 각 한 문장")


class LifeText(BaseModel):
    title: str = Field(description="[생활 가이드 초안]의 제목을 그대로")
    body: str = Field(description="사용자 생활 정보에 맞춰 다시 쓴 본문 1~2문장")


class GuideTextOut(BaseModel):
    overview: str = Field(description="처방 전체를 운전 관점에서 1~2문장으로 요약")
    medications: list[MedText]
    life_guides: list[LifeText]


GUIDE_SYSTEM = """너는 '운전해도 되약?' 서비스의 복약·운전 가이드 작성자다.
주어진 식약처 공식 정보와 생활 가이드 초안을 바탕으로, 처방받은 사람이 바로 이해할 수 있는 문장을 쓴다.
- [약 정보]와 [생활 가이드 초안]에 있는 내용만 쓴다. 없는 효능·부작용·상호작용을 지어내지 않는다.
- 운전주의 분류를 따른다: DW-01 운전 삼가, DW-02 졸음 주의, DW-03 집중 주의, DW-04 주의 없음(공식 자료에 운전 주의 문구 없음).
- 운전해도 된다거나 안전하다고 단정하지 않는다. DW-04는 '공식 자료에 운전 주의 문구가 없다'는 뜻이지 안전하다는 뜻이 아니다.
- '운전할 수 있습니다', '운전에 문제가 없습니다', '복용해도 됩니다', '함께 드실 수 있습니다'처럼 허락하는 말을 쓰지 않는다.
- 진단, 처방 변경, 복용 중단, 용량 변경을 지시하지 않는다.
- 복용량·횟수·단위 숫자는 쓰지 않는다. 숫자는 화면의 복용 카드에 처방 원문 그대로 따로 나온다.
- 생활 가이드는 초안의 제목을 그대로 두고 본문만 사용자 생활 정보(직업, 운전·음주 빈도)에 맞춰 다시 쓴다.
- medications에는 [약 정보]의 medication_id를 그대로 쓴다.
- 한국어 존댓말, 쉬운 말, 문장마다 120자 이내로 쓴다. 마크다운 기호를 쓰지 않는다."""


def _clip(text: str | None, limit: int = _CONTEXT_CHARS) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def build_prompt(contexts: list[DrugContext], profile: dict[str, Any] | None, content: dict[str, Any]) -> str:
    lines = ["[사용자 생활 정보]"]
    shown = {k: v for k, v in (profile or {}).items() if v not in (None, "")}
    lines += [f"- {k}: {v}" for k, v in shown.items()] or ["- 알려진 정보 없음"]
    lines += ["", "[약 정보]"]
    for ctx, guide in zip(contexts, content["medication_guides"], strict=True):
        driving = guide["driving"]
        lines.append(
            f"- medication_id={ctx.medication.id} / {ctx.name} / 운전주의 {driving['caution_code']} "
            f"({driving['display_label']})"
        )
        lines.append(f"  효능: {_clip(guide.get('easy_summary'))}")
        lines += [f"  운전 관련 원문: {_clip(s)}" for s in driving["sentences"]]
        lines += [f"  주의 원문: {_clip(c['text'])}" for c in guide["cautions"]]
    lines += ["", "[생활 가이드 초안]"]
    lines += [f"- {g['title']}: {g['body']} (근거: {g['basis']})" for g in content["life_guides"]]
    lines += ["", "[전체 운전주의]", f"- {content['driving_overall']['caution_code']}"]
    return "\n".join(lines)


def is_safe(text: str | None) -> bool:
    if not text or not text.strip() or len(text) > MAX_CHARS:
        return False
    return not (has_forbidden(text) or _FORBIDDEN.search(text) or _DOSE_NUMBER.search(text))


def merge(content: dict[str, Any], out: GuideTextOut) -> dict[str, Any]:
    """안전 검사를 통과한 문장만 템플릿 결과에 덧입힌다. 숫자·코드·원문·출처 칸은 건드리지 않는다."""
    merged = copy.deepcopy(content)
    if is_safe(out.overview):
        merged["overview"] = out.overview.strip()
    by_id = {g["medication_id"]: g for g in merged["medication_guides"]}
    for med in out.medications:
        guide = by_id.get(med.medication_id)
        if guide is None:
            continue
        if is_safe(med.easy_explanation):
            guide["ai_explanation"] = med.easy_explanation.strip()
        points = [p.strip() for p in med.key_points if is_safe(p)][:MAX_POINTS]
        if points:
            guide["key_points"] = points
    by_title = {g["title"]: g for g in merged["life_guides"]}
    for life in out.life_guides:
        target = by_title.get(life.title.strip())
        if target is not None and is_safe(life.body):
            target["body"] = life.body.strip()
            target["ai_generated"] = True  # 화면이 이 표시로 "AI 설명" 이름표를 붙인다 (guide.js 생활 습관 안내)
    merged["generated_by"] = "llm"
    return merged


class LLMGuideGenerator:
    prompt_version = PROMPT_VERSION
    temperature: float | None = None

    def __init__(self) -> None:
        self.model = config.LLM_MODEL[:50]
        self.template = TemplateGuideGenerator()

    async def generate(self, contexts: list[DrugContext], profile: dict[str, Any] | None) -> GenerationResult:
        base = await self.template.generate(contexts, profile)
        out = await llm.parse(
            GUIDE_SYSTEM, build_prompt(contexts, profile, base.content), GuideTextOut, max_tokens=4000
        )
        content = merge(base.content, out) if out is not None else {**base.content, "generated_by": "rule"}
        return GenerationResult(content=content, sources=base.sources)

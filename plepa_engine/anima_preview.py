"""
plepa_engine.anima_preview
생성하지 않고 애니마에 들어갈 최종 문구를 미리 봅니다. 화면, 진단, scripts/check_prompt.py가 함께 씁니다.

배경 프리셋과 `--custom-pos`는 실행할 때 정해지므로 들어 있지 않습니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence, Tuple

from plepa_engine import anima, anima_pairs, anima_worlds
from plepa_engine.prompt_builder import assemble_sdxl_prompt


@dataclass(frozen=True)
class Preview:
    positive: str
    negative: str
    regions: Tuple[Tuple[str, str], ...] = ()  # 2~3인 포즈의 (자리 이름, 그 사람의 문구)


def current_checkpoint() -> str:
    from plepa_engine.services.config_service import default_config_service

    return anima.resolve_checkpoint(type("Params", (), {"ckpt": None})(), default_config_service.get_config())


def preview(char: Any, pose: Any, ckpt_name: str, co_chars: Sequence[Any] = ()) -> Preview:
    """캐릭터와 포즈 하나의 최종 문구. 함께 나올 사람이 모자라면 ValueError입니다."""
    meta = anima_pairs.pair_meta(pose)
    if not meta:
        positive, _, nude = assemble_sdxl_prompt(char, anima_worlds.dress(pose, char), bg_prompt=anima_worlds.fixed_background(pose) or "",
                                                 checkpoint_name=ckpt_name)
        return Preview(*anima.convert_prompts(positive, anima_worlds.negative_for(pose, None), char.gender, nude, ckpt_name))
    cast, reason = anima_pairs.resolve_cast(char, co_chars, pose)
    if not cast:
        raise ValueError(reason)
    pair = anima_pairs.assemble_pair_prompts(cast, pose)
    positive, negative = anima.convert_prompts(pair.positive, pair.negative_add, "", False, ckpt_name)
    names = [f"{slot['role']}: {person.name or person.prefix}" for slot, person in zip(meta["slots"], cast)]
    return Preview(positive, negative, tuple(zip(names, (text for text, _ in pair.regions))))

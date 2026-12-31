"""
plepa_engine.anima
애니마(Anima) 엔진 전용 설정 해석, 프롬프트 변환, 워크플로우 생성.

조립기(prompt_builder)가 만든 태그 문구를 마지막 단계에서 애니마 형식으로 바꿉니다.
캐릭터와 포즈 파일의 형식은 본진(SDXL)과 같아서 두 폴더가 서로 주고받을 수 있습니다.
다인 포즈의 자리 배정과 프롬프트는 anima_pairs가 맡습니다. 얼굴·손 보정은 아직 검증 전이라 쓰지 않습니다.
"""

from __future__ import annotations

import random
import re
from dataclasses import replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from plepa_engine.anima_profiles import DEFAULT, AnimaProfile, matching_file, profile_for
from plepa_engine.config import (
    ANIMA_CFG_OFF_FROM,
    ANIMA_CLIP,
    ANIMA_VAE,
    DEFAULT_ANIMA_CFG,
    DEFAULT_ANIMA_CKPT,
    DEFAULT_ANIMA_HEIGHT,
    DEFAULT_ANIMA_SAMPLER,
    DEFAULT_ANIMA_SCHEDULER,
    DEFAULT_ANIMA_STEPS,
    DEFAULT_ANIMA_WIDTH,
    DEFAULT_UPSCALER,
)
from plepa_engine.graph_builder import WorkflowGraph

ENGINE = "anima"

# 다인 포즈에 필요한 노드 (노드 이름: 들어 있는 곳)
REQUIRED_CUSTOM_NODES: Dict[str, str] = {
    "ModelPatchLoader": "ComfyUI 최신판",
    "AnimaLLLiteApply": "ComfyUI 최신판",
}

# 모델별 품질 문구(anima_profiles) 뒤에 언제나 붙는 네거티브
_COMMON_NEGATIVE = "bad anatomy, extra arms, extra hands, extra person, child"
_CLOTHED_NEGATIVE = "nsfw, nude"
_OTOKONOKO_NEGATIVE = "large breasts, medium breasts"
_OTOKONOKO_PENETRATION_RE = re.compile(r"\b(?:missionary|doggystyle|sex from behind)\b", re.IGNORECASE)
_OTOKONOKO_SEX_POS = "anal, (otokonoko penis, visible small erect penis, testicles:1.25)"
_OTOKONOKO_SEX_NEG = "pussy, vaginal, female genitalia"

_COUNT_TAG_RE = re.compile(r"^(?:\d\+?(?:girl|boy)s?|solo)$", re.IGNORECASE)
_SDXL_ONLY_TAGS = {"unholy-aesthetic", "unholy-detailing"}
# SDXL 파이프라인이 착의 성인 포즈에 강제 주입하는 단추 셔츠 문구는 오프숄더·네글리제 의상을 변형시키므로 애니마에서 뺍니다.
_SDXL_AUTO_BLOAT_RE = re.compile(
    r"fully buttoned shirt|buttoned clothes,\s*covered breasts,\s*covered chest",
    re.IGNORECASE,
)
_CLOSED_EYES_RE = re.compile(r"(?<!half[- ])\b(?:eyes closed|closed eyes)\b", re.IGNORECASE)
_EYE_DESC_RE = re.compile(r"\beyes\b", re.IGNORECASE)
_FROM_BEHIND_RE = re.compile(r"\b(?:from behind|back view)\b", re.IGNORECASE)
_FRONT_CLEAVAGE_RE = re.compile(
    r"\b(?:(?:generous|soft|deep|massive|overflowing)\s+)*(?:cleavage(?:\s+cutout)?|(?:deep(?:ly)?\s+)?(?:plunging|low)\s+neckline|sweetheart\s+neckline)\b",
    re.IGNORECASE,
)


def _strip_front_cleavage(tag: str) -> str:
    """뒤돌아보기 구도에서 앞면 가슴골/네크라인 강조 구절만 빼고 나머지 의상·체형 태그는 유지합니다."""
    if not _FRONT_CLEAVAGE_RE.search(tag):
        return tag
    m = re.match(r"^\((.+)(:\s*[\d.]+)\)$", tag.strip())
    inner, weight = (m.group(1), m.group(2)) if m else (tag, "")
    cleaned = ", ".join(
        p.strip() for p in inner.split(",") if p.strip() and not _FRONT_CLEAVAGE_RE.search(p)
    )
    if not cleaned:
        return ""
    return f"({cleaned}{weight})" if weight else cleaned
# 애니마는 `artist:이름`을 거의 무시하고 `@이름`에만 반응합니다.
_ARTIST_PREFIX_RE = re.compile(r"\bartist\s*:\s*@?", re.IGNORECASE)
_ARTIST_TAG_RE = re.compile(r"\(*@")
_NO_ARTIST = "@none"  # `artist:none`: 기본 작가 태그도 쓰지 않음
_NO_SKIN = "skin:none"  # 기본 피부 광택을 쓰지 않음
_OWN_SKIN_RE = re.compile(r"skin:none|\b(?:shiny|glistening|wet|matte|dewy|oiled|oily) skin\b", re.IGNORECASE)
_WET_SCENE_RE = re.compile(r"\b(?:rain\w*|umbrella|water|swim\w*|bath|shower|pool|beach|onsen)\b", re.IGNORECASE)
_SHINY_CLOTH_RE = re.compile(r"\b(?:leather|latex|satin|silk\w*|glossy|shiny|metallic|swimsuit)\b", re.IGNORECASE)


def is_anima_checkpoint(name: Any) -> bool:
    """파일 이름으로 애니마 모델인지 판별합니다. animagine은 SDXL 모델이라 제외합니다."""
    low = str(name or "").lower()
    return "anima" in low and "animagine" not in low


def _pick(*values: Any) -> Any:
    return next((v for v in values if v is not None and str(v).strip()), None)


def resolve_checkpoint(params: Any, conf: Dict[str, Any]) -> str:
    """실효 애니마 체크포인트. SDXL 파일이 지정되면 ComfyUI 오류로 이어지므로 미리 막습니다."""
    name = str(_pick(params.ckpt, conf.get("anima_ckpt"), DEFAULT_ANIMA_CKPT)).strip()
    if not is_anima_checkpoint(name):
        raise ValueError(
            f"애니마 엔진에서 쓸 수 없는 체크포인트입니다: {name}\n"
            "이름에 'anima'가 들어간 모델을 골라 주십시오. SDXL 모델은 본진 폴더에서 씁니다."
        )
    return name


def resolve_params(params: Any, conf: Dict[str, Any]) -> Tuple[int, int, int, float, str, str]:
    """생성 값 우선순위: 직접 준 값 > 설정의 anima_* > 모델별 권장값.

    설정 파일에는 공통 기본값이 늘 채워져 있으므로, 기본값과 같으면 고른 적이 없다고 보고 모델 권장값을 씁니다."""
    best = profile_for(resolve_checkpoint(params, conf))

    def pick(name: str) -> Any:
        saved = conf.get(f"anima_{name}")
        return _pick(getattr(params, name), None if saved == getattr(DEFAULT, name) else saved, getattr(best, name))

    return (
        int(_pick(params.width, conf.get("anima_width"), DEFAULT_ANIMA_WIDTH)),
        int(_pick(params.height, conf.get("anima_height"), DEFAULT_ANIMA_HEIGHT)),
        int(pick("steps")),
        float(pick("cfg")),
        str(pick("sampler")),
        str(pick("scheduler")),
    )


def _split_top_level(text: str) -> List[str]:
    """괄호 안의 쉼표는 건드리지 않고 태그를 나눕니다."""
    tags, depth, buf = [], 0, ""
    for ch in text:
        depth = max(0, depth + (ch == "(") - (ch == ")"))
        if ch == "," and depth == 0:
            tags.append(buf.strip())
            buf = ""
        else:
            buf += ch
    tags.append(buf.strip())
    return [t for t in tags if t]


def convert_positive(prompt: str, *, is_nude: bool = False, profile: AnimaProfile = DEFAULT) -> str:
    """SDXL 긍정 프롬프트를 애니마용으로 바꿉니다.

    BREAK를 없애고, 중복 태그와 SDXL 전용 태그를 빼고, 품질 → 인원수 → 나머지 순서로 놓습니다.
    작가 태그는 `(artist:이름:0.9)`를 `(@이름:0.9)`로 바꾸고, 하나도 없으면 모델의 기본 작가 태그를 맨 뒤에 붙입니다.
    """
    prompt = _ARTIST_PREFIX_RE.sub("@", prompt or "")
    tags = _split_top_level(re.sub(r"\s*,?\s*\bBREAK\b\s*,?\s*", ", ", prompt or ""))
    closed_eyes = bool(_CLOSED_EYES_RE.search(prompt or ""))
    from_behind = bool(_FROM_BEHIND_RE.search(prompt or ""))
    quality = _split_top_level(profile.positive) + ([] if is_nude else ["safe"])
    seen = {t.lower() for t in quality} | _SDXL_ONLY_TAGS
    counts: List[str] = []
    rest: List[str] = []
    for tag in tags:
        if from_behind:
            tag = _strip_front_cleavage(tag)
            if not tag:
                continue
        key = tag.lower()
        if key in seen or _SDXL_AUTO_BLOAT_RE.search(tag):
            continue
        if closed_eyes and _EYE_DESC_RE.search(tag) and not _CLOSED_EYES_RE.search(tag):
            continue
        seen.add(key)
        (counts if _COUNT_TAG_RE.match(tag) else rest).append(tag)
    artists = [t for t in rest if _ARTIST_TAG_RE.match(t)]
    if not artists:
        rest += _split_top_level(profile.artists)
    return ", ".join(t for t in quality + counts + rest if t.lower() != _NO_ARTIST)


def build_negative(
    custom_neg: Optional[str] = None, *, is_nude: bool = False, gender: str = "", profile: AnimaProfile = DEFAULT,
) -> str:
    """SDXL용 긴 네거티브 대신 애니마용 짧은 네거티브를 만듭니다."""
    parts = [profile.negative, _COMMON_NEGATIVE]
    if not is_nude:
        parts.append(_CLOTHED_NEGATIVE)
    if str(gender or "").strip().lower() == "otokonoko":
        parts.append(_OTOKONOKO_NEGATIVE)
    if custom_neg and custom_neg.strip():
        parts.append(custom_neg.strip(" ,"))
    return ", ".join(parts)


def _skin_gloss(positive: str, profile: AnimaProfile) -> Tuple[str, str]:
    """모델의 기본 피부 광택 (긍정, 부정). 비 오는 장면과 윤기 있는 옷감은 부정 문구에서 막지 않습니다."""
    text = positive or ""
    if not profile.skin or _OWN_SKIN_RE.search(text):
        return "", ""
    dropped = ({"rain", "water drops"} if _WET_SCENE_RE.search(text) else set()) | (
        {"(shiny clothes:1.3)", "clothes highlights"} if _SHINY_CLOTH_RE.search(text) else set())
    return profile.skin, ", ".join(t for t in _split_top_level(profile.skin_negative) if t not in dropped)


def convert_prompts(
    positive: str, custom_neg: Optional[str], gender: str, is_nude: bool, ckpt_name: str = "",
) -> Tuple[str, str]:
    """SDXL 조립 결과를 애니마용 (긍정, 부정) 프롬프트로 바꿉니다."""
    profile = profile_for(ckpt_name)
    skin, skin_negative = _skin_gloss(positive, profile) if not is_nude else ("", "")
    pos = convert_positive(", ".join(t for t in (positive, skin) if t), is_nude=is_nude, profile=profile)
    is_oto_sex = str(gender or "").strip().lower() == "otokonoko" and bool(_OTOKONOKO_PENETRATION_RE.search(pos))
    if is_oto_sex:
        pos = f"{pos}, {_OTOKONOKO_SEX_POS}"
    closed_neg = "open eyes" if _CLOSED_EYES_RE.search(pos) else ""
    extra_neg = ", ".join(t for t in (skin_negative, closed_neg, _OTOKONOKO_SEX_NEG if is_oto_sex else "", custom_neg) if t)
    neg = build_negative(extra_neg, is_nude=is_nude, gender=gender, profile=profile)
    return ", ".join(t for t in _split_top_level(pos) if t.lower() != _NO_SKIN), neg


def filter_loras(loras: Sequence[Tuple[str, float]]) -> Tuple[List[Tuple[str, float]], List[str]]:
    """애니마용 LoRA만 남깁니다. 돌려주는 값은 (쓸 목록, 뺀 파일 이름)입니다."""
    usable = [(n, w) for n, w in loras if is_anima_checkpoint(n)]
    return usable, [n for n, _ in loras if not is_anima_checkpoint(n)]


def _apply_pair_guides(graph: WorkflowGraph, model: Any, clip: Any, positive: Any, guides: Any) -> Tuple[Any, Any]:
    """사람별 문구를 각자의 영역에만 걸고, 모델에 깊이 가이드를 붙입니다."""
    for text, mask_name in guides.regions:
        region = graph.out(graph.add_node("CLIPTextEncode", clip=clip, text=text), 0)
        mask = graph.out(graph.add_node("LoadImageMask", image=mask_name, channel="red"), 0)
        region = graph.out(
            graph.add_node("ConditioningSetMask", conditioning=region, mask=mask, strength=1.0, set_cond_area="default"), 0
        )
        positive = graph.out(graph.add_node("ConditioningCombine", conditioning_1=positive, conditioning_2=region), 0)
    if guides.depth is not None:
        depth = guides.depth
        patch = graph.out(graph.add_node("ModelPatchLoader", name=depth.model), 0)
        image = graph.out(graph.add_node("LoadImage", image=depth.image_name), 0)
        model = graph.out(graph.add_node(
            "AnimaLLLiteApply", model=model, model_patch=patch, image=image, strength=depth.strength,
            start_percent=depth.start_percent, end_percent=depth.end_percent,
        ), 0)
    return model, positive


def _add_sampler(graph: WorkflowGraph, common: Dict[str, Any], *, latent: Any, seed: int, cfg: float) -> str:
    """앞은 원래 CFG, 끝부분은 CFG 1로 이어 그립니다. 더 일찍 끄면 표정이 약해집니다(16/30에서 확인).

    뒷부분은 시드를 1 올립니다. euler_ancestral처럼 노이즈를 새로 섞는 샘플러가 앞부분의 노이즈를 되풀이하지 않게 합니다.
    네거티브에 끝 지점만 거는 방식은 쓰지 않습니다. 빈 네거티브에 CFG가 그대로 곱해져 그림이 깨질 수 있습니다."""
    steps = common["steps"]
    switch = round(steps * ANIMA_CFG_OFF_FROM)
    if cfg <= 1.0 or not 0 < switch < steps:
        return graph.add_node("KSampler", **common, latent_image=latent, seed=seed, cfg=cfg, denoise=1.0)
    first = graph.add_node(
        "KSamplerAdvanced", **common, latent_image=latent, noise_seed=seed, cfg=cfg, add_noise="enable",
        start_at_step=0, end_at_step=switch, return_with_leftover_noise="enable",
    )
    return graph.add_node(
        "KSamplerAdvanced", **common, latent_image=graph.out(first, 0), noise_seed=seed + 1, cfg=1.0, add_noise="disable",
        start_at_step=switch, end_at_step=steps, return_with_leftover_noise="disable",
    )


def build_anima_workflow(
    positive_prompt: str,
    negative_prompt: str,
    output_prefix: str,
    seed: int = -1,
    width: int = DEFAULT_ANIMA_WIDTH,
    height: int = DEFAULT_ANIMA_HEIGHT,
    steps: int = DEFAULT_ANIMA_STEPS,
    cfg: float = DEFAULT_ANIMA_CFG,
    sampler: str = DEFAULT_ANIMA_SAMPLER,
    scheduler: str = DEFAULT_ANIMA_SCHEDULER,
    ckpt_name: str = DEFAULT_ANIMA_CKPT,
    loras: Optional[Sequence[Tuple[str, float]]] = None,
    use_upscale: bool = False,
    guides: Any = None,
) -> Dict[str, Any]:
    """애니마 생성 그래프. guides(anima_pairs.PairGuides)가 있으면 사람별 영역과 깊이 가이드를 더합니다.

    체크포인트에는 확산 모델만 있어 텍스트 인코더와 VAE를 따로 읽습니다."""
    if seed < 0:
        seed = random.randint(1, 999999999999999)
    graph = WorkflowGraph()
    model = graph.out(graph.add_node("CheckpointLoaderSimple", ckpt_name=ckpt_name), 0)
    clip = graph.out(
        graph.add_node("CLIPLoader", clip_name=ANIMA_CLIP, type="stable_diffusion", device="default"), 0
    )
    vae = graph.out(graph.add_node("VAELoader", vae_name=ANIMA_VAE), 0)
    for name, weight in loras or []:
        lora_id = graph.add_node(
            "LoraLoader", model=model, clip=clip, lora_name=name,
            strength_model=float(weight), strength_clip=float(weight),
        )
        model, clip = graph.out(lora_id, 0), graph.out(lora_id, 1)
    positive = graph.out(graph.add_node("CLIPTextEncode", clip=clip, text=positive_prompt), 0)
    if guides is not None:
        model, positive = _apply_pair_guides(graph, model, clip, positive, guides)
    negative = graph.add_node("CLIPTextEncode", clip=clip, text=negative_prompt)
    latent = graph.add_node("EmptyLatentImage", width=width, height=height, batch_size=1)
    sampled = _add_sampler(graph, {
        "model": model, "positive": positive, "negative": graph.out(negative, 0),
        "steps": steps, "sampler_name": sampler, "scheduler": scheduler,
    }, latent=graph.out(latent, 0), seed=seed, cfg=cfg)
    image = graph.out(graph.add_node("VAEDecode", samples=graph.out(sampled, 0), vae=vae), 0)
    if use_upscale:
        upscaler = graph.add_node("UpscaleModelLoader", model_name=DEFAULT_UPSCALER)
        image = graph.out(
            graph.add_node("ImageUpscaleWithModel", upscale_model=graph.out(upscaler, 0), image=image), 0
        )
    graph.add_node("SaveImage", filename_prefix=output_prefix, images=image)
    return graph.to_dict()


def build_item_workflow(
    plan: Any,
    params: Any,
    loras: Sequence[Tuple[str, float]],
    positive: str,
    negative: str,
    output_prefix: str,
    seed: int,
    size: Tuple[int, int],
    announce: bool = False,
    guides: Any = None,
) -> Dict[str, Any]:
    """배치 계획의 포즈 1개를 애니마 그래프로 만듭니다. SDXL LoRA는 빼고 안내합니다."""
    usable, dropped = filter_loras(loras)
    usable = [(matching_file(plan.ckpt_name, name), weight) for name, weight in usable]
    if guides is not None and guides.depth is not None:
        guides = replace(guides, depth=replace(guides.depth, model=matching_file(plan.ckpt_name, guides.depth.model)))
    if dropped and announce:
        print(f"  [안내] 애니마에서 쓸 수 없는 LoRA를 뺐습니다: {', '.join(dropped)}")
    return build_anima_workflow(
        positive_prompt=positive, negative_prompt=negative, output_prefix=output_prefix, seed=seed,
        width=size[0], height=size[1], steps=plan.steps, cfg=plan.cfg,
        sampler=plan.sampler, scheduler=plan.scheduler, ckpt_name=plan.ckpt_name,
        loras=usable, use_upscale=params.upscale, guides=guides,
    )

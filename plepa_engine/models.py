"""
plepa_engine.models
플에파 데이터 구조 및 타입 모델 정의.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class PoseEntry:
    code: str
    section: str
    label: str
    prompt: str
    description: str = ""
    required_outfit: str = ""
    prompt_female: str = ""
    prompt_otokonoko: str = ""
    target_gender: Optional[str] = None
    allowed_rosters: Optional[List[str]] = None
    negative_add: str = ""
    status: str = "active"
    canonical_code: Optional[str] = None
    mob_tier: Optional[int] = None
    partner_pos: Optional[str] = None
    mob_shadow: bool = False
    sort_order: Optional[int] = None
    flags: Optional[Dict[str, Any]] = None
    controlnets: Optional[Any] = None  # 선택: ControlNet 가이드 슬롯 목록 (검증은 plepa_engine.controlnet)

    @classmethod
    def from_dict(
        cls,
        code: str,
        section: str,
        data: Dict[str, Any],
        engine: str = "sdxl",
        default_allowed_rosters: Optional[List[str]] = None,
    ) -> PoseEntry:
        """포즈 DB/테마 JSON 딕셔너리에서 단일 SSOT `PoseEntry`를 생성합니다."""
        eng = (engine or "sdxl").lower().strip()
        item = data if isinstance(data, dict) else {}
        prompt_val = str(item.get(f"{eng}_prompt") or item.get("prompt") or "")
        prompt_f = str(item.get(f"{eng}_prompt_female") or item.get("prompt_female") or "")
        prompt_oto = str(item.get(f"{eng}_prompt_otokonoko") or item.get("prompt_otokonoko") or "")
        allowed_r = item.get("allowed_rosters") if "allowed_rosters" in item else default_allowed_rosters
        if allowed_r is None and default_allowed_rosters is not None:
            allowed_r = default_allowed_rosters
        raw_flags = item.get("flags")
        flags_dict = dict(raw_flags) if isinstance(raw_flags, dict) else None
        return cls(
            code=str(code),
            section=str(section),
            label=str(item.get("label") or "미상"),
            prompt=prompt_val,
            description=str(item.get("description") or ""),
            required_outfit=str(item.get("required_outfit") or ""),
            prompt_female=prompt_f,
            prompt_otokonoko=prompt_oto,
            target_gender=item.get("target_gender"),
            allowed_rosters=list(allowed_r) if isinstance(allowed_r, list) else allowed_r,
            negative_add=str(item.get("negative_add") or ""),
            status=str(item.get("status") or "active"),
            canonical_code=item.get("canonical_code"),
            mob_tier=item.get("mob_tier"),
            partner_pos=item.get("partner_pos"),
            mob_shadow=bool(item.get("mob_shadow", False)),
            sort_order=int(item["sort_order"]) if item.get("sort_order") is not None else None,
            flags=flags_dict,
            controlnets=item.get("controlnets") if isinstance(item.get("controlnets"), (list, dict)) else None,
        )

    @property
    def is_active(self) -> bool:
        """deprecated 또는 flags.disabled가 아닌 활성 포즈 여부를 반환합니다."""
        if self.status == "deprecated":
            return False
        if isinstance(self.flags, dict) and self.flags.get("disabled"):
            return False
        return True


    def get_prompt(self, gender: str = "female") -> str:
        """캐릭터 성별(female, otokonoko 등)에 맞춘 전용 프롬프트를 반환합니다. 미지정 시 기본 prompt 반환."""
        g = (gender or "").lower().strip()
        if g == "otokonoko" and self.prompt_otokonoko:
            return self.prompt_otokonoko
        if (g in ("female", "girl", "woman") or not g) and self.prompt_female:
            return self.prompt_female
        return self.prompt

    @property
    def is_two_person(self) -> bool:
        """남성 파트너 또는 2인 상호작용이 포함된 씬인지 여부를 판정합니다."""
        if self.mob_tier == 0:
            return False
        if self.mob_tier in (1, 2, 3):
            return True
        p = f"{self.prompt} {self.prompt_female} {self.prompt_otokonoko}".lower()
        return any(
            kw in p
            for kw in (
                "1boy", "2boys", "partner", "faceless male", "bald male", "kiss", "hug",
                "carry", "grab", "spooning", "blowjob", "missionary", "doggystyle",
                "cowgirl", "fellatio", "cunnilingus", "paizuri", "two person",
                "man", "penis", "oral", "anal sex", "clothed sex", "vaginal penetration",
                "anal penetration", "foreplay"
            )
        )

    @property
    def is_offscreen_partner(self) -> bool:
        """화면 밖 1인칭(POV) 또는 화면 밖 파트너 연출 씬인지 판정합니다."""
        if self.mob_tier in (0, 1, 2, 3):
            return True
        p = f"{self.prompt} {self.prompt_female} {self.prompt_otokonoko}".lower()
        return any(kw in p for kw in ("pov", "off-screen", "offscreen", "cum on body", "facial", "gokkun"))

    @property
    def is_solo_scene(self) -> bool:
        """단독 1인 씬인지 여부를 판정합니다."""
        if self.mob_tier == 0:
            return True
        if self.mob_tier in (1, 2, 3):
            return False
        return not self.is_two_person

    @property
    def is_h_scene(self) -> bool:
        """H-씬(일반 여성 H씬, 오토코노코 H씬, 특수 H씬, 로맨스, 성기 관련 액션)인지 여부를 판정합니다."""
        sec = (self.section or "").lower()
        return (
            sec in ("h_scenes", "scenes_otokonoko", "genit_actions", "special_h", "special_otokonoko", "romance", "special_female_h", "special_otokonoko_h")
            or "h_" in sec
            or "h_scene" in sec
            or sec.endswith("_h")
            or self.is_two_person
        )



@dataclass
class CharacterAppearance:
    face_and_hair: str
    physique: str
    outfit: str


@dataclass
class LoraConfig:
    name: Optional[str] = None
    weight: float = 0.8


@dataclass
class CharacterConfig:
    prefix: str
    name: str
    gender: str
    appearance: CharacterAppearance
    lora: LoraConfig = field(default_factory=LoraConfig)
    loras: List[LoraConfig] = field(default_factory=list)
    style_keywords: str = "masterpiece quality, ultra-detailed anime digital art, 8k resolution"
    sdxl_positive: Optional[str] = None
    sdxl_nude_positive: Optional[str] = None
    sdxl_negative: Optional[str] = None
    character_negative: str = ""
    outfit_negative: str = ""
    outfit_negatives: Dict[str, str] = field(default_factory=dict)  # 팩 커스텀 칸별 의상 네거티브
    ref_weight: float = 0.7
    outfits: Dict[str, str] = field(default_factory=dict)
    profiles: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    active_profile: Optional[str] = None
    default_mode: Optional[str] = None
    file_path: Optional[Path] = None
    pose_restrictions: Dict[str, List[str]] = field(default_factory=dict)
    signature_accessories: List[str] = field(default_factory=list)
    face_mole: str = ""  # 생성 뒤 눈물점을 찍을 눈. 캐릭터 기준 "right"/"left"

    def get_outfit(self, slot: str = "default") -> Optional[str]:
        """지정된 슬롯의 의상 프롬프트를 반환합니다. 기본값은 appearance.outfit 또는 outfits['default']."""
        slot = slot.lower().strip()
        if slot == "nude":
            return ""
        if slot in self.outfits and self.outfits[slot].strip():
            return self.outfits[slot].strip()
        if slot == "default":
            return self.outfits.get("default") or self.appearance.outfit
        return None

    def with_profile(self, profile_name: Optional[str]) -> CharacterConfig:
        """
        지정된 프로필이 적용된 새로운 CharacterConfig 인스턴스를 반환합니다. (불변성 보장)
        원본 객체를 in-place 변이시키지 않아 메모리 캐시 오염을 원천 방지합니다.
        """
        if not profile_name or profile_name.strip() in ("", "default"):
            return self
        
        clone = copy.deepcopy(self)
        clone.apply_profile(profile_name)
        return clone

    def apply_profile(self, profile_name: Optional[str]) -> None:
        """지정된 프로필명에 맞추어 외형, 의상, 긍정/부정 태그 등을 동적으로 오버라이드합니다."""

        if not profile_name or profile_name.strip() in ("", "default"):
            return
        
        target = profile_name.strip()
        if target not in self.profiles:
            avail = list(self.profiles.keys())
            avail_msg = f" (사용 가능: {', '.join(avail)})" if avail else " (등록된 프로필 없음)"
            raise ValueError(f"캐릭터 '{self.prefix}'({self.name})에 '{target}' 프로필이 존재하지 않습니다.{avail_msg}")
        
        prof = self.profiles[target]
        # 1. 의상 및 외형 오버라이드
        if "outfit" in prof:
            self.appearance.outfit = str(prof["outfit"]).strip()
        if "face_and_hair" in prof:
            self.appearance.face_and_hair = str(prof["face_and_hair"]).strip()
        if "physique" in prof:
            self.appearance.physique = str(prof["physique"]).strip()
        
        # 2. SDXL 프롬프트 오버라이드
        pos_override = prof.get("sdxl_positive") or prof.get("positive")
        if pos_override:
            self.sdxl_positive = str(pos_override).strip()
        nude_override = prof.get("sdxl_nude_positive") or prof.get("nude_positive")
        if nude_override:
            self.sdxl_nude_positive = str(nude_override).strip()
        neg_override = prof.get("sdxl_negative") or prof.get("negative")
        if neg_override:
            self.sdxl_negative = str(neg_override).strip()
        char_neg_add = str(prof.get("character_negative") or "").strip()
        if char_neg_add:
            self.character_negative = f"{self.character_negative}, {char_neg_add}" if self.character_negative else char_neg_add
        outfit_neg_add = str(prof.get("outfit_negative") or prof.get("negative_add") or "").strip()
        if outfit_neg_add:
            self.outfit_negative = outfit_neg_add
        elif "outfit" in prof or pos_override:
            self.outfit_negative = ""
        if "outfits" in prof and isinstance(prof["outfits"], dict):
            self.outfits = {**self.outfits, **{str(k): str(v) for k, v in prof["outfits"].items()}}
        if isinstance(prof.get("outfit_negatives"), dict):
            self.outfit_negatives = {**self.outfit_negatives, **{str(k): str(v) for k, v in prof["outfit_negatives"].items()}}
            
        # 3. LoRA / 가중치 오버라이드
        if "ref_weight" in prof:
            self.ref_weight = float(prof["ref_weight"])
        if "signature_accessories" in prof and isinstance(prof["signature_accessories"], list):
            self.signature_accessories = [str(x).strip() for x in prof["signature_accessories"] if str(x).strip()]
        if "lora" in prof and isinstance(prof["lora"], dict):
            if "name" in prof["lora"]:
                self.lora.name = prof["lora"]["name"]
            if "weight" in prof["lora"]:
                self.lora.weight = float(prof["lora"]["weight"])

        self.active_profile = target

    @classmethod
    def from_dict(cls, data: Dict[str, Any], file_path: Optional[Path] = None) -> CharacterConfig:
        app_raw = data.get("appearance", {})
        appearance = CharacterAppearance(
            face_and_hair=app_raw.get("face_and_hair", ""),
            physique=app_raw.get("physique", ""),
            outfit=app_raw.get("outfit", "")
        )
        lora_raw = data.get("lora", {})
        lora = LoraConfig(
            name=lora_raw.get("name"),
            weight=float(lora_raw.get("weight", 0.8))
        )
        loras_list: List[LoraConfig] = []
        raw_loras = data.get("loras")
        if isinstance(raw_loras, list):
            for l_item in raw_loras:
                if isinstance(l_item, str) and l_item.strip():
                    loras_list.append(LoraConfig(name=l_item.strip(), weight=0.8))
                elif isinstance(l_item, dict) and str(l_item.get("name") or "").strip():
                    loras_list.append(LoraConfig(name=str(l_item["name"]).strip(), weight=float(l_item.get("weight", 0.8))))
        sdxl_pos = data.get("sdxl_positive") or data.get("positive")
        sdxl_nude_pos = data.get("sdxl_nude_positive")
        sdxl_neg = data.get("sdxl_negative") or data.get("negative")
        char_neg = str(data.get("character_negative") or "").strip()
        outfit_neg = str(data.get("outfit_negative") or data.get("negative_add") or "").strip()
        ref_weight = float(data.get("ref_weight", 0.7))
        profiles_raw = data.get("profiles") or data.get("_profiles") or {}
        default_mode = data.get("default_mode")
        outfits_raw = dict(data.get("outfits", {}))
        if appearance.outfit and "default" not in outfits_raw:
            outfits_raw["default"] = appearance.outfit

        return cls(
            prefix=data.get("prefix", "unknown"),
            name=data.get("name", "Unknown"),
            gender=data.get("gender", "female"),
            appearance=appearance,
            lora=lora,
            loras=loras_list,
            style_keywords=data.get("style_keywords", "masterpiece quality, 8k resolution"),
            sdxl_positive=sdxl_pos,
            sdxl_nude_positive=sdxl_nude_pos,
            sdxl_negative=sdxl_neg,
            character_negative=char_neg,
            outfit_negative=outfit_neg,
            outfit_negatives={str(k): str(v) for k, v in data["outfit_negatives"].items()} if isinstance(data.get("outfit_negatives"), dict) else {},
            ref_weight=ref_weight,
            outfits=outfits_raw,
            profiles=dict(profiles_raw) if isinstance(profiles_raw, dict) else {},
            default_mode=default_mode,
            face_mole=str(data.get("face_mole") or "").strip().lower(),
            file_path=file_path,
            pose_restrictions=dict(data.get("pose_restrictions", {})) if isinstance(data.get("pose_restrictions"), dict) else {},
            signature_accessories=[str(x).strip() for x in (data.get("signature_accessories") or []) if str(x).strip()] if isinstance(data.get("signature_accessories"), list) else [],
        )


@dataclass
class GenerationTarget:
    code: str
    section: str
    label: str
    assembled_prompt: str
    is_nude: bool
    output_filename: str
    seed: Optional[int] = None
    character_prefix: Optional[str] = None
    character_name: Optional[str] = None
    regen_round: int = 0  # QC 불량 재생성 회차 (재시도 시드 대역 분리용)
    controlnets: Optional[List[Dict[str, Any]]] = None  # 실제 적용된 ControlNet 슬롯 요약 (매니페스트 기록용)


@dataclass
class GenerationResult:
    target: GenerationTarget
    success: bool
    image_path: Optional[Path] = None
    duration_sec: float = 0.0
    error_message: Optional[str] = None
    qc_passed: Optional[bool] = True  # True 합격 / False 불량 / None 미검사(사유는 qc_reason)
    qc_reason: Optional[str] = None
    retries: int = 0
    skipped: bool = False  # 새로 생성하지 않고 기존 파일을 보존한 경우
    qc_rechecked: bool = False  # 보존한 미검사 파일을 이번 실행에서 다시 검사한 경우
    qc_warnings: Optional[List[str]] = None  # 의상·구도 경고(합격 여부와 무관) / None 검사 안 함

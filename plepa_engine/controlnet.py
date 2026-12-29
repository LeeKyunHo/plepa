"""
plepa_engine.controlnet
포즈별 ControlNet(OpenPose / Depth / Canny 등) 가이드 설정을 해석·검증하고 가이드 이미지를 업로드합니다.

포즈 DB 항목의 선택 필드 `controlnets`(리스트)를 읽습니다. 필드가 없는 포즈는 기존 워크플로우를 그대로 씁니다.
잘못된 슬롯(이미지 누락, 모델 미설정, 범위 오류, 업로드 실패)은 경고를 남기고 그 슬롯만 빼며,
남은 슬롯이 없으면 그 포즈는 일반 생성으로 진행합니다. 배치 전체를 멈추지 않습니다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from plepa_engine.config import DATA_DIR, ROOT_DIR

logger = logging.getLogger(__name__)

DEFAULT_STRENGTH = 0.65
DEFAULT_START_PERCENT = 0.0
DEFAULT_END_PERCENT = 0.65
MAX_SLOT_STRENGTH = 2.0
MAX_STRENGTH_SCALE = 2.0

# ComfyUI 기본 노드 SetUnionControlNetType의 type 선택지로 변환하는 표
UNION_TYPE_MAP: Dict[str, str] = {
    "openpose": "openpose",
    "pose": "openpose",
    "depth": "depth",
    "canny": "canny/lineart/anime_lineart/mlsd",
    "lineart": "canny/lineart/anime_lineart/mlsd",
    "anime_lineart": "canny/lineart/anime_lineart/mlsd",
    "mlsd": "canny/lineart/anime_lineart/mlsd",
    "scribble": "hed/pidi/scribble/ted",
    "softedge": "hed/pidi/scribble/ted",
    "hed": "hed/pidi/scribble/ted",
    "normal": "normal",
    "segment": "segment",
    "tile": "tile",
}


@dataclass(frozen=True)
class ControlNetSpec:
    """포즈 DB에 적힌 ControlNet 슬롯 1개 (검증 전 원본 값)."""
    image: str
    type: str = "openpose"
    model: Optional[str] = None
    is_union: bool = False
    strength: float = DEFAULT_STRENGTH
    start_percent: float = DEFAULT_START_PERCENT
    end_percent: float = DEFAULT_END_PERCENT


@dataclass(frozen=True)
class ResolvedControlNet:
    """워크플로우에 바로 넣을 수 있게 검증·업로드가 끝난 ControlNet 슬롯."""
    type: str
    image_name: str
    model: str
    is_union: bool
    union_type: str
    strength: float
    start_percent: float
    end_percent: float
    source: str = ""

    def to_manifest(self) -> Dict[str, Any]:
        """`_batch_manifest.json` 항목에 남길 요약 정보."""
        return {
            "type": self.type,
            "model": self.model,
            "image": Path(self.source).name if self.source else self.image_name,
            "strength": round(self.strength, 3),
            "start_percent": round(self.start_percent, 3),
            "end_percent": round(self.end_percent, 3),
            "is_union": self.is_union,
        }


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _clean_text(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    return text if text and text.lower() not in {"none", "null", "off", "false"} else None


def parse_controlnet_specs(raw: Any) -> Tuple[List[ControlNetSpec], List[str]]:
    """포즈 DB의 `controlnets` 값을 ControlNetSpec 목록으로 바꿉니다. (specs, 경고 목록)을 반환합니다."""
    if raw is None:
        return [], []
    items = [raw] if isinstance(raw, dict) else raw
    if not isinstance(items, (list, tuple)):
        return [], [f"controlnets는 리스트여야 합니다 (받은 값: {type(raw).__name__})"]
    specs: List[ControlNetSpec] = []
    warnings: List[str] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            warnings.append(f"슬롯 {idx}: 딕셔너리가 아니어서 건너뜀")
            continue
        image = _clean_text(item.get("image"))
        if not image:
            warnings.append(f"슬롯 {idx}: image 경로가 없어 건너뜀")
            continue
        specs.append(ControlNetSpec(
            image=image,
            type=str(item.get("type") or "openpose").strip().lower(),
            model=_clean_text(item.get("model")),
            is_union=bool(item.get("is_union", False)),
            strength=_as_float(item.get("strength"), DEFAULT_STRENGTH),
            start_percent=_as_float(item.get("start_percent"), DEFAULT_START_PERCENT),
            end_percent=_as_float(item.get("end_percent"), DEFAULT_END_PERCENT),
        ))
    return specs, warnings


def validate_spec(
    spec: ControlNetSpec,
    default_model: Optional[str],
    strength_scale: float = 1.0,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """이미지 존재 여부를 뺀 값 검증. 통과하면 (정규화된 값, None), 실패하면 (None, 사유)를 반환합니다."""
    model = spec.model or _clean_text(default_model)
    if not model:
        return None, "ControlNet 모델이 설정되지 않음 (슬롯 model 또는 --controlnet-model 필요)"
    if not 0.0 <= spec.start_percent < spec.end_percent <= 1.0:
        return None, f"적용 구간이 잘못됨 (start={spec.start_percent}, end={spec.end_percent})"
    if not 0.0 <= spec.strength <= MAX_SLOT_STRENGTH:
        return None, f"strength가 0~{MAX_SLOT_STRENGTH} 범위를 벗어남 ({spec.strength})"
    scale = min(max(_as_float(strength_scale, 1.0), 0.0), MAX_STRENGTH_SCALE)
    strength = round(spec.strength * scale, 4)
    if strength <= 0.0:
        return None, "적용 강도가 0이라 생략"
    union_type = UNION_TYPE_MAP.get(spec.type, "auto")
    return {
        "type": spec.type,
        "model": model,
        "is_union": spec.is_union,
        "union_type": union_type,
        "strength": strength,
        "start_percent": spec.start_percent,
        "end_percent": spec.end_percent,
    }, None


def resolve_guide_path(image: str, base_dirs: Sequence[Path] = (ROOT_DIR, DATA_DIR)) -> Optional[Path]:
    """가이드 이미지 경로를 찾습니다. 절대 경로는 그대로, 상대 경로는 저장소 루트 → data/ 순서로 봅니다."""
    raw = Path(image)
    candidates = [raw] if raw.is_absolute() else [base / raw for base in base_dirs]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


class ControlNetSession:
    """배치 1회 동안 ControlNet 설정 해석과 가이드 이미지 업로드 캐시를 맡습니다."""

    def __init__(
        self,
        client: Any = None,
        *,
        enabled: bool = True,
        default_model: Optional[str] = None,
        strength_scale: float = 1.0,
        upload: bool = True,
        quiet: bool = False,
        base_dirs: Sequence[Path] = (ROOT_DIR, DATA_DIR),
    ) -> None:
        self.client = client
        self.enabled = bool(enabled)
        self.default_model = _clean_text(default_model)
        self.strength_scale = _as_float(strength_scale, 1.0)
        self.upload = bool(upload)
        self.quiet = quiet
        self.base_dirs = tuple(base_dirs)
        self._uploaded: Dict[str, str] = {}
        self._failed: Set[str] = set()
        self._warned: Set[str] = set()
        self.upload_count = 0

    @classmethod
    def from_params(cls, params: Any, client: Any, quiet: bool = False) -> "ControlNetSession":
        """GenerationParams에서 세션을 만듭니다. dry-run·mock에서는 업로드하지 않습니다."""
        return cls(
            client,
            # 애니마는 SDXL ControlNet을 쓸 수 없어 가이드 업로드도 하지 않습니다.
            enabled=getattr(params, "controlnet", True) and getattr(params, "engine", "sdxl") != "anima",
            default_model=getattr(params, "controlnet_model", None),
            strength_scale=getattr(params, "controlnet_strength_scale", 1.0),
            upload=not (getattr(params, "dry_run", False) or getattr(params, "mock", False)),
            quiet=quiet,
        )

    def _warn(self, code: str, message: str) -> None:
        key = f"{code}|{message}"
        if key in self._warned:
            return
        self._warned.add(key)
        logger.warning("[ControlNet] #%s %s", code, message)
        if not self.quiet:
            print(f"\n  [경고] ControlNet #{code}: {message}")

    def _remote_name(self, code: str, path: Path) -> Optional[str]:
        """가이드 이미지를 ComfyUI에 올리고 이름을 돌려줍니다. 같은 파일은 세션 안에서 한 번만 올립니다."""
        key = str(path.resolve())
        if key in self._uploaded:
            return self._uploaded[key]
        if key in self._failed:
            return None
        if not self.upload or self.client is None:
            self._uploaded[key] = path.name
            return path.name
        try:
            name = self.client.upload_image(path)
        except Exception as exc:
            self._failed.add(key)
            self._warn(code, f"가이드 이미지 업로드 실패 ({path.name}: {exc}) -> 이 슬롯 없이 생성")
            return None
        self.upload_count += 1
        self._uploaded[key] = name
        return name

    def resolve(self, pose: Any) -> List[ResolvedControlNet]:
        """포즈 1개의 ControlNet 슬롯을 검증·업로드해 적용 가능한 목록을 반환합니다 (없으면 빈 목록)."""
        raw = getattr(pose, "controlnets", None)
        if not self.enabled or not raw:
            return []
        code = str(getattr(pose, "code", "?"))
        specs, warnings = parse_controlnet_specs(raw)
        for msg in warnings:
            self._warn(code, msg)
        resolved: List[ResolvedControlNet] = []
        for spec in specs:
            values, reason = validate_spec(spec, self.default_model, self.strength_scale)
            if values is None:
                self._warn(code, f"{spec.type} 슬롯 생략: {reason}")
                continue
            path = resolve_guide_path(spec.image, self.base_dirs)
            if path is None:
                self._warn(code, f"{spec.type} 가이드 이미지를 찾을 수 없음 ({spec.image}) -> 이 슬롯 없이 생성")
                continue
            name = self._remote_name(code, path)
            if name is None:
                continue
            resolved.append(ResolvedControlNet(image_name=name, source=str(path), **values))
        if specs and not resolved:
            self._warn(code, "적용 가능한 ControlNet 슬롯이 없어 일반 생성으로 진행")
        return resolved

    def prime(self, poses: Iterable[Any]) -> int:
        """배치 시작 전에 필요한 가이드 이미지를 미리 올립니다. 새로 올린 개수를 반환합니다."""
        before = self.upload_count
        for pose in poses:
            if pose is not None:
                self.resolve(pose)
        return self.upload_count - before


def attach_to_plan(plan: Any, params: Any, quiet: bool = False) -> ControlNetSession:
    """배치 계획에 ControlNet 세션을 붙이고, 계획된 포즈의 가이드 이미지를 미리 업로드합니다."""
    session = ControlNetSession.from_params(params, getattr(plan, "client", None), quiet=quiet)
    plan.controlnet = session
    db = getattr(plan, "db", {}) or {}
    codes = sorted({c for codes in (getattr(plan, "char_pose_map", {}) or {}).values() for c in codes})
    uploaded = session.prime(db.get(c) for c in codes)
    if uploaded and not quiet:
        print(f"  ControlNet: 가이드 이미지 {uploaded}장 업로드 완료")
    return session


def resolve_for_plan(plan: Any, pose: Any) -> List[ResolvedControlNet]:
    """배치 계획에 붙은 세션으로 포즈의 ControlNet 슬롯을 해석합니다. 세션이 없으면 빈 목록입니다."""
    session = getattr(plan, "controlnet", None)
    return session.resolve(pose) if session is not None else []


def describe(resolved: Sequence[ResolvedControlNet]) -> str:
    """진행 로그용 짧은 표시 (예: ' [CN: openpose+depth]')."""
    return f" [CN: {'+'.join(cn.type for cn in resolved)}]" if resolved else ""

"""
plepa_gui.api_schemas
모바일 뷰어 및 PC 갤러리 공용 REST API Pydantic 요청 스키마 정의.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel

from plepa_engine.config import DEFAULT_ROSTER


class DeleteAssetRequest(BaseModel):
    rel_path: str
    roster: str = DEFAULT_ROSTER


class UndoAssetRequest(BaseModel):
    moved: List[Dict[str, str]]


class RerollRequest(BaseModel):
    char: str
    code: str
    rel_path: Optional[str] = None  # 다시 뽑을 원래 그림. 2~3인 포즈는 이 파일 이름에서 상대를 읽습니다
    roster: str = DEFAULT_ROSTER
    reuse_seed: bool = False
    censor: bool = False
    censor_style: Optional[str] = None
    censor_targets: Optional[str] = None
    auto_qc: Optional[bool] = None
    strict_censor_qc: Optional[bool] = None


class FillMissingRequest(BaseModel):
    roster: str = DEFAULT_ROSTER
    char: Optional[str] = None
    censor: bool = False
    censor_style: Optional[str] = None
    censor_targets: Optional[str] = None
    auto_qc: Optional[bool] = None
    strict_censor_qc: Optional[bool] = None


class RestoreOriginAssetRequest(BaseModel):
    rel_path: str
    roster: Optional[str] = None


class ReapplyCensorAssetRequest(BaseModel):
    rel_path: str
    censor_style: str = "white_silhouette"
    censor_targets: str = "penis"
    min_confidence: float = 0.16
    enable_anchor_fallback: bool = False
    pose_code: Optional[str] = None
    roster: Optional[str] = None


class RetouchAssetRequest(BaseModel):
    rel_path: str
    image_base64: str
    roster: Optional[str] = None

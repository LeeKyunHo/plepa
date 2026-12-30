"""
plepa_engine.workflow_templates
이미 만든 그림을 크게 키우는 ComfyUI 워크플로우. 그림을 새로 그리는 워크플로우는 anima.py에 있습니다.
"""

from __future__ import annotations

from typing import Any, Dict

from plepa_engine.config import DEFAULT_UPSCALER
from plepa_engine.graph_builder import WorkflowGraph


def build_standalone_upscale_workflow(
    image_name: str,
    output_prefix: str = "upscale_4k",
    upscale_model: str = DEFAULT_UPSCALER,
) -> Dict[str, Any]:
    """
    이미 생성 완료된 이미지를 ComfyUI에 업로드하여 AI 모델(4x-UltraSharp 등)로 단독 초고화질 업스케일하는 워크플로우.
    - 디퓨전(KSampler) 없이 순수 초해상화 모델만 실행하므로 장당 2~3초 초고속 처리 및 형태 변형 0%.
    """
    graph = WorkflowGraph()
    load_img_id = graph.add_node("LoadImage", image=image_name)
    model_loader_id = graph.add_node("UpscaleModelLoader", model_name=upscale_model)
    upscale_id = graph.add_node(
        "ImageUpscaleWithModel",
        upscale_model=graph.out(model_loader_id, 0),
        image=graph.out(load_img_id, 0),
    )
    graph.add_node("SaveImage", filename_prefix=output_prefix, images=graph.out(upscale_id, 0))
    return graph.to_dict()

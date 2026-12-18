"""
plepa_engine.workflow_nodes
SDXL 워크플로우 그래프 조립용 IP-Adapter, Face/Hand Detailer, Upscale 노드 빌더 헬퍼.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from plepa_engine.graph_builder import WorkflowGraph


def add_ipadapter_nodes(
    graph: WorkflowGraph,
    base_model: Any,
    ref_image_name: str,
    ref_weight: float,
    ref_mode: str,
) -> Any:
    """IP-Adapter-Plus (SDXL) 로더·이미지 전처리·적용 노드를 순서대로 추가하고 모델 출력을 반환합니다."""
    ipa_loader_id = graph.add_node("IPAdapterUnifiedLoader", model=base_model, preset="PLUS (high strength)")
    load_img_id = graph.add_node("LoadImage", image=ref_image_name)
    prep_img_id = graph.add_node(
        "PrepImageForClipVision",
        image=graph.out(load_img_id, 0),
        interpolation="LANCZOS",
        crop_position="top",
        sharpening=0.05,
    )

    if ref_mode == "face_only":
        start_at, end_at, weight_type = 0.0, 1.0, "linear"
    else:
        start_at, end_at, weight_type = 0.25, 0.75, "ease out"

    ipa_adv_id = graph.add_node(
        "IPAdapterAdvanced",
        model=graph.out(ipa_loader_id, 0),
        ipadapter=graph.out(ipa_loader_id, 1),
        image=graph.out(prep_img_id, 0),
        weight=ref_weight,
        weight_type=weight_type,
        combine_embeds="concat",
        start_at=start_at,
        end_at=end_at,
        embeds_scaling="K+V w/ C penalty",
    )
    return graph.out(ipa_adv_id, 0)


def add_controlnet_nodes(
    graph: WorkflowGraph,
    positive_ref: Any,
    negative_ref: Any,
    controlnets: Sequence[Any],
    vae_ref: Any = None,
) -> tuple[Any, Any]:
    """검증된 ControlNet 슬롯을 순서대로 체이닝하고 (positive, negative) 컨디셔닝 출력을 반환합니다.

    같은 모델 파일은 ControlNetLoader를 한 번만 만들고, is_union 슬롯은 SetUnionControlNetType을 거칩니다.
    """
    loaders: Dict[str, Any] = {}
    for cn in controlnets:
        if cn.model not in loaders:
            loaders[cn.model] = graph.out(graph.add_node("ControlNetLoader", control_net_name=cn.model), 0)
        control_ref = loaders[cn.model]
        if cn.is_union:
            union_id = graph.add_node("SetUnionControlNetType", control_net=control_ref, type=cn.union_type)
            control_ref = graph.out(union_id, 0)
        image_id = graph.add_node("LoadImage", image=cn.image_name)
        inputs: Dict[str, Any] = dict(
            positive=positive_ref, negative=negative_ref, control_net=control_ref,
            image=graph.out(image_id, 0), strength=float(cn.strength),
            start_percent=float(cn.start_percent), end_percent=float(cn.end_percent),
        )
        if vae_ref is not None:
            inputs["vae"] = vae_ref
        apply_id = graph.add_node("ControlNetApplyAdvanced", **inputs)
        positive_ref, negative_ref = graph.out(apply_id, 0), graph.out(apply_id, 1)
    return positive_ref, negative_ref


def _apply_region_cond(
    graph: WorkflowGraph, clip_ref: Any, text: str, spec: Any, strength: float, start: float, end: float
) -> Any:
    clip_id = graph.add_node("CLIPTextEncode", clip=clip_ref, text=text)
    area_id = graph.add_node(
        "ConditioningSetAreaPercentage",
        conditioning=graph.out(clip_id, 0),
        width=float(spec.width), height=float(spec.height), x=float(spec.x), y=float(spec.y),
        strength=float(strength),
    )
    out = graph.out(area_id, 0)
    if start > 0.0 or end < 1.0:
        ts_id = graph.add_node("ConditioningSetTimestepRange", conditioning=out, start=float(start), end=float(end))
        out = graph.out(ts_id, 0)
    return out


def add_regional_prompt_nodes(
    graph: WorkflowGraph,
    clip_ref: Any,
    base_pos_ref: Any,
    base_neg_ref: Any,
    regional_prompts: Sequence[Any],
) -> tuple[Any, Any]:
    """캐릭터별 긍정·반대 네거티브 영역을 TimestepRange·AreaPercentage로 체이닝합니다."""
    pos_acc, neg_acc = base_pos_ref, base_neg_ref
    for spec in regional_prompts:
        start = float(getattr(spec, "start", 0.0))
        end = float(getattr(spec, "end", 1.0))
        pos_reg = _apply_region_cond(graph, clip_ref, spec.prompt, spec, spec.strength, start, end)
        pos_acc = graph.out(graph.add_node("ConditioningCombine", conditioning_1=pos_acc, conditioning_2=pos_reg), 0)
        reg_neg_text = (getattr(spec, "negative_prompt", "") or "").strip()
        if reg_neg_text:
            neg_end = min(1.0, end + 0.1) if end < 1.0 else 1.0
            neg_reg = _apply_region_cond(graph, clip_ref, reg_neg_text, spec, min(1.0, float(spec.strength)), 0.0, neg_end)
            neg_acc = graph.out(graph.add_node("ConditioningCombine", conditioning_1=neg_acc, conditioning_2=neg_reg), 0)
    return pos_acc, neg_acc


def add_detailer_pass(
    graph: WorkflowGraph,
    image_ref: Any,
    model_ref: Any,
    clip_ref: Any,
    vae_ref: Any,
    pos_id: str,
    neg_id: str,
    detector_model: str,
    pass_seed: int,
    steps: int,
    cfg: float,
    sampler: str,
    scheduler: str,
    denoise: float,
    bbox_threshold: float,
    bbox_crop_factor: float,
    sam_threshold: float,
    detailer_hook: Any = None,
) -> Any:
    """UltralyticsDetectorProvider + FaceDetailer 패스 1회를 그래프에 추가합니다."""
    detector_id = graph.add_node("UltralyticsDetectorProvider", model_name=detector_model)
    kwargs: Dict[str, Any] = dict(
        image=image_ref,
        model=model_ref,
        clip=clip_ref,
        vae=vae_ref,
        guide_size=512,
        guide_size_for=True,
        max_size=1024,
        seed=pass_seed,
        steps=steps,
        cfg=min(cfg, 4.5),
        sampler_name=sampler,
        scheduler=scheduler,
        positive=graph.out(pos_id, 0),
        negative=graph.out(neg_id, 0),
        denoise=denoise,
        feather=5,
        noise_mask=True,
        force_inpaint=True,
        bbox_threshold=bbox_threshold,
        bbox_dilation=10,
        bbox_crop_factor=bbox_crop_factor,
        sam_detection_hint="center-1",
        sam_dilation=0,
        sam_threshold=sam_threshold,
        sam_bbox_expansion=0,
        sam_mask_hint_threshold=0.7,
        sam_mask_hint_use_negative="False",
        drop_size=10,
        wildcard="",
        cycle=1,
        bbox_detector=graph.out(detector_id, 0),
    )
    if detailer_hook is not None:
        kwargs["detailer_hook"] = detailer_hook
    node_id = graph.add_node("FaceDetailer", **kwargs)
    return graph.out(node_id, 0)


def append_sampler_and_decode(
    graph: WorkflowGraph,
    base_model: Any,
    ipa_model: Any,
    clip_ref: Any,
    vae_ref: Any,
    positive_prompt: str,
    negative_prompt: str,
    ref_image_name: Optional[str],
    ref_mode: str,
    width: int,
    height: int,
    seed: int,
    steps: int,
    cfg: float,
    sampler: str,
    scheduler: str,
    controlnets: Optional[Sequence[Any]] = None,
    regional_prompts: Optional[Sequence[Any]] = None,
    detailer_positive_prompt: Optional[str] = None,
    init_image_name: Optional[str] = None,
    denoise: float = 1.0,
) -> tuple[str, str, Any]:
    """CLIPTextEncode · (Regional/ControlNet) · EmptyLatentImage · KSampler · VAEDecode 노드를 순서대로 추가합니다.

    ControlNet과 Regional Conditioning은 KSampler 컨디셔닝에만 걸고, 디테일러는 중립 또는 원래 pos_id/neg_id를 씁니다.
    """
    pos_id = graph.add_node("CLIPTextEncode", clip=clip_ref, text=positive_prompt)
    neg_id = graph.add_node("CLIPTextEncode", clip=clip_ref, text=negative_prompt)
    pos_ref, neg_ref = graph.out(pos_id, 0), graph.out(neg_id, 0)
    if regional_prompts:
        pos_ref, neg_ref = add_regional_prompt_nodes(graph, clip_ref, pos_ref, neg_ref, regional_prompts)
    if controlnets:
        pos_ref, neg_ref = add_controlnet_nodes(graph, pos_ref, neg_ref, controlnets, vae_ref)
    detailer_pos_id = (
        graph.add_node("CLIPTextEncode", clip=clip_ref, text=detailer_positive_prompt)
        if detailer_positive_prompt
        else pos_id
    )
    if init_image_name:
        load_id = graph.add_node("LoadImage", image=init_image_name)
        latent_id = graph.add_node("VAEEncode", pixels=graph.out(load_id, 0), vae=vae_ref)
    else:
        latent_id = graph.add_node("EmptyLatentImage", width=width, height=height, batch_size=1)
    ksampler_model = ipa_model if (ref_image_name and ref_mode == "full") else base_model
    ksampler_id = graph.add_node(
        "KSampler",
        model=ksampler_model,
        positive=pos_ref,
        negative=neg_ref,
        latent_image=graph.out(latent_id, 0),
        seed=seed,
        steps=steps,
        cfg=cfg,
        sampler_name=sampler,
        scheduler=scheduler,
        denoise=float(denoise),
    )
    decode_id = graph.add_node("VAEDecode", samples=graph.out(ksampler_id, 0), vae=vae_ref)
    return detailer_pos_id, neg_id, graph.out(decode_id, 0)


def append_detailers_and_upscale(
    graph: WorkflowGraph,
    current_image_output: Any,
    detailer_model: Any,
    clip_ref: Any,
    vae_ref: Any,
    pos_id: str,
    neg_id: str,
    seed: int,
    steps: int,
    cfg: float,
    sampler: str,
    scheduler: str,
    use_face_detailer: Optional[bool],
    use_hand_detailer: bool,
    hand_detector_model: str,
    use_upscale: bool,
    default_upscaler: str,
    ref_image_name: Optional[str],
    ref_mode: str,
    face_take_count: int = 1,
) -> Any:
    """FaceDetailer · HandDetailer · Upscale nodes 를 순서대로 체이닝합니다."""
    should_use_face_detailer = True if use_face_detailer is None else bool(use_face_detailer)
    if should_use_face_detailer:
        fd_denoise = 0.40 if (ref_image_name and ref_mode == "face_only") else 0.35
        hook_id = graph.add_node(
            "SEGSOrderedFilterDetailerHookProvider",
            target="area(=w*h)",
            order=True,
            take_start=0,
            take_count=max(1, int(face_take_count)),
        )
        current_image_output = add_detailer_pass(
            graph=graph,
            image_ref=current_image_output,
            model_ref=detailer_model,
            clip_ref=clip_ref,
            vae_ref=vae_ref,
            pos_id=pos_id,
            neg_id=neg_id,
            detector_model="bbox/face_yolov8m.pt",
            pass_seed=seed + 1,
            steps=steps,
            cfg=cfg,
            sampler=sampler,
            scheduler=scheduler,
            denoise=fd_denoise,
            bbox_threshold=0.68,
            bbox_crop_factor=3.0,
            sam_threshold=0.93,
            detailer_hook=graph.out(hook_id, 0),
        )

    if use_hand_detailer:
        current_image_output = add_detailer_pass(
            graph=graph,
            image_ref=current_image_output,
            model_ref=detailer_model,
            clip_ref=clip_ref,
            vae_ref=vae_ref,
            pos_id=pos_id,
            neg_id=neg_id,
            detector_model=hand_detector_model,
            pass_seed=seed + 2,
            steps=steps,
            cfg=cfg,
            sampler=sampler,
            scheduler=scheduler,
            denoise=0.35,
            bbox_threshold=0.60,
            bbox_crop_factor=2.0,
            sam_threshold=0.90,
        )

    if use_upscale:
        upscale_loader_id = graph.add_node("UpscaleModelLoader", model_name=default_upscaler)
        upscale_id = graph.add_node(
            "ImageUpscaleWithModel",
            upscale_model=graph.out(upscale_loader_id, 0),
            image=current_image_output,
        )
        current_image_output = graph.out(upscale_id, 0)

    return current_image_output

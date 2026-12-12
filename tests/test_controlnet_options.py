"""ControlNet 전역 옵션이 별도 모듈에서 생성 옵션 레지스트리로 빠짐없이 합쳐지는지 검사한다."""

from plepa_engine.services.controlnet_options import CONTROLNET_OPTION_SPECS
from plepa_engine.services.generation_options import GENERATION_OPTION_SPECS
from plepa_engine.services.generation_service import GenerationParams


def test_controlnet_specs_are_spliced_into_registry_in_order():
    fields = [spec["field"] for spec in GENERATION_OPTION_SPECS]
    cn_fields = [spec["field"] for spec in CONTROLNET_OPTION_SPECS]
    assert cn_fields == ["controlnet", "controlnet_model", "controlnet_strength_scale"]
    start = fields.index(cn_fields[0])
    assert fields[start:start + len(cn_fields)] == cn_fields
    assert len(fields) == len(set(fields))


def test_controlnet_specs_are_shared_objects_not_copies():
    by_field = {spec["field"]: spec for spec in GENERATION_OPTION_SPECS}
    for spec in CONTROLNET_OPTION_SPECS:
        assert by_field[spec["field"]] is spec


def test_controlnet_spec_defaults_match_params():
    params = GenerationParams(character_expr="x", pose_expr="y")
    for spec in CONTROLNET_OPTION_SPECS:
        assert getattr(params, spec["field"]) == spec["default"], spec["field"]
        assert spec["cli_flag"] == "--" + spec["field"].replace("_", "-")

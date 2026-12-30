"""추가 네거티브 보호, 괄호 균형, 작품별 내보내기 확인."""

from __future__ import annotations


from plepa_engine.models import CharacterAppearance, CharacterConfig, PoseEntry
from plepa_engine.prompt_builder import assemble_sdxl_prompt
from plepa_engine.prompt_pipeline import remove_conflicting_tags_from_negative
from plepa_engine.services import genit_exporter
from plepa_engine.services.schemas import CharacterSchema
from plepa_gui.pages import mobile_viewer


def test_pipeline_isolates_custom_and_pose_negatives_from_mob_strip():
    """H2: pose.negative_add와 custom_neg의 남성 관련 부정 태그가 2인 씬 스트리핑에 훼손되지 않아야 함."""
    char = CharacterConfig(
        prefix="test",
        name="TestChar",
        gender="female",
        appearance=CharacterAppearance(
            face_and_hair="long black hair, red eyes",
            physique="slender",
            outfit="school uniform",
        ),
        sdxl_positive="masterpiece BREAK 1girl, long black hair, red eyes, white shirt, pleated skirt",
        sdxl_negative="worst quality, lowres",
    )
    pose = PoseEntry(
        code="088",
        section="h_scenes",
        label="후배위",
        prompt="doggystyle, 1girl, partner, sex from behind",
        negative_add="multiple boys, 2boys, extra hands",
    )
    pos, neg, _ = assemble_sdxl_prompt(
        char=char,
        pose=pose,
        bg_prompt="bedroom",
        custom_neg="1boy focus, fat man",
    )
    assert "multiple boys" in neg
    assert "2boys" in neg
    assert "extra hands" in neg
    assert "1boy focus" in neg
    assert "fat man" in neg
    assert pos.count("(") == pos.count(")")
    assert neg.count("(") == neg.count(")")


def test_pipeline_clothed_oral_and_conflict_strip_balance_parentheses():
    """H2: 착의 구강 씬([패치 E]) 및 부정 충돌 제거 시 짝이 맞지 않는 괄호가 남지 않아야 함."""
    char = CharacterConfig(
        prefix="aya",
        name="아야",
        gender="female",
        appearance=CharacterAppearance(
            face_and_hair="silver hair",
            physique="large breasts",
            outfit="open shirt, black sheer pantyhose",
        ),
        sdxl_positive="masterpiece BREAK (1girl:1.1), silver hair, (open shirt, black sheer pantyhose:1.15)",
        sdxl_negative="worst quality, lowres",
    )
    pose = PoseEntry(
        code="067",
        section="h_scenes",
        label="딥스로트",
        prompt="fellatio, deepthroat, 1boy, penis, kneeling",
        required_outfit="default",
    )
    pos, neg, is_nude = assemble_sdxl_prompt(char=char, pose=pose, bg_prompt="classroom")
    assert is_nude is False
    assert pos.count("(") == pos.count(")")
    assert neg.count("(") == neg.count(")")

    # 중첩 가중치 괄호 내 충돌 태그 제거 후에도 괄호 균형 유지
    cleaned_neg, removed = remove_conflicting_tags_from_negative(
        "smile, open mouth",
        "worst quality, (smile:1.2, bad hands), ((open mouth)), lowres",
    )
    assert "smile" in removed
    assert cleaned_neg.count("(") == cleaned_neg.count(")")
    assert "bad hands" in cleaned_neg


def test_dynamic_genit_exporter_and_mobile_viewer_non_campus(monkeypatch, tmp_path):
    """H6: GenitExporter genit_map.json 동적 매핑 및 mobile_viewer 임의 로스터 동적 탐색 검증."""
    custom_dir = tmp_path / "nebula"
    (custom_dir / "assets" / "zz" / "01_normal").mkdir(parents=True)
    (custom_dir / "assets" / "zz" / "01_normal" / "zz_020_wave.webp").write_bytes(b"WEBP")
    (custom_dir / "genit_map.json").write_text('{"zz": "NZ"}', encoding="utf-8")

    monkeypatch.setattr(genit_exporter, "PROJECTS_DIR", tmp_path)
    assert genit_exporter.GenitExporter.resolve_export_code("테스트", "zz", roster="nebula") == "NZ"

    monkeypatch.setattr(mobile_viewer, "PROJECTS_DIR", tmp_path)
    schema = CharacterSchema(prefix="zz", name="제트", gender="female")
    monkeypatch.setattr(
        mobile_viewer.default_character_service,
        "list_characters",
        lambda roster=None: [("nebula", schema, custom_dir / "characters" / "zz.json")],
    )
    monkeypatch.setattr(
        "plepa_engine.services.asset_service.default_asset_service.get_missing_poses_by_character",
        lambda roster=None: {"zz": []},
    )

    data = mobile_viewer.get_mobile_gallery_data(roster="nebula")
    assert data["roster"] == "nebula"
    assert [c["id"] for c in data["chars"]] == ["zz"]
    assert len(data["items"]) == 1
    assert data["items"][0]["code"] == "020"
    assert data["items"][0]["label"] == "wave"
    html_out = mobile_viewer.generate_mobile_viewer_html(roster="nebula")
    assert "제트" in html_out
    assert "아야" not in html_out


def test_underdesk_prompt_female_floor_and_clothed_partner():
    """ADR-93: 책상밑 포즈(#126) 조립 시 여성 의자 태그 배제 및 파트너 상의 착의 주입 검증."""
    from plepa_engine.services.character_service import default_character_service
    from plepa_engine.services.pose_service import default_pose_service
    from plepa_engine.prompt_builder import assemble_sdxl_prompt

    char, _ = default_character_service.find_character("mai", roster="campus")
    pose = default_pose_service.load_pose_db("sdxl")["126"]
    pos, neg, is_nude = assemble_sdxl_prompt(char, pose, bg_prompt="")

    assert is_nude is False
    assert "clothed male partner" in pos.lower()
    assert "white shirt" in pos.lower()
    assert "female sitting on chair" in neg.lower()
    assert "shirtless male" in neg.lower()

"""
체크포인트 프로필 시스템 CLI 통합 테스트
실제 생성 없이 프로필 적용 여부만 검증 (--dry-run 모드)
"""

import subprocess
import sys

import pytest


@pytest.mark.slow
def test_checkpoint_profile_integration():
    """CLI에서 체크포인트 프로필이 제대로 적용되는지 테스트"""
    
    print("=" * 70)
    print("  체크포인트 프로필 CLI 통합 테스트")
    print("=" * 70)
    
    test_cases = [
        {
            "name": "WAI-Illustrious 프로필 (퍼지 매칭)",
            "ckpt": "WAI-NSFW-illustrious-v7.safetensors",
            "expected_resolution": "1024x1344",
            "expected_profile_contains": "WAI-Illustrious"  # 프로필 이름 일부만 확인
        },
        {
            "name": "Unholy Mix 프로필 (퍼지 매칭)",
            "ckpt": "unholy_desire_mix_v5.0.safetensors",
            "expected_resolution": "832x1216",
            "expected_profile_contains": "Unholy"
        },
        {
            "name": "알 수 없는 체크포인트 (기본 프로필)",
            "ckpt": "unknown_checkpoint_xyz.safetensors",
            "expected_resolution": "832x1216",
            "expected_profile_contains": None  # 기본 프로필은 명시적으로 출력 안함
        }
    ]
    
    passed = 0
    failed = 0
    
    for i, tc in enumerate(test_cases, 1):
        print(f"\n[테스트 {i}/{len(test_cases)}] {tc['name']}")
        print(f"  체크포인트: {tc['ckpt']}")
        
        # CLI 실행 (dry-run 모드로 실제 생성은 하지 않음)
        cmd = [
            sys.executable,
            "batch_generator.py",
            "-c", "sample_character",
            "-p", "000",
            "--engine", "sdxl",
            "--ckpt", tc["ckpt"],
            "--dry-run"
        ]
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
                encoding='utf-8'
            )
            
            output = result.stdout
            
            # 프로필 적용 메시지 확인
            if tc["expected_profile_contains"]:
                if f"체크포인트 프로필:" in output and tc["expected_profile_contains"] in output:
                    # 실제 프로필 이름 추출
                    import re
                    match = re.search(r"체크포인트 프로필: '([^']+)' 자동 적용", output)
                    profile_name = match.group(1) if match else "알 수 없음"
                    print(f"  ✅ 프로필 '{profile_name}' 자동 적용 확인")
                else:
                    print(f"  ❌ 프로필 자동 적용 메시지 누락 또는 불일치")
                    print(f"     출력: {output[:300]}")
                    failed += 1
                    continue
            
            # 해상도 확인
            if tc["expected_resolution"] in output:
                print(f"  ✅ 해상도 {tc['expected_resolution']} 확인")
            else:
                print(f"  ❌ 예상 해상도 {tc['expected_resolution']} 미확인")
                print(f"     출력: {output[:200]}")
                failed += 1
                continue
            
            passed += 1
            print(f"  ✅ 테스트 통과")
            
        except subprocess.TimeoutExpired:
            print(f"  ❌ 타임아웃 (10초 초과)")
            failed += 1
        except Exception as e:
            print(f"  ❌ 예외 발생: {e}")
            failed += 1
    
    print("\n" + "=" * 70)
    print(f"  테스트 결과: {passed}개 통과, {failed}개 실패")
    print("=" * 70)
    
    assert failed == 0, f"{failed}개 테스트 실패"


if __name__ == "__main__":
    test_checkpoint_profile_integration()


def test_new_checkpoint_profiles_and_clip_skip_reach_workflow():
    from plepa_engine.checkpoint_service import CheckpointService
    from plepa_engine.workflow_templates import build_sdxl_workflow

    svc = CheckpointService()
    assert svc.get_profile_for_checkpoint("Oblivious_mix_v2.safetensors").clip_skip == 1
    assert svc.get_profile_for_checkpoint("AL_Misty_0.fp16.safetensors").clip_skip == 2
    wf1 = build_sdxl_workflow("a", "b", "x", seed=1, clip_skip=1)
    wf2 = build_sdxl_workflow("a", "b", "x", seed=1, clip_skip=2)
    layers = lambda wf: [n["inputs"]["stop_at_clip_layer"] for n in wf.values() if n.get("class_type") == "CLIPSetLastLayer"]
    assert layers(wf1) == [] and layers(wf2) == [-2]


def test_unholy_trigger_only_for_unholy_checkpoints():
    from types import SimpleNamespace
    from plepa_engine.pipeline.assembly import _uses_unholy_trigger

    assert _uses_unholy_trigger(SimpleNamespace(checkpoint_name="UnholyDesireMixSinisterAesthetic_V9_Illustrious.safetensors"))
    assert _uses_unholy_trigger(SimpleNamespace(checkpoint_name=None))
    assert not _uses_unholy_trigger(SimpleNamespace(checkpoint_name="AL_Misty_0.fp16.safetensors"))


def test_own_quality_tags_profile_replaces_character_quality_and_artist_tags():
    from types import SimpleNamespace
    from plepa_engine.pipeline.assembly import _profile_own_quality_tags

    assert _profile_own_quality_tags(SimpleNamespace(checkpoint_name="Oblivious_mix_v2.safetensors")) == "masterpiece, best quality, absurdres, amazing quality"
    assert _profile_own_quality_tags(SimpleNamespace(checkpoint_name="UnholyDesireMixSinisterAesthetic_V9_Illustrious.safetensors")) is None
    assert _profile_own_quality_tags(SimpleNamespace(checkpoint_name=None)) is None


def test_artist_tag_switch_strips_or_adds_character_artists(monkeypatch):
    from plepa_engine.pipeline.assembly import _artist_tag_mode, _artist_tags_of, _strip_artist_tags

    q = "(artist:ratatatat74:0.90), (artist:marushin:0.95), masterpiece, best quality"
    assert _strip_artist_tags(q) == "masterpiece, best quality"
    assert _artist_tags_of(q) == "(artist:ratatatat74:0.90), (artist:marushin:0.95)"
    monkeypatch.delenv("PLEPA_ARTIST_TAGS", raising=False)
    assert _artist_tag_mode() == ""
    monkeypatch.setenv("PLEPA_ARTIST_TAGS", "OFF")
    assert _artist_tag_mode() == "off"
    monkeypatch.setenv("PLEPA_ARTIST_TAGS", "maybe")
    assert _artist_tag_mode() == ""

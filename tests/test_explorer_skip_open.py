"""배치 생성 완료 후 결과 폴더 자동 열기: 같은 폴더 탐색기 창이 이미 있으면 새로 띄우지 않는다."""

import subprocess

import plepa_engine.explorer_windows as ew
import plepa_engine.reporter as reporter


def test_open_folder_detected_case_and_slash_insensitive(tmp_path, monkeypatch):
    monkeypatch.setattr(ew, "list_open_explorer_folders", lambda timeout=5.0: [str(tmp_path).upper() + "\\", r"C:\other"])
    assert ew.is_folder_open_in_explorer(tmp_path) is True
    f = tmp_path / "a.webp"
    f.write_bytes(b"x")
    assert ew.is_folder_open_in_explorer(f) is True, "파일이면 부모 폴더 기준"
    assert ew.is_folder_open_in_explorer(tmp_path / "sub") is False


def test_listing_failure_means_not_open(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("powershell", 5)

    monkeypatch.setattr(ew.os, "name", "nt")
    monkeypatch.setattr(ew.subprocess, "run", boom)
    assert ew.list_open_explorer_folders() == []
    assert ew.is_folder_open_in_explorer(tmp_path) is False


def test_listing_parses_utf8_lines(monkeypatch):
    class R:
        stdout = "C:\\작품\\assets\r\n\r\nD:\\x\r\n".encode("utf-8")

    monkeypatch.setattr(ew.os, "name", "nt")
    monkeypatch.setattr(ew.subprocess, "run", lambda *a, **k: R())
    assert ew.list_open_explorer_folders() == ["C:\\작품\\assets", "D:\\x"]


def _capture_popen(monkeypatch):
    calls = []
    monkeypatch.setattr(reporter.os, "name", "nt")
    monkeypatch.setattr(subprocess, "Popen", lambda args, *a, **k: calls.append(args))
    return calls


def test_skip_if_open_does_not_spawn_window(tmp_path, monkeypatch):
    calls = _capture_popen(monkeypatch)
    monkeypatch.setattr(ew, "list_open_explorer_folders", lambda timeout=5.0: [str(tmp_path)])
    reporter.open_in_explorer(tmp_path, skip_if_open=True)
    assert calls == []


def test_skip_if_open_opens_when_not_open(tmp_path, monkeypatch):
    calls = _capture_popen(monkeypatch)
    monkeypatch.setattr(ew, "list_open_explorer_folders", lambda timeout=5.0: [])
    reporter.open_in_explorer(tmp_path, skip_if_open=True)
    assert calls == [["explorer.exe", str(tmp_path.resolve())]]


def test_default_always_opens_even_if_already_open(tmp_path, monkeypatch):
    """GUI '폴더 열기' 버튼 등 직접 누르는 경우는 기존처럼 항상 연다."""
    calls = _capture_popen(monkeypatch)
    monkeypatch.setattr(ew, "list_open_explorer_folders", lambda timeout=5.0: [str(tmp_path)])
    reporter.open_in_explorer(tmp_path)
    assert len(calls) == 1


def test_batch_opens_folder_only_when_asked(monkeypatch, tmp_path, capsys):
    """생성이 끝날 때마다 창이 떠서 방해되던 문제(2026-12-30)."""
    from types import SimpleNamespace

    import batch_generator as bg

    opened = []
    result = SimpleNamespace(image_path=tmp_path / "01_normal" / "a.webp", success=True)
    result.image_path.parent.mkdir()
    monkeypatch.setattr(bg, "open_in_explorer", lambda path, **_: opened.append(path))
    monkeypatch.setattr(bg.default_generation_service, "run_batch", lambda params: [result])
    for extra in ([], ["--open-folder"]):
        monkeypatch.setattr("sys.argv", ["batch_generator.py", "-c", "kar", "-p", "U01", *extra])
        assert bg.main() == 0
        assert len(opened) == len(extra)
    assert "저장 위치" in capsys.readouterr().out

"""
tests/test_settings_roster_options.py
환경 설정 화면 회귀 테스트: 저장된 기본 로스터가 목록에 없어도 선택지에 포함되어야 합니다 (/settings 500 방지).
"""

from __future__ import annotations

import pytest

from plepa_gui.pages.settings import _resolve_roster_options


@pytest.mark.parametrize("saved", ["default", "campus", "", None])
def test_saved_roster_is_always_selectable(saved):
    form = {"default_roster": saved}
    options = _resolve_roster_options(form, ["campus", "spy"])
    assert form["default_roster"] in options
    assert len(options) == len(set(options)) and {"campus", "spy"} <= set(options)
    if saved:
        assert form["default_roster"] == saved

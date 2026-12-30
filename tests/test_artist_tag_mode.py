"""작가 태그 켬/끔 설정과 캐릭터 작가 태그 빼기 확인."""


def test_artist_tag_switch_strips_character_artists(monkeypatch):
    from plepa_engine.pipeline.assembly import _artist_tag_mode, _strip_artist_tags

    q = "(artist:ratatatat74:0.90), (artist:marushin:0.95), masterpiece, best quality"
    assert _strip_artist_tags(q) == "masterpiece, best quality"
    monkeypatch.delenv("PLEPA_ARTIST_TAGS", raising=False)
    assert _artist_tag_mode() == ""
    monkeypatch.setenv("PLEPA_ARTIST_TAGS", "OFF")
    assert _artist_tag_mode() == "off"
    monkeypatch.setenv("PLEPA_ARTIST_TAGS", "maybe")
    assert _artist_tag_mode() == ""

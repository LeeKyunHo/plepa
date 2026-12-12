"""
plepa_gui.components.theme
플에파(PLEPA) 라이트 스튜디오(화이트 베이스) 공통 테마 및 버튼/세그먼트 탭 스타일 헬퍼.
"""

from __future__ import annotations

from nicegui import ui

LIGHT_STUDIO_CSS = """
<style id="plepa-light-studio-css">
  html, body, .q-page-container, .q-layout, .nicegui-content {
    background-color: #f8fafc !important;
    color: #0f172a !important;
  }
  .plepa-header-bar {
    background: #ffffff !important;
    color: #0f172a !important;
    border-bottom: 1px solid #e2e8f0 !important;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.06) !important;
  }
  .plepa-nav-btn {
    border: 1px solid #e2e8f0 !important;
    background: #f8fafc !important;
    color: #334155 !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    padding: 4px 10px !important;
    min-height: 32px !important;
    text-transform: none !important;
    transition: all 0.15s ease;
  }
  .plepa-nav-btn:hover {
    background: #eef2ff !important;
    border-color: #a5b4fc !important;
    color: #3730a3 !important;
  }
  .plepa-nav-btn-active {
    border: 1px solid #4338ca !important;
    background: #4f46e5 !important;
    color: #ffffff !important;
    border-radius: 8px !important;
    font-weight: 700 !important;
    padding: 4px 10px !important;
    min-height: 32px !important;
    text-transform: none !important;
    box-shadow: 0 1px 3px rgba(79, 70, 229, 0.28) !important;
  }
  .plepa-seg-toggle {
    display: inline-flex !important;
    background: #f1f5f9 !important;
    border: 1px solid #cbd5e1 !important;
    border-radius: 10px !important;
    padding: 3px !important;
    gap: 4px !important;
    box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.04) !important;
  }
  .plepa-seg-toggle .q-btn {
    border-radius: 7px !important;
    background: #ffffff !important;
    color: #475569 !important;
    border: 1px solid #e2e8f0 !important;
    font-weight: 600 !important;
    padding: 4px 12px !important;
    min-height: 30px !important;
    text-transform: none !important;
    transition: all 0.15s ease;
  }
  .plepa-seg-toggle .q-btn:hover {
    background: #f8fafc !important;
    color: #0f172a !important;
    border-color: #94a3b8 !important;
  }
  .plepa-seg-toggle .q-btn[aria-pressed="true"] {
    background: #2563eb !important;
    color: #ffffff !important;
    border-color: #1d4ed8 !important;
    font-weight: 700 !important;
    box-shadow: 0 1px 3px rgba(37, 99, 235, 0.25) !important;
  }
  .plepa-action-btn {
    border-radius: 8px !important;
    font-weight: 600 !important;
    padding: 4px 11px !important;
    min-height: 32px !important;
    text-transform: none !important;
  }
  .q-field--outlined .q-field__control {
    background: #ffffff !important;
    border-radius: 8px !important;
  }
  .q-field--outlined .q-field__native,
  .q-field--outlined .q-field__input,
  .q-field--outlined .q-field__label {
    color: #0f172a !important;
  }
  .q-menu {
    background: #ffffff !important;
    color: #0f172a !important;
    border: 1px solid #cbd5e1 !important;
    box-shadow: 0 10px 25px rgba(15, 23, 42, 0.12) !important;
  }
  .plepa-matrix-table {
    width: max-content;
    border-collapse: collapse;
  }
  .plepa-matrix-table th,
  .plepa-matrix-table td {
    border-color: #e2e8f0;
  }
  .plepa-thumb-img {
    max-width: 220px;
    max-height: 240px;
    width: auto;
    height: auto;
    object-fit: contain;
    border-radius: 6px;
    border: 1px solid #cbd5e1;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
    cursor: pointer;
    display: block;
    margin: 0 auto;
    background: #f8fafc;
    content-visibility: auto;
    contain-intrinsic-size: 220px 240px;
    transition: transform 0.14s ease, border-color 0.14s ease, box-shadow 0.14s ease;
  }
  .plepa-matrix-table.thumb-sm .plepa-thumb-img {
    max-width: 140px;
    max-height: 148px;
    contain-intrinsic-size: 140px 148px;
  }
  .plepa-matrix-table.thumb-lg .plepa-thumb-img {
    max-width: 280px;
    max-height: 290px;
    contain-intrinsic-size: 280px 290px;
  }
  .plepa-empty-cell {
    width: 160px;
    height: 210px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    background: #f1f5f9;
    border: 1px dashed #cbd5e1;
    border-radius: 6px;
    color: #94a3b8;
    font-size: 11px;
  }
  .plepa-matrix-table.thumb-sm .plepa-empty-cell { width: 124px; height: 136px; }
  .plepa-matrix-table.thumb-lg .plepa-empty-cell { width: 200px; height: 260px; }
  .plepa-thumb-img:hover {
    transform: scale(1.03);
    border-color: #6366f1;
    box-shadow: 0 6px 14px rgba(99, 102, 241, 0.22);
  }
  .plepa-grid-cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 12px;
    width: 100%;
  }
  .plepa-grid-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    padding: 8px;
    border-radius: 10px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
    content-visibility: auto;
    contain-intrinsic-size: 220px 310px;
    transition: border-color 0.14s ease, box-shadow 0.14s ease;
  }
  .plepa-grid-card:hover {
    border-color: #818cf8;
    box-shadow: 0 6px 14px rgba(15, 23, 42, 0.08);
  }
  .plepa-grid-thumb {
    width: 100%;
    height: 250px;
    object-fit: contain;
    border-radius: 7px;
    cursor: pointer;
    display: block;
    background: #f8fafc;
    content-visibility: auto;
    contain-intrinsic-size: 210px 250px;
  }
  .plepa-pin-btn {
    border: 1px solid #cbd5e1;
    background: #ffffff;
    color: #64748b;
    border-radius: 9999px;
    padding: 1px 7px;
    font-size: 11px;
    line-height: 1.4;
    cursor: pointer;
    margin-top: 3px;
  }
  .plepa-pin-btn.pinned {
    background: #fef3c7;
    border-color: #f59e0b;
    color: #b45309;
    font-weight: 700;
  }
</style>
"""


def apply_light_studio_theme() -> None:
    """전 페이지 공통 라이트(화이트) 스튜디오 테마와 버튼 구분 CSS를 적용합니다."""
    ui.dark_mode().disable()
    ui.add_head_html(LIGHT_STUDIO_CSS)

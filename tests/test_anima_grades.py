"""애니마 포즈 등급 계산과 `grade:` 표현식 검사."""

import json

import pytest

from plepa_engine.anima_grades import GRADE_DOC, add_result, grade_doc, grade_of, load_grades, pose_stamps, resolve_grade_expr
from plepa_engine.services.pose_service import default_pose_service


@pytest.mark.parametrize("ok,total,grade", [
    (2, 2, "?"), (3, 3, "A"), (5, 5, "A"), (4, 5, "B"), (2, 3, "B"), (2, 4, "C"), (1, 3, "C"), (0, 3, "X"),
])
def test_grade_rule(ok, total, grade):
    assert grade_of(ok, total) == grade
    assert (grade_of(6, 6, "P01"), grade_of(7, 7, "P01")) == ("B", "A")


def _db():
    return default_pose_service.load_pose_db(engine="anima")


def test_expression_filters_by_grade_and_kind(tmp_path):
    path = tmp_path / "grades.json"
    path.write_text(json.dumps({"poses": {
        "U01": {"ok": 3, "total": 3}, "M01": {"ok": 3, "total": 3}, "P06": {"ok": 7, "total": 7},
        "P05": {"ok": 3, "total": 4}, "U99": {"ok": 3, "total": 3},
    }}), encoding="utf-8")
    db = _db()
    assert resolve_grade_expr("grade:a", db, path) == ["U01", "M01", "P06"]
    assert resolve_grade_expr("grade:A-solo", db, path) == ["U01", "M01"]
    assert resolve_grade_expr("grade:a-pairs", db, path) == ["P06"]
    assert resolve_grade_expr("U01", db, path) is None
    for wrong in ("grade:Z", "grade:a-trio", "grade:x", "grade:c"):
        with pytest.raises(ValueError):
            resolve_grade_expr(wrong, db, path)


def test_missing_file_gives_no_grades(tmp_path):
    assert load_grades(tmp_path / "none.json") == {}


def test_records_match_the_pose_library():
    """새 포즈를 넣으면 시험 기록도 함께 넣어야 등급표에서 빠지지 않습니다."""
    grades, db = load_grades(), _db()
    sections = ("general_poses", "world_poses", "pair_poses")
    assert set(grades) == {code for code, pose in db.items() if pose.section in sections}
    assert all(0 <= g["ok"] <= g["total"] for g in grades.values())
    stale = [c for c, g in grades.items() if g["stale"]]
    assert not stale, f"포즈를 고친 뒤 시험하지 않았습니다. scripts/build_pose_grades.py --add로 적으세요: {stale}"
    assert not [c for c, g in grades.items() if g["grade"] != "A" and not g.get("check")]


def test_grade_works_in_pose_expression():
    codes = default_pose_service.resolve_pose_codes("grade:A-solo,P01", _db())
    assert "U01" in codes and codes[-1] == "P01"


def test_grade_doc_is_up_to_date():
    assert GRADE_DOC.read_text(encoding="utf-8") == grade_doc(_db()), "python scripts/build_pose_grades.py를 실행하세요"


def _grades_file(tmp_path, poses):
    path = tmp_path / "grades.json"
    path.write_text(json.dumps({"poses": poses}), encoding="utf-8")
    return path


def test_edited_pose_loses_its_old_grade(tmp_path):
    """문구를 고치면 옛 문구의 성공률이 새 문구의 등급으로 남지 않아야 합니다."""
    path = _grades_file(tmp_path, {"U01": {"ok": 9, "total": 9, "pose": "old"}, "U02": {"ok": 3, "total": 3, "pose": pose_stamps()["U02"]}})
    grades = load_grades(path)
    assert (grades["U01"]["grade"], grades["U01"]["stale"]) == ("?", True)
    assert (grades["U02"]["grade"], grades["U02"]["stale"]) == ("A", False)
    assert resolve_grade_expr("grade:A", _db(), path) == ["U02"]
    assert "다시 시험" in grade_doc(_db(), path)


def test_results_add_up_only_for_the_same_pose(tmp_path):
    path = _grades_file(tmp_path, {"U02": {"ok": 3, "total": 3, "pose": pose_stamps()["U02"]}, "U01": {"ok": 9, "total": 9, "pose": "old"}})
    assert {k: v for k, v in add_result("U02", 2, 3, "손", path).items() if k != "pose"} == {"ok": 5, "total": 6, "check": "손"}
    assert add_result("U01", 3, 3, path=path)["total"] == 3
    assert add_result("P01", 7, 7, path=path)["ok"] == 7
    assert list(load_grades(path)) == ["U01", "U02", "P01"]
    for code, ok, total in (("U03", 1, 3), ("U03", 4, 3), ("Z99", 1, 1)):
        with pytest.raises(ValueError):
            add_result(code, ok, total, path=path)

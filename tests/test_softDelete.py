"""소프트 삭제(plugins/SoftDelete/softDelete.py) — 휴지통으로 옮기고 연결만 끊기, 장부, 되살리기 (spec 02 R5·R10~R13).

진짜 DB 대신 연결 표만 있는 작은 sqlite 와 임시 폴더로 — 파일 옮기기와 DB 쓰기는 진짜다.
"""
import importlib.util
import io
import json
import sys
import sqlite3
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("softDelete", Path(__file__).parent.parent / "plugins" / "SoftDelete" / "softDelete.py")
sd = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sd)

SCHEMA = """
CREATE TABLE scenes (id integer primary key);
CREATE TABLE folders (id integer primary key, path text, basename text);
CREATE TABLE files (id integer primary key, basename text, parent_folder_id integer);
CREATE TABLE galleries (id integer primary key, folder_id integer, title text);
CREATE TABLE scenes_files (scene_id integer, file_id integer, `primary` boolean, PRIMARY KEY(scene_id, file_id));
CREATE TABLE galleries_files (gallery_id integer, file_id integer, `primary` boolean, PRIMARY KEY(gallery_id, file_id));
"""


@pytest.fixture
def stash(tmp_path, monkeypatch):
    lib, trash = tmp_path / "lib", tmp_path / "trash"
    (lib / "만화 폴더").mkdir(parents=True)
    (lib / "a.mp4").write_bytes(b"v")
    (lib / "b.zip").write_bytes(b"z")
    (lib / "만화 폴더" / "001.jpg").write_bytes(b"i")
    db = tmp_path / "stash-go.sqlite"
    c = sqlite3.connect(db)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO folders VALUES (1, ?, 'lib')", (str(lib),))
    c.execute("INSERT INTO folders VALUES (2, ?, '만화 폴더')", (str(lib / "만화 폴더"),))
    c.executemany("INSERT INTO files VALUES (?, ?, 1)", [(10, "a.mp4"), (20, "b.zip")])
    c.executemany("INSERT INTO galleries VALUES (?, ?, ?)", [(7, None, "zip 갤러리"), (8, 2, "폴더 갤러리")])
    c.execute("INSERT INTO scenes VALUES (5)")
    c.execute("INSERT INTO scenes_files VALUES (5, 10, 1)")
    c.execute("INSERT INTO galleries_files VALUES (7, 20, 1)")
    c.commit()
    c.close()
    monkeypatch.setattr(sd, "get_db_path", lambda: str(db))
    monkeypatch.setattr(sd, "get_trash_path", lambda: str(trash))
    return {"db": str(db), "lib": lib, "trash": str(trash)}


def q(db, sql):
    with sqlite3.connect(db) as c:
        return c.execute(sql).fetchall()


def run_main(monkeypatch, capsys, args):
    """Stash 가 부르는 것처럼 — 표준 입력 JSON 으로 main() 을 부르고 출력 JSON 을 돌려준다"""
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps({"args": args}).encode())))
    sd.main()
    d = json.loads(capsys.readouterr().out)
    return d.get("output", d)      # 잘되면 {"output": …}, 막히면 {"error": …}


def test_scene_soft_delete_then_restore_relinks(stash, monkeypatch, capsys):
    path = str(stash["lib"] / "a.mp4")
    out = run_main(monkeypatch, capsys, {"mode": "soft_delete", "file_paths": [path]})
    assert out["deleted"] == [path] and not Path(path).exists()
    assert q(stash["db"], "SELECT * FROM scenes_files") == []
    assert [(e["kind"], e["id"], e["file_id"]) for e in sd.read_trash_log()] == [("scene", 5, 10)]
    out = run_main(monkeypatch, capsys, {"mode": "restore", "kind": "scene", "id": "5"})
    assert out == {"restored": [path], "errors": []}
    assert Path(path).exists() and q(stash["db"], "SELECT * FROM scenes_files") == [(5, 10, 1)]
    assert "장부" in run_main(monkeypatch, capsys, {"mode": "restore", "kind": "scene", "id": "5"})["error"]   # 두 번은 없다


def test_ledger_survives_db_lock_and_broken_line(stash, monkeypatch, capsys):
    def locked(*a):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(sd, "unlink_file_from_scene", locked)
    path = str(stash["lib"] / "a.mp4")
    run_main(monkeypatch, capsys, {"mode": "soft_delete", "file_paths": [path]})
    with open(sd.get_trash_log_path(), "a", encoding="utf-8") as f:
        f.write('{"kind": "scene", "id": 5, "pa')                 # 쓰다 끊긴 줄
    assert len(sd.read_trash_log()) == 1                          # 잠김에도 장부는 남았고, 깨진 줄은 건너뛴다
    assert sd.restore(stash["db"], "scene", 5)["errors"] == [] and Path(path).exists()


def test_restore_after_half_done_only_relinks(stash, monkeypatch, capsys):
    path = str(stash["lib"] / "a.mp4")
    run_main(monkeypatch, capsys, {"mode": "soft_delete", "file_paths": [path]})
    e = sd.read_trash_log()[0]
    Path(e["trash"]).rename(path)                                  # 지난 되살리기가 파일만 옮기고 멈췄다
    assert sd.restore(stash["db"], "scene", 5) == {"restored": [path], "errors": []}
    assert q(stash["db"], "SELECT * FROM scenes_files") == [(5, 10, 1)]


def test_restore_refuses_when_item_gone(stash, monkeypatch, capsys):
    path = str(stash["lib"] / "a.mp4")
    run_main(monkeypatch, capsys, {"mode": "soft_delete", "file_paths": [path]})
    with sqlite3.connect(stash["db"]) as c:
        c.execute("DELETE FROM scenes WHERE id=5")
    with pytest.raises(RuntimeError):
        sd.restore(stash["db"], "scene", 5)
    assert not Path(path).exists() and q(stash["db"], "SELECT * FROM scenes_files") == []


def test_folder_gallery_with_inner_gallery_is_refused(stash):
    inner = stash["lib"] / "만화 폴더" / "2권"
    inner.mkdir()
    with sqlite3.connect(stash["db"]) as c:
        c.execute("INSERT INTO folders VALUES (3, ?, '2권')", (str(inner),))
        c.execute("INSERT INTO galleries VALUES (9, 3, '안쪽 갤러리')")
    with pytest.raises(RuntimeError):
        sd.soft_delete_gallery(stash["db"], 8, stash["trash"])
    assert (stash["lib"] / "만화 폴더").exists()


def test_gallery_zip_and_folder_soft_delete_then_restore(stash):
    out = sd.soft_delete_gallery(stash["db"], 7, stash["trash"])
    assert out["errors"] == [] and not (stash["lib"] / "b.zip").exists()
    assert q(stash["db"], "SELECT * FROM galleries_files") == [] and q(stash["db"], "SELECT title FROM galleries WHERE id=7") == [("zip 갤러리",)]
    out = sd.soft_delete_gallery(stash["db"], 8, stash["trash"])
    assert out["errors"] == [] and not (stash["lib"] / "만화 폴더").exists()
    assert q(stash["db"], "SELECT folder_id FROM galleries WHERE id=8") == [(None,)]
    assert sd.restore(stash["db"], "gallery", 7)["errors"] == []
    assert sd.restore(stash["db"], "gallery", 8)["errors"] == []
    assert (stash["lib"] / "b.zip").exists() and (stash["lib"] / "만화 폴더" / "001.jpg").exists()
    assert q(stash["db"], "SELECT * FROM galleries_files") == [(7, 20, 1)]
    assert q(stash["db"], "SELECT folder_id FROM galleries WHERE id=8") == [(2,)]


def test_gallery_needs_trash_and_keeps_link_when_move_fails(stash, monkeypatch):
    with pytest.raises(RuntimeError):
        sd.soft_delete_gallery(stash["db"], 7, None)       # 휴지통 없으면 되살릴 길이 없어 안 한다
    def boom(path, trash):
        raise OSError("잠김")
    monkeypatch.setattr(sd, "move_to_trash", boom)
    out = sd.soft_delete_gallery(stash["db"], 7, stash["trash"])
    assert out["moved"] == [] and q(stash["db"], "SELECT * FROM galleries_files") == [(7, 20, 1)]
    assert sd.read_trash_log() == []


def test_restore_refuses_when_original_spot_taken_and_notes_clean(stash):
    sd.soft_delete_gallery(stash["db"], 7, stash["trash"])
    (stash["lib"] / "b.zip").write_bytes(b"new")
    assert "이미" in sd.restore(stash["db"], "gallery", 7)["errors"][0]["error"]
    (stash["lib"] / "b.zip").unlink()
    with sqlite3.connect(stash["db"]) as c:                 # Stash 정리(Clean)가 파일 기록을 지운 경우
        c.execute("DELETE FROM files WHERE id=20")
    out = sd.restore(stash["db"], "gallery", 7)
    assert (stash["lib"] / "b.zip").exists() and "스캔" in out["errors"][0]["error"]


def test_restore_primary_not_doubled(stash, monkeypatch, capsys):
    path = str(stash["lib"] / "a.mp4")
    run_main(monkeypatch, capsys, {"mode": "soft_delete", "file_paths": [path]})
    with sqlite3.connect(stash["db"]) as c:                 # 그사이 다른 파일이 대표가 됐다
        c.execute("INSERT INTO files VALUES (11, 'c.mp4', 1)")
        c.execute("INSERT INTO scenes_files VALUES (5, 11, 1)")
    sd.restore(stash["db"], "scene", 5)
    assert sorted(q(stash["db"], "SELECT file_id, `primary` FROM scenes_files")) == [(10, 0), (11, 1)]


def test_maid_delete_refuses_without_trash_or_file(stash, monkeypatch, capsys):
    """스태쉬mcp 지우기(require_trash) — 되살릴 수 없게 되는 경우는 아무것도 안 하고 거절한다 (spec 06 R6)"""
    path = str(stash["lib"] / "a.mp4")
    args = {"mode": "soft_delete", "file_paths": [path], "require_trash": True}
    monkeypatch.setattr(sd, "get_trash_path", lambda: None)
    assert "휴지통" in run_main(monkeypatch, capsys, args)["error"]
    monkeypatch.setattr(sd, "get_trash_path", lambda: stash["trash"])
    gone = {**args, "file_paths": [str(stash["lib"] / "없음.mp4"), path]}
    assert "디스크에 없는" in run_main(monkeypatch, capsys, gone)["error"]
    assert Path(path).exists() and q(stash["db"], "SELECT * FROM scenes_files") == [(5, 10, 1)]   # 하나도 안 건드렸다

"""스태쉬mcp 도구 서버(plugins/StashMCP/stash_mcp.py) — 「이거」 풀기·쓰기·장부·취소·이름 찾기·못 했어요 (spec 06 R5~R12).

가짜는 밖과 닿는 끝 둘만 — Stash GraphQL(`gql`)과 메이드 프로그램 다리(`bridge`).
돌리기: uv run --no-project --with pytest --with mcp python -m pytest -q -p no:cacheprovider tests/
"""
import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

os.environ["STASH_URL"] = "http://127.0.0.1:1"      # 띄울 때 태그 목록 읽기가 진짜 Stash 에 닿지 않게(곧바로 거절됨)
os.environ["MAID_BRIDGE"] = "http://127.0.0.1:1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins" / "StashMCP"))
import stash_mcp as sm  # noqa: E402

TAGS = {"거유": "492", "사정": "4", "자위": "7"}


class FakeStash:
    """영상 5 하나(파일 하나)와 태그·출연자 — 받은 쓰기를 적는다."""
    def __init__(self):
        self.scene = {"id": "5", "title": "가", "rating100": None, "o_counter": 0, "play_count": 1, "tags": [],
                      "performers": [], "files": [{"path": "D:/v/a.mp4"}], "scene_markers": []}
        self.plugin_calls, self.markers = [], []

    def __call__(self, query, variables=None):
        v = variables or {}
        if "findScene(" in query:
            return {"findScene": dict(self.scene) if v["id"] == "5" else None}
        if "sceneUpdate" in query:
            i = v["i"]
            if "rating100" in i:
                self.scene["rating100"] = i["rating100"]
            if "tag_ids" in i:
                names = {b: a for a, b in TAGS.items()}
                self.scene["tags"] = [{"id": t, "name": names[t]} for t in i["tag_ids"]]
            return {"sceneUpdate": {"id": i["id"]}}
        if "sceneAddO" in query:
            self.scene["o_counter"] += 1
            return {"sceneAddO": {"count": self.scene["o_counter"]}}
        if "sceneDeleteO" in query:
            self.scene["o_counter"] -= 1
            return {"sceneDeleteO": {"count": self.scene["o_counter"]}}
        if "sceneMarkerCreate" in query:
            self.markers.append(v["i"])
            return {"sceneMarkerCreate": {"id": "m1"}}
        if "sceneMarkerDestroy" in query:
            self.markers.pop()
            return {"sceneMarkerDestroy": True}
        if "runPluginOperation" in query:
            self.plugin_calls.append(v["a"])
            return {"runPluginOperation": {"deleted": v["a"].get("file_paths", []), "errors": []}}
        if "findGallery(" in query:
            return {"findGallery": {"id": "9", "title": "나", "image_count": 96, "files": [], "folder": None, "tags": [],
                                    "performers": []} if v["id"] == "9" else None}
        if "findPerformers" in query:
            return {"findPerformers": {"performers": [
                {"id": "1", "name": "Kanna Seto", "alias_list": ["Seto Kanna", "瀬戸環奈"]},
                {"id": "2", "name": "Mina Seto", "alias_list": []}]}}
        raise AssertionError(query)


@pytest.fixture
def stash(monkeypatch, tmp_path):
    fake = FakeStash()
    monkeypatch.setattr(sm, "gql", fake)
    monkeypatch.setattr(sm, "TAGS", TAGS)
    monkeypatch.setattr(sm, "LEDGER", tmp_path / "ledger.jsonl")
    fake.now = {"kind": "scene", "id": "5", "pos": 75.4, "paused": False}
    fake.orders = []
    fake.look = {"text": "[주인님이 지금 Stash 에서 보는 것] 영상 「가」", "note": "영상 「가」를 봄", "jpeg": "SlBH"}

    fake.gate = True

    def bridge(path, body=None, timeout=3):
        if path == "/stash/gate":
            return {"open": fake.gate}
        if path == "/stash/state":
            return {"now": fake.now}
        if path == "/stash/look":
            return fake.look
        fake.orders.append(body)
        return None
    monkeypatch.setattr(sm, "bridge", bridge)
    return fake


def test_all_tools_are_on_one_server():
    names = {t.name for t in asyncio.run(sm.mcp.list_tools())}
    assert names == {"look", "info", "find", "open_item", "open_search", "player", "set_rating", "edit_tags", "add_marker",
                     "add_o", "delete", "restore", "undo"}


def test_rating_this_then_undo(stash):
    assert "별점 없음 → 별 4개" in sm.set_rating(4)          # id 없이 — 지금 화면의 영상 (R7)
    assert stash.scene["rating100"] == 80
    rec = json.loads(sm.LEDGER.read_text(encoding="utf-8").splitlines()[0])
    assert (rec["kind"], rec["id"], rec["what"], rec["before"], rec["after"]) == ("scene", "5", "rating", None, 80)  # R9
    assert "되돌렸어요" in sm.undo()
    assert stash.scene["rating100"] is None
    assert sm.undo() == "되돌릴 것이 없어요"                    # 같은 것을 두 번 되돌리지 않는다 (R10)


def test_nothing_on_screen_asks_instead_of_writing(stash):
    stash.now = {"kind": "other", "page_kind": "scenes"}
    out = sm.set_rating(5)
    assert out.startswith("못 했어요") and "물어보세요" in out and stash.scene["rating100"] is None
    stash.now = None
    assert "물어보세요" in sm.add_o()
    stash.now = {"kind": "gallery", "id": "9"}
    assert "물어보세요" in sm.add_marker("사정")                 # 화면은 갤러리 — 영상 마커를 달 곳이 아니다
    assert not sm.LEDGER.exists()


def test_tags_by_near_name_and_undo(stash):
    assert sm.edit_tags(add=["거우"]).endswith("+거유")      # 받아쓰기 실수 「거우」 → 거유 (R11)
    assert [t["name"] for t in stash.scene["tags"]] == ["거유"]
    sm.edit_tags(add=["자위"], remove=["거유"])
    assert [t["name"] for t in stash.scene["tags"]] == ["자위"]
    sm.undo()
    assert [t["name"] for t in stash.scene["tags"]] == ["거유"]
    assert "못 했어요" in sm.edit_tags(add=["없는태그"])


def test_performer_aliases_are_one_but_two_people_ask(stash):
    assert sm.performer_id("seto kanna") == "1"
    assert sm.performer_id("瀬戸環奈") == "1"
    with pytest.raises(sm.Ask, match="여럿"):
        sm.performer_id("Seto")                                  # Kanna Seto 와 Mina Seto
    with pytest.raises(sm.Ask, match="있는 출연자: .*Kanna Seto"):
        sm.performer_id("세토 칸나")                             # 글자가 달라 못 맞추면 있는 이름을 보여 다시 고르게


def test_marker_at_playing_time_and_undo(stash):
    assert "1:15 에 마커 「사정」" in sm.add_marker("사정")
    assert stash.markers[0]["seconds"] == 75.4 and stash.markers[0]["primary_tag_id"] == "4"
    sm.undo()
    assert stash.markers == []


def test_number_without_kind_asks(stash):
    assert "종류" in sm.set_rating(4, id="5") and stash.scene["rating100"] is None   # 갤러리 5 일 수도 있다


def test_undo_that_fails_is_skipped_next_time(stash, monkeypatch):
    sm.set_rating(3)
    sm.add_marker("사정")
    stash.markers.clear()                                       # 주인님이 Stash 화면에서 먼저 지웠다
    orig = stash.__call__

    def gone(query, variables=None):
        if "sceneMarkerDestroy" in query:
            raise sm.Ask("마커가 없어요")
        return orig(query, variables)
    monkeypatch.setattr(sm, "gql", gone)
    assert "건너뛰어요" in sm.undo()
    assert "되돌렸어요" in sm.undo() and stash.scene["rating100"] is None   # 막힌 마커를 건너뛰고 그 앞 별점으로


def test_o_and_undo(stash):
    assert "O 1" in sm.add_o()
    sm.undo()
    assert stash.scene["o_counter"] == 0


def test_delete_is_soft_and_undo_restores(stash):
    assert "휴지통" in sm.delete()
    assert stash.plugin_calls == [{"mode": "soft_delete", "file_paths": ["D:/v/a.mp4"], "require_trash": True}]   # R6
    sm.undo()
    assert stash.plugin_calls[-1] == {"mode": "restore", "kind": "scene", "id": "5"}


def test_open_item_hands_screen_command_to_bridge(stash, monkeypatch):
    monkeypatch.setattr(sm, "_wait_screen", lambda kind, id, secs=4.0: True)
    assert sm.open_item("scene", "5", at_seconds=30, play=True).startswith("열었어요")
    assert stash.orders == [{"do": "go", "path": "/scenes/5?t=30&autoplay=true"}]
    stash.now = {"kind": "gallery", "id": "9"}
    assert "라이트박스" in sm.player("flip", 1)                 # 라이트박스가 안 열려 있다
    stash.now = {"kind": "gallery", "id": "9", "page": 3, "total": 20}
    assert sm.player("page", 10) == "보냈어요" and stash.orders[-1] == {"do": "page", "to": 10}


def test_stash_and_bridge_down_say_why(monkeypatch):
    out = sm.set_rating(3)                                       # 진짜 bridge — 문을 못 물음, 아무것도 안 한다
    assert out.startswith("못 했어요") and "다리" in out
    monkeypatch.setattr(sm, "gate", lambda: None)
    out = sm.set_rating(3, kind="scene", id="5")                 # 진짜 gql — 127.0.0.1:1 은 곧바로 거절
    assert out.startswith("못 했어요") and "Stash" in out


def test_closed_gate_does_nothing(stash):
    """메이드 프로그램의 개인 모드가 꺼져 있으면 어떤 도구도 Stash 에 쓰거나 화면을 움직이지 않는다 (R14)."""
    stash.gate = False
    assert "개인 모드" in sm.set_rating(4) and stash.scene["rating100"] is None
    assert "개인 모드" in sm.open_item("scene", "5") and stash.orders == []
    assert "개인 모드" in sm.info()
    assert "개인 모드" in sm.look()[0]


def test_look_returns_words_and_picture(stash):
    """look — 다리가 만든 그림을 MCP 그림으로 (spec 06 R13). 볼 것이 없으면 글로 말한다."""
    out = asyncio.run(sm.mcp.call_tool("look", {}))
    content = out.content
    kinds = [c.type for c in content]
    assert kinds == ["text", "image"] and content[1].data == "SlBH" and "영상 「가」" in content[0].text
    stash.look = {"text": None}
    assert "안 열려" in sm.look()[0]
    stash.look = {"text": None, "why": "stash"}
    assert "못 읽었어요" in sm.look()[0]                         # 보고는 있는데 Stash 가 늦다 — 「안 열려」라고 하지 않는다
    stash.look = {"text": "갤러리 「나」, 표지·목록을 보는 중", "kind": "gallery", "jpeg": None}
    assert "라이트박스" in sm.look()[1]


def test_image_info_names_its_gallery(stash):
    stash.scene  # noqa: B018
    it = {"id": "3", "title": "", "rating100": None, "galleries": [{"id": "9", "title": "", "files": [{"path": "D:/m/작품.zip"}]}]}
    assert "갤러리 9 「작품」" in sm.line("image", it)


def test_gallery_info_page_total_falls_back_to_image_count(stash):
    """라이트박스 기본 모드는 total 을 안 보낸다 — 「None쪽」 대신 갤러리 장 수 (R1)."""
    stash.now = {"kind": "gallery", "id": "9", "page": 21}
    assert "지금 21 / 96쪽" in sm.info()
    stash.now = {"kind": "gallery", "id": "9", "page": 21, "total": 50}
    assert "지금 21 / 50쪽" in sm.info()

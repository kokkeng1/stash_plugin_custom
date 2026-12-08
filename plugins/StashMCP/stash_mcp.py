"""스태쉬mcp 도구 서버 — 메이드가 말로 Stash 를 다룬다: 찾기·보기·열기·재생 조작·별점·태그·마커·O·지우기·되살리기·취소 (spec 06 R5~R12).

MCP(stdio) 서버. 메이드 프로그램(VoiceClaude)이 메이드 세션에만 붙인다 — 루나는 프로그램이 직접, Claude 메이드는 --mcp-config 로.
- 읽기·쓰기: Stash GraphQL (STASH_URL, 기본 http://localhost:9999). 지우기·되살리기는 softDelete 플러그인 작업(runPluginOperation)
- 「이거」·화면 움직이기: 메이드 프로그램 다리(MAID_BRIDGE, 기본 http://127.0.0.1:8766) — 지금 보는 것을 묻고, 화면 명령을 맡긴다.
  다리가 Stash 화면의 스태쉬mcp 플러그인(stashmcp.js)에 넘긴다
- 쓴 것은 장부(STASH_MCP_LEDGER, 기본 ~/.stash-mcp/ledger.jsonl)에 이전 값·새 값과 함께 한 줄씩 — 「취소」가 이걸로 되돌린다
실행: python stash_mcp.py  (mcp 패키지 필요)
"""
from __future__ import annotations

import difflib
import functools
import json
import os
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

import base64

from mcp.server.mcpserver import Image, MCPServer

STASH = os.environ.get("STASH_URL", "http://localhost:9999").rstrip("/")
BRIDGE = os.environ.get("MAID_BRIDGE", "http://127.0.0.1:8766").rstrip("/")
LEDGER = Path(os.environ.get("STASH_MCP_LEDGER") or Path.home() / ".stash-mcp" / "ledger.jsonl")
MAX_FIND = 10


class Ask(Exception):
    """도구가 쓰지 않고 멈춘 까닭 — 메이드가 주인님께 되묻거나 그대로 전한다."""


# ------------------------------------------------------------------ 바깥과 닿는 끝 둘
def gql(query: str, variables: dict | None = None) -> dict:
    req = urllib.request.Request(STASH + "/graphql", json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read())
    except (OSError, ValueError) as e:
        raise Ask(f"Stash 가 대답하지 않아요 ({e.__class__.__name__}) — 꺼져 있을 수 있어요")
    if d.get("errors"):
        raise Ask("Stash 오류: " + "; ".join(str(x.get("message")) for x in d["errors"]))
    return d.get("data") or {}


def bridge(path: str, body: dict | None = None, timeout: float = 3) -> dict | None:
    req = urllib.request.Request(BRIDGE + path, json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raise Ask(f"메이드 프로그램 다리가 거절했어요 ({e.code})")
    except TimeoutError:
        raise Ask("메이드 프로그램 다리가 늦어요 — 잠시 뒤 다시")
    except OSError:
        raise Ask("메이드 프로그램 다리(8766)가 안 열려 있어요 — 화면 일은 못 해요")
    return json.loads(raw) if raw else None


# ------------------------------------------------------------------ 이름 → 번호 (R11 목록 안에서만, 비슷한 이름도)
def _tags() -> dict[str, str]:
    try:
        return {t["name"]: t["id"] for t in gql("{findTags(filter:{per_page:-1}){tags{id name}}}")["findTags"]["tags"]}
    except Ask:
        return {}


TAGS = _tags()          # 띄울 때 한 번 — 태그 인자를 이 목록 안에서만 고르게(enum). 태그를 새로 만들면 메이드 세션을 다시 연다
TagName = Literal[tuple(sorted(TAGS))] if TAGS else str   # type: ignore[valid-type]


def pick(word: str, names: dict[str, str], what: str) -> str:
    """이름 → 번호. 똑같으면 그것, 아니면 비슷한 것 하나만 있을 때 그것 — 여럿이거나 없으면 Ask (받아쓰기·글자 실수, R11)."""
    if word in names:
        return names[word]
    key = lambda t: unicodedata.normalize("NFD", t.lower().replace(" ", ""))   # noqa: E731 — 한글은 자모로 풀어 비교(「거우」~「거유」)
    low = {key(n): n for n in names}
    w = key(word)
    if w in low:
        return names[low[w]]
    near = difflib.get_close_matches(w, list(low), n=3, cutoff=0.6) or [k for k in low if w and (w in k or k in w)][:3]
    if len({names[low[k]] for k in near}) == 1:     # 한 출연자의 다른 이름들뿐이면 그 하나
        return names[low[near[0]]]
    if near:
        raise Ask(f"{what} 「{word}」가 여럿과 비슷해요: {', '.join(low[k] for k in near)} — 어느 것인지 물어보세요")
    hint = f" — 있는 {what}: {', '.join(sorted(names))}" if len(names) <= 200 else ""   # 「세토 칸나」처럼 글자가 달라 못 맞춘 것을 메이드가 골라 다시 부르게
    raise Ask(f"{what} 「{word}」를 못 찾았어요{hint}")


def tag_id(name: str) -> str:
    return pick(name, TAGS or _tags(), "태그")


def performer_id(name: str) -> str:
    ps = gql("{findPerformers(filter:{per_page:-1}){performers{id name alias_list}}}")["findPerformers"]["performers"]
    return pick(name, {n: p["id"] for p in ps for n in [p["name"], *p["alias_list"]]}, "출연자")


# ------------------------------------------------------------------ 「이거」 (R7)
Kind = Literal["scene", "gallery", "image"]


def screen() -> dict | None:
    return (bridge("/stash/state") or {}).get("now")


def target(kind: Optional[str], id: Optional[str]) -> tuple[str, str]:
    """id 를 주면 그것, 안 주면 지금 화면의 항목 — 없거나 종류가 다르면 쓰지 않고 Ask."""
    if id:
        if not str(id).isdigit():
            raise Ask(f"번호 「{id}」가 숫자가 아니에요")
        if not kind:        # 갤러리 57 과 영상 57 은 다른 것 — 번호만으로 고르지 않는다
            raise Ask("번호를 줄 때는 종류(scene·gallery·image)도 함께 주세요")
        return kind, str(id)
    now = screen()
    if not now or now.get("kind") not in ("scene", "gallery", "image"):
        raise Ask("지금 Stash 화면에 영상·갤러리·이미지가 안 열려 있어요 — 어느 것인지 주인님께 물어보세요")
    if kind and now["kind"] != kind:
        raise Ask(f"지금 화면은 {now['kind']} 이에요 ({kind} 아님) — 어느 것인지 물어보세요")
    return now["kind"], now["id"]


FIELDS = {
    "scene": "id title date rating100 o_counter play_count resume_time files{path duration} tags{id name} "
             "performers{name} studio{name} scene_markers{id title seconds primary_tag{name}}",
    "gallery": "id title date rating100 image_count files{path} folder{path} tags{id name} performers{name} studio{name}",
    "image": "id title rating100 o_counter tags{id name} performers{name} galleries{id title files{path} folder{path}}",
}
FIND = {"scene": "findScene", "gallery": "findGallery", "image": "findImage"}
UPDATE = {"scene": ("sceneUpdate", "SceneUpdateInput"), "gallery": ("galleryUpdate", "GalleryUpdateInput"),
          "image": ("imageUpdate", "ImageUpdateInput")}


def item(kind: str, id: str) -> dict:
    it = gql(f"query($id:ID!){{{FIND[kind]}(id:$id){{{FIELDS[kind]}}}}}", {"id": id})[FIND[kind]]
    if not it:
        raise Ask(f"{kind} {id} 가 Stash 에 없어요")
    return it


def update(kind: str, id: str, **fields):
    name, typ = UPDATE[kind]
    gql(f"mutation($i:{typ}!){{{name}(input:$i){{id}}}}", {"i": {"id": id, **fields}})


def _name(it: dict) -> str:
    if it.get("title"):
        return it["title"]
    for f in (it.get("files") or []) + ([it["folder"]] if it.get("folder") else []):
        return Path(f["path"]).stem
    return f"#{it['id']}"


def _stars(r) -> str:
    return "별점 없음" if r is None else f"별 {r / 20:g}개"


def line(kind: str, it: dict) -> str:
    bits = [f"{kind} {it['id']}", _name(it), _stars(it.get("rating100"))]
    if it.get("performers"):
        bits.append(", ".join(p["name"] for p in it["performers"][:3]))
    if kind == "scene":
        bits.append(f"본 횟수 {it.get('play_count') or 0}")
    if kind == "gallery":
        bits.append(f"{it.get('image_count')}쪽")
    if kind == "image" and it.get("galleries"):     # 만화 한 쪽이면 작품 이름은 갤러리 쪽에 있다
        bits.append("갤러리 " + ", ".join(f"{g['id']} 「{_name(g)}」" for g in it["galleries"][:2]))
    return " · ".join(bits)


# ------------------------------------------------------------------ 장부·취소 (R9·R10)
def write(kind: str, id: str, what: str, before, after, label: str, **extra) -> str:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    rec = {"at": datetime.now().isoformat(timespec="seconds"), "key": uuid.uuid4().hex[:12], "kind": kind, "id": id,
           "what": what, "before": before, "after": after, "label": label, **extra}
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return label


def ledger() -> list[dict]:
    try:
        lines = LEDGER.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


# ------------------------------------------------------------------ 도구
mcp = MCPServer("stash", instructions=(
    "주인님의 Stash(영상·갤러리·이미지 모음)를 다루는 도구. 주인님이 시킨 것만 쓴다 — 혼자 판단해 별점·태그·지우기·화면 이동을 하지 않는다. "
    "id 를 빼면 주인님이 지금 Stash 화면에서 보는 항목이 대상이다(「이거」). 쓴 뒤에는 무엇을 했는지 짧게 말한다. "
    "도구가 「물어보세요」를 돌려주면 쓰지 말고 주인님께 묻는다. 「취소」·「방금 거 되돌려」면 undo."))


def gate():
    """메이드 프로그램이 지금 Stash 를 쓰게 하나 — 개인 모드가 꺼져 있으면 아무 도구도 안 한다(메이드 프로그램 spec 12 R34).
    다리가 안 열려 있거나 옛 다리라 모르면 쓰지 않는다."""
    if not (bridge("/stash/gate") or {}).get("open"):
        raise Ask("지금은 Stash 를 쓸 수 없어요 — 메이드 프로그램의 개인 모드가 꺼져 있어요")


def tool(fn):
    """Ask 는 오류가 아니라 메이드가 읽을 글로 — 「못 했어요: …」. 무엇을 하든 먼저 문(gate)을 본다."""
    @functools.wraps(fn)
    def run(*a, **k):
        try:
            gate()
            return fn(*a, **k)
        except Ask as e:
            return f"못 했어요: {e}"
    mcp.tool()(run)
    return run


@tool
def info(kind: Optional[Kind] = None, id: Optional[str] = None) -> str:
    """항목 하나의 자세한 정보(제목·별점·태그·출연자·본 횟수·마커). id 를 빼면 지금 화면의 것과 화면 위치(재생 시각·쪽)."""
    now = screen() if not id else None
    kind, id = target(kind, id)
    it = item(kind, id)
    out = [line(kind, it)]
    if it.get("tags"):
        out.append("태그: " + ", ".join(t["name"] for t in it["tags"]))
    if it.get("o_counter"):
        out.append(f"O {it['o_counter']}")
    if it.get("scene_markers"):
        out.append("마커: " + ", ".join(f"{int(m['seconds']) // 60}:{int(m['seconds']) % 60:02d} {m['title'] or m['primary_tag']['name']}"
                                      for m in it["scene_markers"]))
    if now and now.get("id") == id:
        if "pos" in now:
            out.append(f"지금 {int(now['pos']) // 60}:{int(now['pos']) % 60:02d} {'멈춤' if now.get('paused') else '재생 중'}")
        if "page" in now:
            total = now.get("total") or it.get("image_count")     # 플러그인은 만화 뷰어일 때만 total 을 보낸다 — 그 밖엔 갤러리 장 수
            out.append(f"지금 {now['page']}" + (f" / {total}쪽" if total else "쪽"))
    return "\n".join(out)


@mcp.tool(structured_output=False)
def look() -> list:
    """주인님이 지금 Stash 화면에서 보는 것을 본다 — 영상은 지금 장면, 갤러리는 보고 있는 쪽 그림, 이미지는 그 그림과 짧은 설명.
    「이 장면 어때」「이거 누구야」처럼 화면을 두고 말할 때 먼저 부른다."""
    try:
        gate()
        d = bridge("/stash/look", timeout=10) or {}
    except Ask as e:
        return [f"못 했어요: {e}"]
    if not d.get("text"):
        if d.get("why") == "stash":
            return ["못 했어요: 주인님이 보는 항목을 Stash 에서 못 읽었어요(Stash 가 늦거나 꺼졌을 수 있어요)"]
        return ["지금 Stash 화면에 영상·갤러리·이미지가 안 열려 있어요(또는 Stash 창이 안 보여요)"]
    out: list = [d["text"]]
    if d.get("jpeg"):
        out.append(Image(data=base64.b64decode(d["jpeg"]), format="jpeg"))
    elif d.get("kind") == "gallery":
        out.append("(그림은 없어요 — 갤러리 표지·목록 화면이라 라이트박스를 열어야 쪽 그림이 와요)")
    else:
        out.append("(그림을 못 만들었어요)")
    return out


Sort = Literal["new", "rating", "random", "most_played", "least_recent"]
SORTS = {"new": ("created_at", "DESC"), "rating": ("rating", "DESC"), "random": ("random", "DESC"),
         "most_played": ("play_count", "DESC"), "least_recent": ("last_played_at", "ASC")}


@tool
def find(kind: Literal["scene", "gallery"] = "scene", text: str = "", tags: list[TagName] = [],  # noqa: B006
         performer: str = "", rating: Literal["any", "unrated", "rated"] = "any", min_stars: int = 0,
         sort: Sort = "new", limit: int = 5) -> str:
    """영상·갤러리 찾기. 만화·동인지는 gallery, 동영상은 scene. text 는 제목·경로 검색어, tags 는 모두 붙은 것, performer 는 출연자 이름(비슷해도 됨),
    rating unrated 는 별점 없는 것, min_stars 는 그 별 이상. sort: new 최근 추가 · rating 별점 높은 · random · most_played · least_recent 오래 안 본."""
    f: dict = {}
    if tags:
        f["tags"] = {"value": [tag_id(t) for t in tags], "modifier": "INCLUDES_ALL"}
    if performer:
        f["performers"] = {"value": [performer_id(performer)], "modifier": "INCLUDES"}
    if rating == "unrated":
        f["rating100"] = {"value": 0, "modifier": "IS_NULL"}
    elif rating == "rated" or min_stars:
        f["rating100"] = {"value": max(min_stars * 20 - 1, 0), "modifier": "GREATER_THAN"}
    by, dirn = SORTS[sort]
    filt = {"q": text, "per_page": max(1, min(limit, MAX_FIND)), "sort": by, "direction": dirn}
    if kind == "scene":
        d = gql(f"query($f:FindFilterType,$s:SceneFilterType){{findScenes(filter:$f,scene_filter:$s){{count scenes{{{FIELDS['scene']}}}}}}}",
                {"f": filt, "s": f})["findScenes"]
        rows = d["scenes"]
    else:
        d = gql(f"query($f:FindFilterType,$s:GalleryFilterType){{findGalleries(filter:$f,gallery_filter:$s){{count galleries{{{FIELDS['gallery']}}}}}}}",
                {"f": filt, "s": f})["findGalleries"]
        rows = d["galleries"]
    if not rows:
        return "찾은 것이 없어요"
    return f"모두 {d['count']}개 중 {len(rows)}개:\n" + "\n".join(line(kind, it) for it in rows)


# ---- 화면 움직이기 (R8) — 명령을 맡기고, 열기는 화면이 바뀌었는지 잠깐 본다
def order(cmd: dict):
    bridge("/stash/cmd", cmd)


def _wait_screen(kind: str, id: str, secs: float = 4.0) -> bool:
    end = time.time() + secs
    while time.time() < end:
        time.sleep(0.5)
        now = screen()
        if now and now.get("kind") == kind and now.get("id") == id:
            return True
    return False


PATHS = {"scene": "/scenes", "gallery": "/galleries", "image": "/images"}


@tool
def open_item(kind: Kind, id: str, at_seconds: Optional[float] = None, play: bool = False) -> str:
    """Stash 화면에 항목을 연다. 영상은 at_seconds 시각부터, play 면 바로 재생."""
    it = item(kind, id)
    q = {}
    if kind == "scene" and at_seconds:
        q["t"] = int(at_seconds)
    if kind == "scene" and play:
        q["autoplay"] = "true"
    order({"do": "go", "path": f"{PATHS[kind]}/{id}" + ("?" + urllib.parse.urlencode(q) if q else "")})
    ok = _wait_screen(kind, id)
    return f"열었어요: {line(kind, it)}" if ok else f"열라고 보냈는데 화면이 아직 안 바뀌었어요 (Stash 창이 안 보이거나 닫혀 있을 수 있어요): {_name(it)}"


@tool
def open_search(kind: Literal["scene", "gallery"], text: str) -> str:
    """Stash 화면에 검색 목록을 연다 — 주인님이 직접 훑어보게."""
    order({"do": "go", "path": f"{PATHS[kind]}?" + urllib.parse.urlencode({"q": text})})
    return f"「{text}」 검색 화면을 열라고 보냈어요"


@tool
def player(action: Literal["play", "pause", "seek", "skip", "page", "flip"], value: Optional[float] = None) -> str:
    """지금 화면 조작. play·pause, seek 은 value 초로 이동, skip 은 value 초만큼 앞(+)·뒤(-),
    page 는 갤러리 라이트박스 value 쪽으로, flip 은 value 쪽만큼 넘김(+다음, -앞)."""
    now = screen()
    if not now:
        return "못 했어요: Stash 화면이 안 보여요"
    if action in ("play", "pause", "seek", "skip") and now.get("kind") != "scene":
        return "못 했어요: 지금 화면이 영상이 아니에요"
    if action in ("page", "flip") and "page" not in now:
        return "못 했어요: 갤러리 라이트박스(쪽 넘겨 보는 화면)가 안 열려 있어요"
    if action in ("seek", "skip", "page", "flip") and value is None:
        return "못 했어요: value 가 필요해요"
    if action in ("play", "pause"):
        order({"do": action})
    elif action in ("seek", "page"):
        order({"do": action, "to": value})
    else:
        order({"do": action, "by": value})
    return "보냈어요"


# ---- 쓰기 (R5·R9)
@tool
def set_rating(stars: float, kind: Optional[Kind] = None, id: Optional[str] = None) -> str:
    """별점 매기기 0~5(반 개 가능, 0 은 별점 지움). id 를 빼면 지금 화면의 것."""
    if not 0 <= stars <= 5:
        return "못 했어요: 별점은 0~5"
    kind, id = target(kind, id)
    it = item(kind, id)
    new = None if stars == 0 else int(round(stars * 20))
    update(kind, id, rating100=new)
    return write(kind, id, "rating", it.get("rating100"), new, f"{_name(it)} — {_stars(it.get('rating100'))} → {_stars(new)}")


@tool
def edit_tags(add: list[TagName] = [], remove: list[TagName] = [], kind: Optional[Kind] = None,  # noqa: B006
              id: Optional[str] = None) -> str:
    """태그 붙이기·떼기 (있는 태그 목록 안에서만). id 를 빼면 지금 화면의 것."""
    if not add and not remove:
        return "못 했어요: 붙이거나 뗄 태그가 없어요"
    kind, id = target(kind, id)
    it = item(kind, id)
    before = [t["id"] for t in it.get("tags") or []]
    adds, rems = [tag_id(t) for t in add], [tag_id(t) for t in remove]
    after = [t for t in before if t not in rems] + [t for t in adds if t not in before and t not in rems]
    update(kind, id, tag_ids=after)
    names = {v: k for k, v in (TAGS or _tags()).items()}         # 비슷한 이름으로 받았어도 실제 붙인 태그 이름으로 되읽는다
    return write(kind, id, "tags", before, after,
                 f"{_name(it)} — " + " ".join([*(f"+{names.get(t, t)}" for t in adds), *(f"-{names.get(t, t)}" for t in rems)]))


@tool
def add_marker(tag: TagName, title: str = "", at_seconds: Optional[float] = None, id: Optional[str] = None) -> str:
    """영상에 마커 달기. at_seconds 를 빼면 지금 재생 시각, id 를 빼면 지금 화면의 영상."""
    kind, id = target("scene", id)
    if at_seconds is None:
        now = screen()
        if not now or now.get("id") != id or "pos" not in now:
            return "못 했어요: 지금 재생 시각을 몰라요 — 몇 분 몇 초인지 물어보세요"
        at_seconds = now["pos"]
    it = item(kind, id)
    m = gql("mutation($i:SceneMarkerCreateInput!){sceneMarkerCreate(input:$i){id}}",
            {"i": {"scene_id": id, "title": title, "seconds": float(at_seconds), "primary_tag_id": tag_id(tag)}})["sceneMarkerCreate"]
    t = int(at_seconds)
    return write(kind, id, "marker", None, m["id"], f"{_name(it)} — {t // 60}:{t % 60:02d} 에 마커 「{title or tag}」")


@tool
def add_o(kind: Optional[Literal["scene", "image"]] = None, id: Optional[str] = None) -> str:
    """O 하나 올리기 (영상·이미지). id 를 빼면 지금 화면의 것."""
    kind, id = target(kind, id)
    if kind == "gallery":
        return "못 했어요: 갤러리에는 O 가 없어요"
    it = item(kind, id)
    if kind == "scene":
        n = gql("mutation($id:ID!){sceneAddO(id:$id){count}}", {"id": id})["sceneAddO"]["count"]
    else:
        n = gql("mutation($id:ID!){imageIncrementO(id:$id)}", {"id": id})["imageIncrementO"]
    return write(kind, id, "o", it.get("o_counter") or 0, n, f"{_name(it)} — O {n}")


def plugin(args: dict) -> dict:
    return gql("mutation($a:Map){runPluginOperation(plugin_id:\"softDelete\",args:$a)}", {"a": args})["runPluginOperation"] or {}


def _soft_delete(kind: str, id: str) -> dict:
    if kind == "scene":
        paths = [f["path"] for f in item(kind, id).get("files") or []]
        if not paths:
            raise Ask("이미 파일이 없는 영상이에요")
        out = plugin({"mode": "soft_delete", "file_paths": paths, "require_trash": True})
    else:
        out = plugin({"mode": "soft_delete_gallery", "gallery_id": id})
    if out.get("errors"):
        raise Ask("휴지통으로 못 옮긴 것이 있어요: " + "; ".join(str(e.get("error")) for e in out["errors"]))
    if not out.get("moved", out.get("deleted")):
        raise Ask("휴지통으로 옮긴 파일이 없어요")
    return out


@tool
def delete(kind: Optional[Literal["scene", "gallery"]] = None, id: Optional[str] = None) -> str:
    """지우기 — 파일을 Stash 휴지통 폴더로 옮기고 Stash 기록(별점·태그)은 남긴다. restore 나 undo 로 되돌린다. id 를 빼면 지금 화면의 것."""
    kind, id = target(kind, id)
    if kind == "image":
        return "못 했어요: 이미지 하나만 지우기는 아직 못 해요"
    it = item(kind, id)
    _soft_delete(kind, id)
    return write(kind, id, "delete", None, None, f"{_name(it)} — 휴지통으로 (되살릴 수 있어요)")


def _restore(kind: str, id: str) -> dict:
    out = plugin({"mode": "restore", "kind": kind, "id": id})
    if out.get("errors"):
        raise Ask("되살리다 막힌 것이 있어요: " + "; ".join(str(e.get("error")) for e in out["errors"]))
    return out


@tool
def restore(kind: Literal["scene", "gallery"], id: str) -> str:
    """휴지통으로 보낸 영상·갤러리를 되살린다 — 파일을 원래 자리로, Stash 연결도 다시."""
    _restore(kind, id)
    it = item(kind, id)
    return write(kind, id, "restore", None, None, f"{_name(it)} — 되살렸어요")


@tool
def undo() -> str:
    """바로 앞에 쓴 것(별점·태그·마커·O·지우기) 하나를 쓰기 전으로 되돌린다."""
    done = set()
    for r in reversed(ledger()):
        if r.get("what") == "undo":
            done.add(r.get("undid"))
            continue
        if r.get("key") in done or "kind" not in r:
            continue
        kind, id, what, before = r["kind"], r["id"], r["what"], r.get("before")
        if what == "restore":
            return "못 했어요: 바로 앞 일이 되살리기예요 — 다시 지우려면 delete 로"
        try:
            _revert(r, kind, id, what, before)
        except Ask as e:        # 이 항목은 건너뛴다고 적는다 — 다음 취소가 같은 항목에서 영영 막히지 않게
            write(kind, id, "undo", None, None, f"취소 못 함 — {r.get('label', what)}", undid=r.get("key"))
            return f"못 했어요: {r.get('label', what)} 을 되돌리다 막혔어요({e}) — 이 항목은 건너뛰어요"
        write(kind, id, "undo", None, None, f"취소 — {r.get('label', what)}", undid=r.get("key"))   # 같은 것을 두 번 취소하지 않게
        return f"되돌렸어요: {r.get('label', what)}"
    return "되돌릴 것이 없어요"


def _revert(r: dict, kind: str, id: str, what: str, before):
    """장부 한 줄을 쓰기 전 값으로 — 막히면 Ask."""
    if what == "rating":
        update(kind, id, rating100=before)
    elif what == "tags":
        update(kind, id, tag_ids=before)
    elif what == "marker":
        gql("mutation($id:ID!){sceneMarkerDestroy(id:$id)}", {"id": r["after"]})
    elif what == "o":
        for _ in range(max(int(r["after"]) - int(before), 0)):
            gql("mutation($id:ID!){sceneDeleteO(id:$id){count}}" if kind == "scene"
                else "mutation($id:ID!){imageDecrementO(id:$id)}", {"id": id})
    elif what == "delete":
        _restore(kind, id)


if __name__ == "__main__":
    mcp.run()

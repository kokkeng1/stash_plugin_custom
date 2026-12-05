#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""갤러리 자동 스크레이핑 - Manga Utilities 백엔드.

두 가지 모드로 동작한다.

  훅 모드 (Gallery.Create.Post)
      스캔이 갤러리를 만들 때마다 그 갤러리 스크랩을 작업 큐에 넣고 바로 끝낸다
      (args mode=gallery 로 다시 불림). 스캔은 기다리지 않는다.
      'Auto-scrape New Galleries' 토글이 켜져 있을 때만 동작한다.

  일괄 모드 (--bulk, Tasks 화면에서 실행)
      아직 URL이 없는 갤러리를 모두 찾아 처리한다.
      토글과 무관하게 사용자가 실행한 것이므로 항상 동작한다.

  주소 모드 (args mode=url, gallery_id, url — runPluginOperation 으로 부름)
      주소를 아는 갤러리 하나를 그 주소로 바로 스크랩한다. 작가 신작 추적이 쓴다.

연결 실패: 스크레이퍼가 사이트에 한 번도 닿지 못하면 오류로 끝나고(GraphQL 오류),
여기서는 「후보 없음」과 나눠 'failed' 로 센다. 다시 받는 길은 그대로 남는다 —
주소가 없으면 --bulk, 주소는 있는데 원문 칸(eh_tags)이 비면 --retag-missing.

공통 원칙:
  - 비어있는 필드만 채운다. 기존 값은 덮어쓰지 않는다.
  - 태그/스튜디오는 이미 존재하는 것만 연결하고 새로 만들지 않는다.
  - 스크레이퍼의 제목 게이트를 통과하지 못하면 건너뛴다.
"""

import json
import sys
import time
import urllib.request

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PLUGIN_ID = "kokkengMangaViewer"
DEFAULT_SCRAPER = "exhentai-search"
DEFAULT_DELAY = 2.0

_endpoint = None
_cookie = None


# ── Stash 로그 프로토콜 ────────────────────────────────
# stderr 에 \x01 + 레벨문자 + \x02 + 메시지 형태로 쓰면 서버가 레벨을 인식한다.

def log(msg, level="i"):
    sys.stderr.write("\x01%s\x02[AutoScrape] %s\n" % (level, msg))
    sys.stderr.flush()


def progress(fraction):
    sys.stderr.write("\x01p\x02%f\n" % max(0.0, min(1.0, fraction)))
    sys.stderr.flush()


# ── GraphQL ───────────────────────────────────────────

def setup(server):
    global _endpoint, _cookie
    scheme = server.get("Scheme") or "http"
    host = server.get("Host") or "localhost"
    if host in ("0.0.0.0", "::"):
        host = "localhost"
    port = server.get("Port") or 9999
    _endpoint = "%s://%s:%d/graphql" % (scheme, host, port)

    ck = server.get("SessionCookie")
    if ck and ck.get("Name"):
        _cookie = "%s=%s" % (ck["Name"], ck.get("Value", ""))


def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if _cookie:
        headers["Cookie"] = _cookie
    req = urllib.request.Request(_endpoint, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=180) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError(payload["errors"][0].get("message", "unknown error"))
    return payload.get("data") or {}


def get_settings():
    data = gql("{ configuration { plugins } }")
    plugins = (data.get("configuration") or {}).get("plugins") or {}
    return plugins.get(PLUGIN_ID) or {}


GALLERY_FIELDS = """
  id title date urls custom_fields
  studio { id }
  tags { id }
  files { basename }
"""


def get_gallery(gid):
    data = gql(
        "query($id: ID!) { findGallery(id: $id) { %s } }" % GALLERY_FIELDS,
        {"id": str(gid)},
    )
    return data.get("findGallery")


def find_unscraped():
    """URL이 없는 갤러리 = 아직 스크레이핑되지 않은 갤러리."""
    data = gql(
        """query($f: FindFilterType, $gf: GalleryFilterType) {
             findGalleries(filter: $f, gallery_filter: $gf) {
               count
               galleries { %s }
             }
           }""" % GALLERY_FIELDS,
        {
            "f": {"per_page": -1, "sort": "id", "direction": "ASC"},
            "gf": {"is_missing": "url"},
        },
    )
    return (data.get("findGalleries") or {}).get("galleries") or []


def find_scraped():
    """URL 이 있는 갤러리 = 이미 스크레이핑이 끝난 갤러리.

    태그/스튜디오만 보충하기 위한 대상이다. URL 을 이미 알고 있으므로
    검색 단계를 건너뛰고 갤러리 페이지 한 번만 받는다.
    """
    data = gql(
        """query($f: FindFilterType, $gf: GalleryFilterType) {
             findGalleries(filter: $f, gallery_filter: $gf) {
               galleries { %s }
             }
           }""" % GALLERY_FIELDS,
        {
            "f": {"per_page": -1, "sort": "id", "direction": "ASC"},
            "gf": {"url": {"value": "", "modifier": "NOT_NULL"}},
        },
    )
    return (data.get("findGalleries") or {}).get("galleries") or []


def scrape_url(url):
    """URL 로 직접 스크레이핑한다 (검색 없음)."""
    data = gql(
        """query($url: String!) {
             scrapeGalleryURL(url: $url) {
               title date urls
               studio { name }
               tags { name }
             }
           }""",
        {"url": url},
    )
    return data.get("scrapeGalleryURL")


def scrape(gid, scraper_id):
    data = gql(
        """query($src: ScraperSourceInput!, $in: ScrapeSingleGalleryInput!) {
             scrapeSingleGallery(source: $src, input: $in) {
               title date urls
               studio { name }
               tags { name }
             }
           }""",
        {"src": {"scraper_id": scraper_id}, "in": {"gallery_id": str(gid)}},
    )
    results = data.get("scrapeSingleGallery") or []
    return results[0] if results else None


def load_name_maps():
    """이름/별명 -> id 맵. 새로 만들지 않고 기존 것만 찾기 위해 사용한다.

    Stash 의 별명(aliases)을 반드시 함께 읽는다. 이 라이브러리의 태그는
    한글인데 exhentai 태그는 영어라 이름만으로는 겹치는 것이 0건이다.
    별명에 이미 'lolicon -> 로리', 'rape -> 강제' 같은 대응이 등록돼 있으므로
    그것을 쓰면 매핑표를 따로 만들 필요가 없다.

    이름과 별명이 충돌하면 이름을 우선한다.
    """
    data = gql(
        """{
             findTags(filter: {per_page: -1}) { tags { id name aliases } }
             findStudios(filter: {per_page: -1}) { studios { id name aliases } }
           }"""
    )

    def build(items):
        out = {}
        for it in items:
            for a in it.get("aliases") or []:
                if a and a.strip():
                    out[a.strip().lower()] = it["id"]
        for it in items:                       # 이름이 별명을 덮어쓴다
            out[it["name"].strip().lower()] = it["id"]
        return out

    tags = build((data.get("findTags") or {}).get("tags", []))
    studios = build((data.get("findStudios") or {}).get("studios", []))
    return tags, studios


# ── 처리 ──────────────────────────────────────────────

def label_of(gallery):
    if gallery.get("title"):
        return gallery["title"]
    files = gallery.get("files") or []
    return files[0]["basename"] if files else "gallery %s" % gallery["id"]


def merge_tags(gallery, scraped, update, tag_map, studio_map):
    """스크레이핑 결과의 태그/스튜디오를 update 에 채운다.

    이름이 로컬에 이미 있을 때만 연결한다(자동 생성 금지). 이름 비교는
    Stash 별명까지 포함한 맵으로 하므로 영어 태그가 한글 태그에 붙는다.
    """
    sname = (scraped.get("studio") or {}).get("name")
    if sname and not gallery.get("studio"):
        sid = studio_map.get(sname.strip().lower())
        if sid:
            update["studio_id"] = sid

    snames = [t["name"] for t in (scraped.get("tags") or []) if t.get("name")]
    if snames:
        existing = [t["id"] for t in (gallery.get("tags") or [])]
        matched = [tag_map[n.strip().lower()]
                   for n in snames if n.strip().lower() in tag_map]
        merged = list(dict.fromkeys(existing + matched))
        if merged != existing:
            update["tag_ids"] = merged

    store_raw(gallery, snames, sname, update)


def store_raw(gallery, tag_names, studio_name, update):
    """받은 원본을 custom_fields 에 남긴다.

    로컬 태그 어휘가 성겨서 exhentai 태그의 상당수는 대응이 없어 버려진다.
    원문을 남겨두면 나중에 별명을 추가했을 때 --remap 으로 네트워크 없이
    재적용할 수 있다. 남기지 않으면 별명 하나 추가할 때마다 전체를 다시
    긁어야 한다(707건 · 70분 · 인증 계정 부하).

    매칭 여부와 무관하게 받은 그대로 저장한다. 실패분만 남기면 별명이
    바뀔 때마다 기준이 흔들린다.

    값은 문자열/숫자만 허용되므로(배열·객체 거부) 콤마로 이어붙인다.
    """
    raw = {"eh_tags": ", ".join(tag_names),
           "eh_studio": (studio_name or "").strip()}
    raw = {k: v for k, v in raw.items() if v}
    if not raw:
        return

    current = gallery.get("custom_fields") or {}
    if all(current.get(k) == v for k, v in raw.items()):
        return      # 내용이 같으면 쓰지 않는다. 불필요한 galleryUpdate 는
                    # sceneMacros 의 Gallery.Update.Post 훅을 깨운다.

    raw["eh_scraped"] = time.strftime("%Y-%m-%d")
    update["custom_fields"] = {"partial": raw}


def process_tags(gallery, tag_map, studio_map):
    """이미 URL 이 있는 갤러리에 태그/스튜디오만 보충한다.

    제목·날짜·URL 은 건드리지 않는다. 별명을 읽지 않던 시절에 스크레이핑돼
    태그가 하나도 붙지 않은 갤러리를 메우기 위한 경로다.
    """
    urls = gallery.get("urls") or []
    if not urls:
        return "nothing"

    label = label_of(gallery)
    try:
        scraped = scrape_url(urls[0])
    except RuntimeError as exc:
        log("연결 실패 - 나중에 다시 (%s): %s" % (exc, label), "e")
        return "failed"
    if not scraped:
        log("건너뜀 (스크레이핑 실패): %s" % label, "w")
        return "no_match"

    update = {"id": str(gallery["id"])}
    merge_tags(gallery, scraped, update, tag_map, studio_map)
    if len(update) == 1:
        return "nothing"

    gql(
        "mutation($in: GalleryUpdateInput!) { galleryUpdate(input: $in) { id } }",
        {"in": update},
    )
    log("반영 (%s): %s"
        % (", ".join(k for k in update if k != "id"), label))
    return "updated"


def process(gallery, scraper_id, tag_map, studio_map, url=None):
    """갤러리 한 건 처리. 상태 문자열을 반환한다. url 이 있으면 검색 없이 그 주소로."""
    gid = gallery["id"]
    label = label_of(gallery)

    try:
        scraped = scrape_url(url) if url else scrape(gid, scraper_id)
    except RuntimeError as exc:
        # 스크레이퍼가 사이트에 못 닿으면 GraphQL 오류로 온다 — 「후보 없음」이 아니다
        log("연결 실패 - 나중에 다시 (%s): %s" % (exc, label), "e")
        return "failed"
    # 스크레이퍼가 빈 결과를 주면 GraphQL 은 전 필드가 null 인 객체를 돌려준다.
    # 그대로 두면 '변경없음'으로 집계되어 실패가 성공처럼 보인다.
    if scraped and not any(scraped.get(k) for k in ("title", "date", "urls")):
        scraped = None
    if not scraped:
        log("건너뜀 (일치 후보 없음): %s" % label, "w")
        return "no_match"

    update = {"id": str(gid)}
    if scraped.get("title") and not gallery.get("title"):
        update["title"] = scraped["title"]
    if scraped.get("date") and not gallery.get("date"):
        update["date"] = scraped["date"]
    if scraped.get("urls") and not (gallery.get("urls") or []):
        update["urls"] = scraped["urls"]

    merge_tags(gallery, scraped, update, tag_map, studio_map)

    if len(update) == 1:
        log("채울 빈 필드 없음: %s" % label)
        return "nothing"

    gql(
        "mutation($in: GalleryUpdateInput!) { galleryUpdate(input: $in) { id } }",
        {"in": update},
    )
    fields = ", ".join(k for k in update if k != "id")
    log("반영 (%s): %s" % (fields, scraped.get("title") or label))
    return "updated"


# ── 모드별 진입점 ─────────────────────────────────────

def run_hook(ctx, cfg):
    """스캔이 부르는 훅. 스크랩은 작업 큐에 넣고 바로 끝낸다.

    Stash 는 훅이 끝날 때까지 스캔을 멈추고 기다린다(pkg/plugin/plugins.go
    executePostHooks 의 waitForTask). 여기서 검색까지 하면 갤러리마다 스캔이
    몇 초씩 선다. 작업 큐는 한 번에 하나씩 돌므로 스캔이 끝난 뒤 차례로 돈다.
    """
    gid = ctx.get("id")
    if not gid:
        return {"output": "no gallery id"}
    if not cfg.get("autoScrapeOnCreate"):
        return {"output": "disabled"}

    gql(
        """mutation($id: ID!, $d: String, $a: Map) {
             runPluginTask(plugin_id: $id, description: $d, args_map: $a)
           }""",
        {"id": PLUGIN_ID, "d": "Auto-scrape gallery %s" % gid,
         "a": {"mode": "gallery", "gallery_id": str(gid)}},
    )
    return {"output": "queued"}


def run_gallery(args, cfg):
    """훅이 작업 큐에 넣은 갤러리 한 건을 검색해 스크랩한다."""
    gid = args.get("gallery_id")
    gallery = get_gallery(gid)
    if not gallery:
        return {"output": "gallery not found"}

    tag_map, studio_map = load_name_maps()
    scraper_id = (cfg.get("autoScrapeScraper") or "").strip() or DEFAULT_SCRAPER
    return {"output": process(gallery, scraper_id, tag_map, studio_map)}


def run_url(args):
    """주소를 아는 갤러리 하나를 그 주소로 스크랩한다 (토글과 무관 — 부른 쪽이 정한 일)."""
    gallery = get_gallery(args.get("gallery_id"))
    if not gallery:
        return {"output": "gallery not found"}
    tag_map, studio_map = load_name_maps()
    return {"output": process(gallery, None, tag_map, studio_map, url=args.get("url"))}


def arg_limit():
    """--limit N 옵션. 지정하지 않으면 0(제한 없음)."""
    argv = sys.argv[1:]
    if "--limit" in argv:
        i = argv.index("--limit")
        if i + 1 < len(argv):
            try:
                return int(argv[i + 1])
            except ValueError:
                pass
    return 0


def run_bulk(cfg):
    scraper_id = (cfg.get("autoScrapeScraper") or "").strip() or DEFAULT_SCRAPER
    try:
        delay = float(cfg.get("autoScrapeDelay") or DEFAULT_DELAY)
    except (TypeError, ValueError):
        delay = DEFAULT_DELAY

    galleries = find_unscraped()
    limit = arg_limit()
    if limit > 0:
        galleries = galleries[:limit]
        log("--limit %d 적용" % limit, "w")
    total = len(galleries)
    if not total:
        log("URL이 없는 갤러리가 없습니다 - 할 일 없음")
        return {"output": "nothing to do"}

    log("대상 %d건 · 스크레이퍼 '%s' · 요청 간격 %.1f초" % (total, scraper_id, delay))
    tag_map, studio_map = load_name_maps()

    counts = {"updated": 0, "no_match": 0, "failed": 0, "nothing": 0, "error": 0}
    for i, gallery in enumerate(galleries):
        try:
            counts[process(gallery, scraper_id, tag_map, studio_map)] += 1
        except Exception as exc:
            counts["error"] += 1
            log("오류 (%s): %s: %s" % (label_of(gallery), type(exc).__name__, exc), "e")
        progress((i + 1) / float(total))
        if i + 1 < total and delay > 0:
            time.sleep(delay)

    log("완료 - 반영 %d · 후보없음 %d · 연결실패 %d · 변경없음 %d · 오류 %d"
        % (counts["updated"], counts["no_match"], counts["failed"], counts["nothing"], counts["error"]))
    return {"output": counts}


def run_retag(cfg, missing_only=False):
    """URL 이 있는 갤러리를 돌며 태그/스튜디오만 채운다.

    missing_only 면 원문 칸(eh_tags)이 빈 것만 — 연결 실패로 못 받은 것을 다시 받는 길.
    """
    try:
        delay = float(cfg.get("autoScrapeDelay") or DEFAULT_DELAY)
    except (TypeError, ValueError):
        delay = DEFAULT_DELAY

    galleries = find_scraped()
    if missing_only:
        galleries = [g for g in galleries if not (g.get("custom_fields") or {}).get("eh_tags")]
    limit = arg_limit()
    if limit > 0:
        galleries = galleries[:limit]
        log("--limit %d 적용" % limit, "w")
    total = len(galleries)
    if not total:
        log("URL 이 있는 갤러리가 없습니다 - 할 일 없음")
        return {"output": "nothing to do"}

    log("재태깅 대상 %d건 · 요청 간격 %.1f초" % (total, delay))
    tag_map, studio_map = load_name_maps()

    counts = {"updated": 0, "no_match": 0, "failed": 0, "nothing": 0, "error": 0}
    for i, gallery in enumerate(galleries):
        try:
            counts[process_tags(gallery, tag_map, studio_map)] += 1
        except Exception as exc:
            counts["error"] += 1
            log("오류 (%s): %s: %s" % (label_of(gallery), type(exc).__name__, exc), "e")
        progress((i + 1) / float(total))
        if i + 1 < total and delay > 0:
            time.sleep(delay)

    log("재태깅 완료 - 반영 %d · 실패 %d · 연결실패 %d · 변경없음 %d · 오류 %d"
        % (counts["updated"], counts["no_match"], counts["failed"], counts["nothing"], counts["error"]))
    return {"output": counts}


def remap_one(gallery, tag_map, studio_map):
    """저장해둔 원본 태그를 현재 별명 맵으로 다시 매칭한다."""
    cf = gallery.get("custom_fields") or {}
    raw = cf.get("eh_tags")
    if not raw:
        return "skipped"

    names = [n.strip() for n in str(raw).split(",") if n.strip()]
    existing = [t["id"] for t in (gallery.get("tags") or [])]
    matched = [tag_map[n.lower()] for n in names if n.lower() in tag_map]
    # 추가만 한다. 수동으로 붙인 태그를 지우지 않기 위해서다.
    merged = list(dict.fromkeys(existing + matched))

    update = {"id": str(gallery["id"])}
    if merged != existing:
        update["tag_ids"] = merged

    sname = cf.get("eh_studio")
    if sname and not gallery.get("studio"):
        sid = studio_map.get(str(sname).strip().lower())
        if sid:
            update["studio_id"] = sid

    if len(update) == 1:
        return "nothing"

    gql(
        "mutation($in: GalleryUpdateInput!) { galleryUpdate(input: $in) { id } }",
        {"in": update},
    )
    log("재적용 (%s): %s"
        % (", ".join(k for k in update if k != "id"), label_of(gallery)))
    return "updated"


def run_remap(cfg):
    """저장된 원본 태그를 현재 별명 맵으로 다시 적용한다.

    네트워크를 전혀 타지 않는다. 별명을 추가한 뒤 이것만 돌리면 exhentai 를
    다시 긁지 않고도 새 별명이 반영된다.
    """
    galleries = find_scraped()
    limit = arg_limit()
    if limit > 0:
        galleries = galleries[:limit]
        log("--limit %d 적용" % limit, "w")
    total = len(galleries)
    if not total:
        log("대상 갤러리가 없습니다 - 할 일 없음")
        return {"output": "nothing to do"}

    log("재적용 대상 %d건 (네트워크 접속 없음)" % total)
    tag_map, studio_map = load_name_maps()

    counts = {"updated": 0, "skipped": 0, "nothing": 0, "error": 0}
    for i, gallery in enumerate(galleries):
        try:
            counts[remap_one(gallery, tag_map, studio_map)] += 1
        except Exception as exc:
            counts["error"] += 1
            log("오류 (%s): %s: %s" % (label_of(gallery), type(exc).__name__, exc), "e")
        progress((i + 1) / float(total))

    log("재적용 완료 - 반영 %d · 원본없음 %d · 변경없음 %d · 오류 %d"
        % (counts["updated"], counts["skipped"], counts["nothing"], counts["error"]))
    return {"output": counts}


def run_tagstats(cfg):
    """저장된 원본 태그를 전수 집계해 대응 없는 태그를 빈도순으로 보고한다.

    어떤 별명을 추가하면 몇 건을 회수할 수 있는지 근거를 준다.
    """
    galleries = find_scraped()
    tag_map, _ = load_name_maps()

    unmapped = {}
    stored = 0
    for g in galleries:
        raw = (g.get("custom_fields") or {}).get("eh_tags")
        if not raw:
            continue
        stored += 1
        # 한 갤러리 안의 중복은 1 로 센다 - '몇 건을 회수하는가'가 알고 싶은 값이다
        for n in {x.strip() for x in str(raw).split(",") if x.strip()}:
            if n.lower() not in tag_map:
                unmapped[n] = unmapped.get(n, 0) + 1

    log("원본 보관 %d건 / 대상 %d건 · 대응 없는 태그 %d종"
        % (stored, len(galleries), len(unmapped)))
    for n, k in sorted(unmapped.items(), key=lambda x: (-x[1], x[0]))[:40]:
        log("  %4d건  %s" % (k, n))
    return {"output": {"stored": stored, "unmapped": len(unmapped)}}


def main():
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    setup(payload.get("server_connection") or {})

    cfg = get_settings()
    args = payload.get("args") or {}

    if "--remap" in sys.argv[1:] or args.get("mode") == "remap":
        result = run_remap(cfg)
    elif "--tagstats" in sys.argv[1:] or args.get("mode") == "tagstats":
        result = run_tagstats(cfg)
    elif "--retag-missing" in sys.argv[1:] or args.get("mode") == "retag-missing":
        result = run_retag(cfg, missing_only=True)
    elif args.get("mode") == "gallery":
        result = run_gallery(args, cfg)
    elif args.get("mode") == "url":
        result = run_url(args)
    elif "--retag" in sys.argv[1:] or args.get("mode") == "retag":
        result = run_retag(cfg)
    elif "--bulk" in sys.argv[1:] or args.get("mode") == "bulk":
        result = run_bulk(cfg)
    else:
        result = run_hook(args.get("hookContext") or {}, cfg)

    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log("치명적 오류: %s: %s" % (type(exc).__name__, exc), "e")
        print(json.dumps({"error": str(exc)}))

// 스태쉬mcp — 지금 보는 것을 메이드 프로그램(127.0.0.1:8766)에 알린다. Stash 서버는 고치지 않는다 (VoiceClaude spec 12 R1)
// 보는 것이 바뀌면 바로, 그대로면 HEARTBEAT 마다 다시 — 프로그램은 알림이 끊기면 「지금 보는 것」을 싣지 않는다 (R9)
(function () {
  "use strict";
  var URL_NOW = "http://127.0.0.1:8766/stash/now";
  var URL_CMD = "http://127.0.0.1:8766/stash/cmd";   // 메이드가 맡긴 화면 명령 (VoiceClaude spec 12 R29) — 보이는 창만 가져간다
  var TICK = 1000, HEARTBEAT = 5000;
  var last = "", lastAt = 0, failUntil = 0;

  // 갤러리 라이트박스의 「3 / 20」 — 만화 뷰어 세로 모드는 자기 표시(.kmv-scroll-indicator)를 덧붙인다
  function lightboxPage() {
    var box = document.querySelector(".Lightbox .Lightbox-header-indicator");
    if (!box) return null;
    var el = box.querySelector(".kmv-scroll-indicator") || box;
    var m = (el.textContent || "").match(/(\d+)\s*\/\s*(\d+)/);
    return m ? { page: +m[1], total: +m[2] } : null;
  }

  function now() {
    var p = location.pathname, m;
    var d = { visible: document.visibilityState === "visible" };
    if ((m = p.match(/^\/scenes\/(\d+)/))) {
      var v = document.querySelector("video");
      d.kind = "scene"; d.id = m[1];
      if (v) { d.pos = Math.round(v.currentTime * 10) / 10; d.paused = v.paused; }
    } else if ((m = p.match(/^\/galleries\/(\d+)/))) {
      d.kind = "gallery"; d.id = m[1];
      var pg = lightboxPage();
      if (pg) { d.page = pg.page; d.total = pg.total; }
    } else if ((m = p.match(/^\/images\/(\d+)/))) {
      d.kind = "image"; d.id = m[1];
    } else if (p.indexOf("/plugins/web-recommend") === 0) {
      d.kind = "web";
    } else {
      d.kind = "other"; d.page_kind = p.split("/")[1] || "home";
    }
    return d;
  }

  // ---- 화면 명령 실행 — 메이드가 시킨 것만 온다(프로그램이 거른다)
  function go(path) {   // 페이지를 새로 읽지 않고 Stash 화면 안에서 옮긴다 — 라우터가 popstate 로 주소를 다시 읽는다
    history.pushState({}, "", path);
    window.dispatchEvent(new PopStateEvent("popstate", { state: {} }));
  }

  function press(by) {  // 라이트박스는 document 의 ← → 키로 쪽을 넘긴다 — 상태가 바뀔 틈을 두고 한 번씩
    var n = Math.min(Math.abs(Math.round(by)), 300), key = by > 0 ? "ArrowRight" : "ArrowLeft";
    for (var i = 0; i < n; i++) {
      setTimeout(function () { document.dispatchEvent(new KeyboardEvent("keydown", { key: key, bubbles: true })); }, i * 80);
    }
  }

  function run(c) {
    var v = document.querySelector("video"), pg = lightboxPage();
    if (c.do === "go") go(c.path);
    else if (c.do === "play" && v) v.play().catch(function () {});   // 브라우저가 소리 재생을 막아도 조용히
    else if (c.do === "pause" && v) v.pause();
    else if (c.do === "seek" && v) v.currentTime = c.to;
    else if (c.do === "skip" && v) v.currentTime = Math.max(0, v.currentTime + c.by);
    else if (c.do === "page" && pg) press(c.to - pg.page);
    else if (c.do === "flip" && pg) press(c.by);
    last = "";            // 바뀐 화면을 바로 알린다
  }

  function poll() {
    fetch(URL_CMD)
      .then(function (r) { return r.status === 200 ? r.json() : null; })
      .then(function (c) {
        if (c) { try { run(c); } catch (e) { console.warn("[스태쉬mcp] 명령 실패", c, e); } }   // 명령 하나가 틀려도 알림은 이어 간다
      }, function () { failUntil = Date.now() + 30000; });
  }

  function send(d) {
    fetch(URL_NOW, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) })
      .catch(function () { failUntil = Date.now() + 30000; });   // 프로그램이 꺼져 있으면 잠깐 쉰다 — 콘솔 오류가 쌓이지 않게
  }

  setInterval(function () {
    var d = now();
    var key = JSON.stringify([d.kind, d.id, d.page, d.paused, d.visible, d.page_kind]);   // 재생 위치는 바뀜으로 치지 않는다
    var t = Date.now();
    if (t < failUntil && key === last) return;
    if (d.visible && t >= failUntil) poll();
    if (key !== last || t - lastAt >= HEARTBEAT) {
      last = key; lastAt = t;
      send(d);
    }
  }, TICK);
  document.addEventListener("visibilitychange", function () { last = ""; });
})();

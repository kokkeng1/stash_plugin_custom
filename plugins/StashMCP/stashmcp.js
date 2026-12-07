// 스태쉬mcp — 지금 보는 것을 메이드 프로그램(127.0.0.1:8766)에 알린다. Stash 서버는 고치지 않는다 (VoiceClaude spec 12 R1)
// 보는 것이 바뀌면 바로, 그대로면 HEARTBEAT 마다 다시 — 프로그램은 알림이 끊기면 「지금 보는 것」을 싣지 않는다 (R9)
(function () {
  "use strict";
  var URL_NOW = "http://127.0.0.1:8766/stash/now";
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

  function send(d) {
    fetch(URL_NOW, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) })
      .catch(function () { failUntil = Date.now() + 30000; });   // 프로그램이 꺼져 있으면 잠깐 쉰다 — 콘솔 오류가 쌓이지 않게
  }

  setInterval(function () {
    var d = now();
    var key = JSON.stringify([d.kind, d.id, d.page, d.paused, d.visible, d.page_kind]);   // 재생 위치는 바뀜으로 치지 않는다
    var t = Date.now();
    if (t < failUntil && key === last) return;
    if (key !== last || t - lastAt >= HEARTBEAT) {
      last = key; lastAt = t;
      send(d);
    }
  }, TICK);
  document.addEventListener("visibilitychange", function () { last = ""; });
})();

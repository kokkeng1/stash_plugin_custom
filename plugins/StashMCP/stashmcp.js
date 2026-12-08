// 스태쉬mcp — 지금 보는 것을 메이드 프로그램(127.0.0.1:8766)에 알린다. Stash 서버는 고치지 않는다 (VoiceClaude spec 12 R1)
// 보는 것이 바뀌면 바로, 그대로면 HEARTBEAT 마다 다시 — 프로그램은 알림이 끊기면 「지금 보는 것」을 싣지 않는다 (R9)
// 하트비트는 보이는 탭만 — 숨은 탭은 바뀔 때만 보낸다. 프로그램은 마지막 알림 하나만 쥐어 숨은 탭 하트비트가 보는 탭을 덮었다 (R16)
// 같은 갤러리 안에서 쪽이 바뀌면 까닭 「page」 로 보낸다 — 프로그램이 쪽 넘김 이벤트로 받는다 (R17)
(function () {
  "use strict";
  var URL_NOW = "http://127.0.0.1:8766/stash/now";
  var URL_CMD = "http://127.0.0.1:8766/stash/cmd";   // 메이드가 맡긴 화면 명령 (VoiceClaude spec 12 R29) — 보이는 창만 가져간다
  var TICK = 1000, HEARTBEAT = 5000;
  var last = "", lastAt = 0, failUntil = 0, why = "first";
  var cmdUntil = 0;     // 메이드 명령으로 화면이 움직이는 동안(+1.5초) — 그 쪽 바뀜은 주인님 넘김(「page」)이 아니다
  var shown = null;     // 이 탭이 마지막으로 보낸 [갤러리, 쪽] — 라이트박스가 닫히면 null 이라 다시 열 때는 넘김이 아니다

  // 콘솔 줄 — 앞 시각은 메이드 프로그램 app.log 「[스태시] 화면 알림 … 플러그인이 HH:MM:SS.mmm 에 보냄」과 같은 모양이라 맞춰 볼 수 있다
  function stamp(t) {
    var d = new Date(t), p = function (n, w) { return String(n).padStart(w || 2, "0"); };
    return p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds()) + "." + p(d.getMilliseconds(), 3);
  }
  function note() {
    console.info.apply(console, ["[스태쉬mcp] " + stamp(Date.now())].concat([].slice.call(arguments)));
  }

  // 갤러리 전체 기준 쪽. Stash 표시 「3 / 30」은 갤러리 화면 한 페이지(주소 p·perPage, 기본 40장) 묶음 안 번호라
  // (p-1)*perPage 를 더한다 — 전체 장 수는 몰라 total 을 안 보내고 프로그램이 갤러리 장 수를 쓴다.
  // 만화 뷰어 세로 모드의 자기 표시(.kmv-scroll-indicator)는 이미 전체 기준「n / 전체」
  function lightboxPage() {
    var box = document.querySelector(".Lightbox .Lightbox-header-indicator");
    if (!box) return null;
    var kmv = box.querySelector(".kmv-scroll-indicator");
    var el = kmv || box.querySelector("b");   // 앞 span 의 「Page 1 / 2」(묶음 수)를 잡지 않게 숫자 칸만
    var m = el && (el.textContent || "").match(/(\d+)\s*\/\s*(\d+)/);
    if (kmv) return m ? { page: +m[1], total: +m[2] } : null;
    var q = new URLSearchParams(location.search);
    var per = +q.get("perPage") || 40, p = +q.get("p") || 1;
    return { page: (p - 1) * per + (m ? +m[1] : 1) };   // 한 장뿐인 묶음은 Stash 가 숫자 칸을 안 그린다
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

  // 라이트박스는 document 의 ← → 키로 쪽을 넘긴다. 묶음을 불러오는 동안 Stash 가 키를 버리므로
  // 한 번 누를 때마다 쪽을 다시 읽어 남은 만큼만 — 끝 장(만화 뷰어는 안 넘어감)이나 범위 밖이면 4초 안 움직일 때 멈춘다.
  // 새 명령이 오면 하던 이동은 그만둔다 — 두 이동이 서로 반대로 누르지 않게
  var moving = 0;
  function goPage(target) {
    var pg = lightboxPage();
    if (!pg) return;
    var me = ++moving, left = Math.min(Math.abs(target - pg.page), 300) * 2 + 50, last = null, same = 0;
    (function step() {
      var pg = lightboxPage();
      if (me !== moving || !pg || pg.page === target) return;
      same = pg.page === last ? same + 1 : 0; last = pg.page;
      if (same > 50 || --left < 0) { console.warn("[스태쉬mcp] 쪽 이동 멈춤", target, pg.page); return; }
      cmdUntil = Date.now() + 1500;
      document.dispatchEvent(new KeyboardEvent("keydown", { key: pg.page < target ? "ArrowRight" : "ArrowLeft", bubbles: true }));
      setTimeout(step, 80);
    })();
  }

  function run(c) {
    var v = document.querySelector("video"), pg = lightboxPage();
    note("메이드 명령", JSON.stringify(c), pg ? "지금 " + pg.page + "쪽" : "");
    if (c.do === "go") go(c.path);
    else if (c.do === "play" && v) v.play().catch(function () {});   // 브라우저가 소리 재생을 막아도 조용히
    else if (c.do === "pause" && v) v.pause();
    else if (c.do === "seek" && v) v.currentTime = c.to;
    else if (c.do === "skip" && v) v.currentTime = Math.max(0, v.currentTime + c.by);
    else if (c.do === "page" && pg) goPage(Math.max(1, Math.round(c.to)));
    else if (c.do === "flip" && pg) goPage(Math.max(1, pg.page + Math.round(c.by)));
    last = ""; why = "command"; cmdUntil = Date.now() + 1500;   // 바뀐 화면을 바로 알린다
  }

  function poll() {
    fetch(URL_CMD)
      .then(function (r) { return r.status === 200 ? r.json() : null; })
      .then(function (c) {
        if (c) { try { run(c); } catch (e) { console.warn("[스태쉬mcp] 명령 실패", c, e); } }   // 명령 하나가 틀려도 알림은 이어 간다
      }, function () { fail("명령 가져오기"); });
  }

  // 프로그램에 못 닿음 — 30초 쉰다(콘솔 오류가 쌓이지 않게). 쉬기 시작할 때 한 번만 남긴다
  function fail(what) {
    if (Date.now() >= failUntil) note(what + " 실패 — 30초 쉼 (프로그램 꺼짐?)");
    failUntil = Date.now() + 30000;
  }

  function send(d, keepalive) {
    fetch(URL_NOW, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d), keepalive: !!keepalive })
      .then(function (r) { if (!r.ok) note("보내기 거절", r.status, d.why); },   // 프로그램이 모양을 거부함(400)·막음(403)
            function () { fail("보내기"); });
  }

  setInterval(function () {
    var d = now();
    var key = JSON.stringify([d.kind, d.id, d.page, d.paused, d.visible, d.page_kind]);   // 재생 위치는 바뀜으로 치지 않는다
    var t = Date.now();
    if (t < failUntil && key === last) return;
    if (d.visible && t >= failUntil) poll();
    if (key !== last || (d.visible && t - lastAt >= HEARTBEAT)) {
      var flip = key !== last && t >= cmdUntil && d.visible && d.kind === "gallery" && d.page && shown && shown[0] === d.id && shown[1] !== d.page;
      shown = d.kind === "gallery" && d.page ? [d.id, d.page] : null;
      d.at = t; d.why = flip ? "page" : key !== last ? why : "heartbeat";
      if (key !== last) note("보냄", d.why, d.kind, d.id || d.page_kind || "", d.page ? d.page + "쪽" : "", d.visible ? "" : "(안 보임)");
      last = key; lastAt = t; why = "change";
      send(d);
    }
  }, TICK);
  document.addEventListener("visibilitychange", function () { last = ""; why = "visibility"; });
  // 탭·창을 닫을 때 — 안 보임을 바로 알린다(keepalive 라 닫힌 뒤에도 간다). 못 가도 프로그램은 알림이 끊긴 것으로 안다
  window.addEventListener("pagehide", function () {
    var d = now();
    d.visible = false; d.at = Date.now(); d.why = "pagehide";
    note("보냄 pagehide");
    send(d, true);
  });
})();

(function () {
  "use strict";

  // ── Constants ─────────────────────────────────────────────────────────────

  const PLUGIN_ID = "kokkengMangaViewer";

  // ── State ─────────────────────────────────────────────────────────────────

  let pluginConfig = null;

  // ── Config ────────────────────────────────────────────────────────────────

  async function loadConfig() {
    if (pluginConfig !== null) return pluginConfig;
    try {
      const res = await fetch("/graphql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: "{ configuration { plugins } }" }),
      });
      const data = await res.json();
      pluginConfig =
        (data &&
          data.data &&
          data.data.configuration &&
          data.data.configuration.plugins &&
          data.data.configuration.plugins[PLUGIN_ID]) ||
        {};
    } catch (e) {
      pluginConfig = null; // 다음에 다시 읽는다 — saveConfig 는 이걸 보고 저장을 그만둔다
      return {};
    }
    return pluginConfig;
  }

  async function saveConfig(updates) {
    // configurePlugin 은 통째로 바꾼다 — 다른 곳에서 바꾼 값을 지우지 않게 저장 직전에 새로 읽는다 (R12)
    pluginConfig = null;
    const cfg = await loadConfig();
    if (pluginConfig === null) {
      // 못 읽은 채 통째로 쓰면 다른 설정이 다 지워진다
      console.error("[kmv] 설정을 못 읽어 저장하지 않음");
      return cfg;
    }
    const newCfg = Object.assign({}, cfg, updates);
    try {
      await fetch("/graphql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query:
            "mutation ($id: ID!, $input: Map!) { configurePlugin(plugin_id: $id, input: $input) }",
          variables: { id: PLUGIN_ID, input: newCfg },
        }),
      });
      pluginConfig = newCfg;
    } catch (e) {
      console.error("[kmv] saveConfig 오류:", e);
    }
    return pluginConfig;
  }

  // ── CSS ───────────────────────────────────────────────────────────────────

  const CSS_SIMPLE_LIGHTBOX = `
.Lightbox-header,
.Lightbox-footer {
  z-index: 9999;
  position: absolute;
  width: 100%;
  opacity: 0;
  pointer-events: none;
  background-color: #0008;
  transition: opacity 0.15s ease;
}
/* 아래 막대(별점·O·제목)는 위 막대 바로 밑 둘째 줄로 (R10).
   위 막대 안에서 펼치는 챕터 메뉴, 그 밑으로 뜨는 옵션 창이 둘째 줄에 덮이지 않게 z-index 를 올린다 */
.Lightbox-footer { top: 4rem; }
.Lightbox-header { z-index: 10000; }
.Lightbox .popover { z-index: 10001; }
/* 넘김 화살표는 마우스가 그 칸(좌 1/3·우 1/3)에 있을 때만 또렷하게, 아니면 투명 (R9).
   Stash 기본은 흰색 40% 라 밝은 그림 위에서 안 보여 진하게·그림자를 주고, 칸 표시 막(z-index 5) 위로 올린다 */
.Lightbox-navbutton {
  position: relative;
  opacity: 0;
  transition: opacity 0.15s ease;
}
.Lightbox-navbutton .fa-icon { opacity: 1; filter: drop-shadow(0 0 3px #000); }
.Lightbox-navbutton:hover,
.Lightbox-display:has(> .kmv-zones[data-zone="prev"]) > .Lightbox-navbutton:first-of-type,
.Lightbox-display:has(> .kmv-zones[data-zone="next"]) > .Lightbox-navbutton:last-of-type,
.kmv-ui-top .Lightbox-header,
.kmv-ui-top .Lightbox-footer { opacity: 1; pointer-events: auto; }
`;

  const CSS_DARK_BACKGROUND = `
.Lightbox { background-color: rgba(20, 20, 20, 0.99) !important; }
`;

  const CSS_GALLERY_FILL_THUMBNAIL = `
.gallery-card-cover {
  overflow: hidden;
}
.gallery-card-image {
  width: 100% !important;
  height: auto !important;
  aspect-ratio: var(--kmv-thumb-ratio, 4 / 5) !important;
  object-fit: cover !important;
  object-position: top center;
}
`;

  const CSS_LB_SCROLL = `
.kmv-lb-scroll {
  position: absolute;
  top: 0; left: 0; right: 0; bottom: 0;
  overflow-y: auto;
  overflow-x: hidden;
  z-index: 100;
  background: transparent;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}
.kmv-lb-scroll-row {
  width: 100%;
  min-height: 50vh;
  flex-shrink: 0;
  display: flex;
  justify-content: center;
  align-items: flex-start;
  background: #000;
  line-height: 0;
}
.kmv-lb-scroll-row img {
  height: auto;
  display: block;
}
.kmv-lb-scroll-end {
  padding: 16px;
  color: #555;
  font-size: 0.82em;
  flex-shrink: 0;
}
.kmv-lb-scroll-active .Lightbox-navbutton {
  display: none !important;
}
.kmv-lb-scroll-active .Lightbox-carousel {
  display: none;
}
.kmv-lb-scroll-active .Lightbox-header-indicator > b:not(.kmv-scroll-indicator) {
  display: none;
}
.kmv-lb-scroll-active .Lightbox-header,
.kmv-lb-scroll-active .Lightbox-footer {
  z-index: 101;
}
`;

  function injectStyle(id, css) {
    if (document.getElementById(id)) return;
    const el = document.createElement("style");
    el.id = id;
    el.textContent = css;
    document.head.appendChild(el);
  }

  function removeStyle(id) {
    const el = document.getElementById(id);
    if (el) el.remove();
  }

  async function applyConfig() {
    const cfg = await loadConfig();
    if (cfg.simpleLightbox) {
      injectStyle("kmv-simple-lightbox", CSS_SIMPLE_LIGHTBOX);
    } else {
      removeStyle("kmv-simple-lightbox");
    }
    if (cfg.darkBackground) {
      injectStyle("kmv-dark-background", CSS_DARK_BACKGROUND);
    } else {
      removeStyle("kmv-dark-background");
    }
    if (cfg.galleryFillThumbnail) {
      // 비율 설정 (R13) — 비었거나 CSS 가 못 읽는 값이면 4 / 5
      var ratio = String(cfg.galleryThumbnailRatio || "").trim();
      if (ratio && CSS.supports("aspect-ratio", ratio)) {
        document.documentElement.style.setProperty("--kmv-thumb-ratio", ratio);
      } else {
        document.documentElement.style.removeProperty("--kmv-thumb-ratio");
      }
      injectStyle("kmv-gallery-fill-thumbnail", CSS_GALLERY_FILL_THUMBNAIL);
    } else {
      removeStyle("kmv-gallery-fill-thumbnail");
    }
  }

  // ── Settings UI ───────────────────────────────────────────────────────────

  function setupGalleryRatioVisibility() {
    const toggleId = `plugin-${PLUGIN_ID}-galleryFillThumbnail`;
    const ratioId = `plugin-${PLUGIN_ID}-galleryThumbnailRatio`;
    let checkbox = null;

    function updateVisibility() {
      const ratioEl = document.getElementById(ratioId);
      if (ratioEl && checkbox) {
        ratioEl.style.display = checkbox.checked ? "" : "none";
      }
    }

    const observer = new MutationObserver(() => {
      const ratioEl = document.getElementById(ratioId);
      if (!ratioEl) return;
      const newCheckbox = document.getElementById(toggleId);
      if (newCheckbox && newCheckbox !== checkbox) {
        if (checkbox) checkbox.removeEventListener("change", updateVisibility);
        checkbox = newCheckbox;
        checkbox.addEventListener("change", updateVisibility);
        updateVisibility();
      }
    });

    observer.observe(document.body, { childList: true, subtree: true });
  }

  // 스크롤 모드 이미지 너비 CSS 동적 적용
  // maxPx === 0 → width: 100% (화면 가득), maxPx > 0 → max-width: Xpx (중앙 정렬)
  function applyScrollImgWidth(maxPx) {
    var val = parseInt(maxPx, 10) || 0;
    var css = val > 0
      ? ".kmv-lb-scroll-row img { max-width: " + val + "px; width: 100%; height: auto; display: block; }"
      : ".kmv-lb-scroll-row img { width: 100%; height: auto; display: block; }";
    var el = document.getElementById("kmv-lb-scroll-img-width");
    if (!el) {
      el = document.createElement("style");
      el.id = "kmv-lb-scroll-img-width";
      document.head.appendChild(el);
    }
    el.textContent = css;
  }

  // ── Lightbox Scroll Mode ───────────────────────────────────────────────────

  var SCROLL_ID = "kmv-lb-scroll";
  var syncingKey = false; // 맞추기(moveStashTo)가 보내는 좌우 키 — 세로 모드 키 가로채기에서 뺀다

  function idFromSrc(src) {
    var m = src && src.match(/\/image\/(\d+)\//);
    return m ? m[1] : null;
  }

  // Stash 가 지금 가리키는 장 = 아래 막대의 그림 링크 (R17).
  // 캐러셀의 첫 img 는 지금 장의 앞 장이라(앞·지금·다음 셋을 그린다) 쓰지 않는다
  function stashCurrentId(lb) {
    var a = lb.querySelector(".Lightbox-footer .image-link");
    var m = a && (a.getAttribute("href") || "").match(/\/images\/(\d+)/);
    return m ? m[1] : null;
  }

  // 스크롤 컨테이너에서 가장 많이 보이는 row
  // getBoundingClientRect 사용 → CSS transform/scale 환경에서도 정확한 화면 좌표 기준
  function getScrollCurrentRow(scrollEl) {
    var rows = scrollEl.querySelectorAll(".kmv-lb-scroll-row");
    var cRect = scrollEl.getBoundingClientRect();
    var best = null;
    var bestArea = 0;
    var prev = scrollEl.kmvCurRow, prevArea = 0;
    rows.forEach(function (row) {
      var rRect = row.getBoundingClientRect();
      var visible = Math.max(0, Math.min(rRect.bottom, cRect.bottom) - Math.max(rRect.top, cRect.top));
      if (row === prev) prevArea = visible;
      if (visible > bestArea) {
        bestArea = visible;
        best = row;
      }
    });
    // 두 장이 반반 걸치면 몇 px 차이로 번호가 왔다 갔다 한다 — 새 장이 화면 높이의 10% 넘게 더 보일 때만 바꾼다 (R40)
    if (prev && prevArea > 0 && bestArea - prevArea < cRect.height * 0.1) best = prev;
    if (scrollEl.scrollTop + scrollEl.clientHeight >= scrollEl.scrollHeight - 1 && rows.length) best = rows[rows.length - 1];   // 바닥이면 짧은 마지막 장도 잡는다
    scrollEl.kmvCurRow = best;
    return best;
  }

  function getScrollCurrentImageId(scrollEl) {
    var row = getScrollCurrentRow(scrollEl);
    var img = row && row.querySelector("img");
    return img ? idFromSrc(img.src) : null;
  }

  // 갤러리 전체 장 id 를 경로순으로 (세로 모드·쪽 표시가 함께 쓴다). 실패하면 다음에 다시 받는다
  var idsCache = {};
  function galleryIds(gid) {
    if (!idsCache[gid]) {
      idsCache[gid] = fetch("/graphql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query:
            "{ findImages(" +
            '  image_filter: { galleries: { value: ["' + gid + '"], modifier: INCLUDES } }' +
            '  filter: { per_page: -1, sort: "path", direction: ASC }' +
            ") { images { id } } }",
        }),
      }).then(function (res) { return res.json(); }).then(function (data) {
        return data.data.findImages.images.map(function (img) { return img.id; });
      });
      idsCache[gid].catch(function () { delete idsCache[gid]; });
    }
    return idsCache[gid];
  }

  // .Lightbox-display 가 나타날 때까지 기다린다. 갤러리 정보가 늦게 와도 켜지게 시간 제한은 두지 않는다 (R17)
  function waitForDisplay(lb) {
    return new Promise(function (resolve) {
      var el = lb.querySelector(".Lightbox-display");
      if (el) { resolve(el); return; }
      var obs = new MutationObserver(function () {
        var el = lb.querySelector(".Lightbox-display");
        if (el) { obs.disconnect(); resolve(el); }
      });
      obs.observe(lb, { childList: true, subtree: true });
    });
  }

  function waitUntil(test, ms) {
    return new Promise(function (resolve) {
      var end = Date.now() + ms;
      (function tick() {
        if (test()) resolve(true);
        else if (Date.now() > end) resolve(false);
        else setTimeout(tick, 16);
      })();
    });
  }

  // Stash 의 지금 장을 targetId 로 옮긴다 (R18) — 아래 막대 별점·정보와 끌 때 돌아갈 장이 보던 장이 되게.
  // 같은 묶음(40장)이면 썸네일 클릭, 아니면 묶음 끝 장에서 좌우 키로 옆 묶음을 부른다
  async function moveStashTo(lb, targetId, order) {
    var stuck = 0, canJump = true;
    for (var guard = 0; guard < order.length + 5; guard++) {
      if (!lb.isConnected) return;
      var cur = stashCurrentId(lb);
      if (!cur) {
        // 묶음을 불러오는 중
        if (!(await waitUntil(function () { return !lb.isConnected || stashCurrentId(lb); }, 5000))) return;
        continue;
      }
      if (cur === targetId) return;
      var navs = Array.prototype.slice.call(lb.querySelectorAll(".Lightbox-nav-image"));
      // 썸네일 요소가 곧 img(움짤이면 video)다
      var navIds = navs.map(function (n) { return idFromSrc(n.src); });
      var forward = order.indexOf(targetId) > order.indexOf(cur);
      var k = navIds.indexOf(targetId);
      if (k < 0 && canJump) {
        if (await jumpToBundle(lb, targetId, order)) continue;
        canJump = false; // 못 건너뛰면 한 묶음씩
      }
      var edge = forward ? navs.length - 1 : 0;
      if (k < 0 && navs.length && navIds[edge] !== cur) k = edge;
      if (k >= 0) {
        navs[k].dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
      } else {
        syncingKey = true;
        document.dispatchEvent(new KeyboardEvent("keydown", { key: forward ? "ArrowRight" : "ArrowLeft", bubbles: true }));
        syncingKey = false;
      }
      if (await waitUntil(function () { return !lb.isConnected || stashCurrentId(lb) !== cur; }, 3000)) stuck = 0;
      else if (++stuck >= 3) return;
      // Stash 는 장이 바뀐 화면을 그린 뒤에야 키 처리기를 새 장 기준으로 바꿔 단다 — 곧바로 누르면 같은 장으로 또 간다
      await new Promise(function (r) { setTimeout(r, 50); });
    }
  }

  // Stash 뷰어 속성(pageCallback·page·pageSize) — 화면에 버튼이 없어 React 내부에서 꺼낸다 (R39).
  // 못 찾으면 null — 부르는 쪽은 한 묶음씩 가는 길로 돌아간다
  function stashPaging(lb) {
    var key = Object.keys(lb).find(function (k) { return k.indexOf("__reactFiber$") === 0; });
    // 요소에 붙은 쪽은 React 의 지난 벌일 수 있어 page·images 는 낡았을 수 있다 — pageCallback·pageSize 만 쓴다
    for (var f = key && lb[key]; f; f = f.return) {
      var pr = f.memoizedProps;
      if (pr && typeof pr.pageCallback === "function" && pr.pageSize) return pr;
    }
    return null;
  }

  // targetId 가 든 묶음을 바로 부른다. 묶음 안 자리는 부르는 쪽이 키로 맞춘다. 못 하면 false (R39)
  async function jumpToBundle(lb, targetId, order) {
    var pr = stashPaging(lb);
    if (!pr) return false;
    var bundleOf = function (id) { return Math.floor(order.indexOf(id) / pr.pageSize) + 1; };
    var page = bundleOf(targetId);
    if (page === bundleOf(stashCurrentId(lb))) return false;
    var head = lb.querySelector(".Lightbox-header-indicator");
    var headText = head && head.textContent;
    pr.pageCallback({ page: page });
    var inBundle = function () {
      var c = stashCurrentId(lb);
      return c && bundleOf(c) === page;
    };
    // 넘침 — 위 쪽수는 바뀌었고, 불러오는 중 표시 없이 장 칸은 그렸는데 지금 장이 없다
    var overflow = function () {
      var h = lb.querySelector(".Lightbox-header-indicator");
      return h && h.textContent !== headText && !lb.querySelector(".LoadingIndicator") &&
        lb.querySelector(".Lightbox-carousel") && !stashCurrentId(lb);
    };
    if (!(await waitUntil(function () { return !lb.isConnected || inBundle() || overflow(); }, 5000)) || !lb.isConnected) return false;
    if (inBundle()) return true;
    // 묶음만 바뀌고 장 번호는 그대로라 새 묶음이 더 짧으면 지금 장이 없다(빈 화면) — 왼쪽 키로 당겨 넣는다.
    // 키 하나에 장 번호가 하나 준다. 묶음 안으로 들면 멈추므로 0 에서 앞 묶음으로 넘어가지 않는다
    for (var i = 0; i < pr.pageSize && lb.isConnected && !stashCurrentId(lb); i++) {
      syncingKey = true; // R24 끝 막기가 이 키를 잡지 않게
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
      syncingKey = false;
      await waitUntil(function () { return stashCurrentId(lb); }, 50);
    }
    return inBundle();
  }

  // 세로 화면은 .Lightbox 바로 밑에 두고 자리만 그림 칸에 맞춘다 —
  // 묶음을 바꿀 때 Stash 가 그림 칸을 통째로 새로 만들어도 세로 화면과 스크롤 위치가 남게
  function placeScroll(lb, scrollEl) {
    var d = lb.querySelector(".Lightbox-display");
    if (!d) return;
    var r = d.getBoundingClientRect();
    var L = lb.getBoundingClientRect();
    scrollEl.style.top = (r.top - L.top) + "px";
    scrollEl.style.bottom = (L.bottom - r.bottom) + "px";
  }

  // 쪽 번호는 Stash 쪽수 칸 안에 따로 둔다 — 칸을 덮어쓰면 묶음·챕터 글과 Stash 의 숫자가 지워진다 (R19)
  function showIndicator(lb, text) {
    var box = lb.querySelector(".Lightbox-header-indicator");
    if (!box) return;
    var b = box.querySelector(".kmv-scroll-indicator");
    if (!b) {
      b = document.createElement("b");
      b.className = "kmv-scroll-indicator";
      box.appendChild(b);
    }
    b.textContent = text;
  }

  async function activateScrollMode(lb) {
    await waitForDisplay(lb);
    if (!lb.isConnected || lb.querySelector("#" + SCROLL_ID)) return;

    var m = window.location.pathname.match(/^\/galleries\/(\d+)/);
    if (!m) return;

    // 즉시 스크롤 모드 UI 구성 (carousel 플래시 방지)
    var imageId = stashCurrentId(lb);
    lb.classList.add("kmv-lb-scroll-active");

    var scrollEl = document.createElement("div");
    scrollEl.id = SCROLL_ID;
    scrollEl.className = "kmv-lb-scroll";
    lb.appendChild(scrollEl);
    placeScroll(lb, scrollEl);

    var loading = document.createElement("div");
    loading.className = "kmv-lb-scroll-end";
    loading.textContent = "이미지 로딩 중...";
    scrollEl.appendChild(loading);

    try {
      var ids = await galleryIds(m[1]);
      var total = ids.length;

      loading.remove();

      ids.forEach(function (id, i) {
        var row = document.createElement("div");
        row.className = "kmv-lb-scroll-row";
        var imgEl = document.createElement("img");
        imgEl.src = "/image/" + id + "/image";
        imgEl.loading = "lazy";
        imgEl.alt = String(i + 1);
        row.appendChild(imgEl);
        scrollEl.appendChild(row);
      });

      var footer = document.createElement("div");
      footer.className = "kmv-lb-scroll-end";
      footer.textContent = "끝 — 총 " + total + "장";
      scrollEl.appendChild(footer);

      // imageId로 시작 위치 결정 (정렬 순서와 무관하게 동일 이미지 찾기)
      var startIdx = Math.max(0, ids.indexOf(imageId));

      function updateIndicator() {
        var curIdx = Math.max(0, ids.indexOf(getScrollCurrentImageId(scrollEl)));
        showIndicator(lb, (curIdx + 1) + " / " + total);
      }

      // 보던 장으로 Stash 를 옮긴다. 차례로 돌게 이어 붙인다 — 끌 때도 이걸 기다린다
      var chain = Promise.resolve();
      scrollEl.kmvSync = function () {
        chain = chain.then(function () {
          var target = getScrollCurrentImageId(scrollEl);
          return target && moveStashTo(lb, target, ids);
        }).catch(function (e) {
          console.error("[kmv] 장 맞추기 오류:", e);
        }).then(function () {
          if (!scrollEl.isConnected) return;
          placeScroll(lb, scrollEl);
          updateIndicator();
        });
        return chain;
      };

      var syncTimer = null;
      scrollEl.addEventListener("scroll", function () {
        updateIndicator();
        pagerUpdate(true);
        clearTimeout(syncTimer);
        syncTimer = setTimeout(scrollEl.kmvSync, 400);
      });

      // 시작 위치로 스크롤
      var rows = scrollEl.querySelectorAll(".kmv-lb-scroll-row");
      if (startIdx > 0 && rows[startIdx]) {
        var targetRow = rows[startIdx];
        var snapToTarget = function () { scrollEl.scrollTop = targetRow.offsetTop; };

        // 사용자가 직접 움직이면 자동 맞춤 중단. scroll 이벤트로 알아보면 위 snap 자체가 걸려 첫 맞춤 뒤 바로 멈춘다
        ["wheel", "touchstart", "mousedown"].forEach(function (ev) {
          scrollEl.addEventListener(ev, function () { scrollEl.kmvUserMoved = true; }, { passive: true });
        });
        // 시작 장보다 앞 장이 불러와져 키가 커지면 다시 맞춘다 (load 는 버블되지 않아 capture)
        scrollEl.addEventListener("load", function (e) {
          if (scrollEl.kmvUserMoved || !e.target.alt) return;
          if (Number(e.target.alt) - 1 < startIdx) snapToTarget();
        }, true);

        snapToTarget();
      }
      showIndicator(lb, (startIdx + 1) + " / " + total);
      pagerUpdate(true);
    } catch (e) {
      loading.textContent = "오류: " + String(e);
      loading.style.color = "#f88";
    }
  }

  async function deactivateScrollMode(lb) {
    var scrollEl = lb.querySelector("#" + SCROLL_ID);
    // 보던 장으로 Stash 를 옮겨 두고 끈다 (R18)
    if (scrollEl && scrollEl.kmvSync) await scrollEl.kmvSync();
    if (scrollEl) scrollEl.remove();
    lb.classList.remove("kmv-lb-scroll-active");
    var b = lb.querySelector(".kmv-scroll-indicator");
    if (b) b.remove();
    refit(lb); // 숨어 있던 한 장 보기는 그림 칸 크기를 0 으로 쟀을 수 있다 (R38)
  }

  function setupLightboxScrollMode() {
    var currentLb = null;
    var isLoading = false;

    injectStyle("kmv-lb-scroll-css", CSS_LB_SCROLL);
    loadConfig().then(function (cfg) {
      applyScrollImgWidth(cfg.lightboxScrollImgMaxWidth || 0);
    });

    // ── Lightbox open 감지 → 스크롤 모드 자동 활성화 ─────────────────────

    var lbObserver = new MutationObserver(function () {
      var lb = document.querySelector(".Lightbox");
      if (lb) pagerUpdate();
      if (lb && lb !== currentLb) {
        currentLb = lb;
        onLightboxShown(lb);
        if (isLoading) return;
        isLoading = true;
        loadConfig().then(function (cfg) {
          isLoading = false;
          // 콜백 시점의 currentLb를 사용 (로딩 중 lb가 교체됐을 경우 대응)
          if (cfg.lightboxScrollMode && currentLb) activateScrollMode(currentLb);
        });
      } else if (!lb && currentLb) {
        currentLb = null;
        onLightboxHidden();
      }
    });

    lbObserver.observe(document.body, { childList: true, subtree: true });

    // ── Lightbox 옵션 팝오버에 토글 삽입 ─────────────────────────────────

    var OPT_CB_ID = "kmv-lb-opt-scroll";
    var lastPopover = null;

    function tryInjectOption() {
      var lb = document.querySelector(".Lightbox");
      if (!lb) return;

      var popover = lb.querySelector(".popover");
      if (!popover || popover === lastPopover) return;
      lastPopover = popover;

      var content = popover.querySelector(".popover-body");
      if (!content) return;
      if (content.querySelector("#" + OPT_CB_ID)) return;

      // 기존 Form.Group 스타일에 맞게 삽입
      var OPT_MW_ID = "kmv-lb-opt-maxwidth";
      var group = document.createElement("div");
      group.className = "form-group";
      group.style.cssText = "margin-top:8px;border-top:1px solid #444;padding-top:8px;";
      group.innerHTML =
        '<div class="row mb-1">' +
          '<div class="col">' +
            '<div class="form-check">' +
              '<input type="checkbox" class="form-check-input" id="' + OPT_CB_ID + '">' +
              '<label class="form-check-label" for="' + OPT_CB_ID + '">세로 스크롤 모드</label>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="row mb-1">' +
          '<div class="col">이미지 최대 너비 (px,<br>0 = 화면 가득)</div>' +
          '<div class="col"><input type="number" class="text-input form-control form-control-sm" id="' + OPT_MW_ID + '" min="0" step="10"></div>' +
        '</div>';

      var cb = group.querySelector("#" + OPT_CB_ID);
      var mwInput = group.querySelector("#" + OPT_MW_ID);

      // 캐시된 config로 즉시 반영 (딜레이 없음), 미캐시 시 fetch 후 재반영
      var cached = pluginConfig || {};
      cb.checked = !!cached.lightboxScrollMode;
      mwInput.value = cached.lightboxScrollImgMaxWidth || 0;
      if (!pluginConfig) {
        loadConfig().then(function (cfg) {
          cb.checked = !!cfg.lightboxScrollMode;
          mwInput.value = cfg.lightboxScrollImgMaxWidth || 0;
        });
      }

      cb.addEventListener("change", async function () {
        var checked = cb.checked;
        await saveConfig({ lightboxScrollMode: checked });

        // 옵션 버튼 클릭으로 팝오버 닫기
        var optBtn = lb.querySelector(".Lightbox-header-options-icon button");
        if (optBtn) optBtn.click();

        var currentLbEl = document.querySelector(".Lightbox");
        if (!currentLbEl) return;
        if (checked) {
          activateScrollMode(currentLbEl);
        } else {
          deactivateScrollMode(currentLbEl);
        }
      });

      // 최대 너비 변경 시 즉시 CSS 적용 + 저장
      mwInput.addEventListener("change", async function () {
        var val = parseInt(mwInput.value, 10) || 0;
        if (val < 0) { val = 0; mwInput.value = 0; }
        applyScrollImgWidth(val);
        await saveConfig({ lightboxScrollImgMaxWidth: val });
      });

      content.appendChild(group);
    }

    var popoverObserver = new MutationObserver(function () {
      tryInjectOption();
      // 팝오버가 닫히면 참조 초기화
      var lb = document.querySelector(".Lightbox");
      if (!lb || !lb.querySelector(".popover")) {
        lastPopover = null;
      }
    });

    popoverObserver.observe(document.body, { childList: true, subtree: true });

    // ── 키보드 단축키 (스크롤 모드 활성 시에만) ──────────────────────────
    // capture phase로 Stash 라이트박스 기본 핸들러(좌우 화살표 이미지 이동)보다 먼저 실행

    window.addEventListener("resize", function () {
      var scrollEl = document.getElementById(SCROLL_ID);
      var lb = document.querySelector(".Lightbox");
      if (scrollEl && lb) placeScroll(lb, scrollEl);
    });

    document.addEventListener("keydown", function (e) {
      var scrollEl = document.getElementById(SCROLL_ID);
      if (!scrollEl || syncingKey) return; // 스크롤 모드 비활성·장 맞추기 → 무시

      var t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) {
        // 입력 칸의 키는 그 칸에 둔다 (R14). 좌우만 Stash 로 안 넘긴다 — 숨은 화면이 넘어가 쪽이 어긋난다
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") e.stopPropagation();
        return;
      }

      var amount;
      switch (e.key) {
        case "ArrowLeft":
        case "ArrowRight": {
          // 숨은 한 장 보기 대신 세로 화면에서 이전·다음 장 맨 위로 (R14)
          e.preventDefault(); e.stopPropagation();
          scrollEl.kmvUserMoved = true;
          var rows = scrollEl.querySelectorAll(".kmv-lb-scroll-row");
          var cur = getScrollCurrentRow(scrollEl);
          var idx = cur ? Array.prototype.indexOf.call(rows, cur) : 0;
          var to = rows[idx + (e.key === "ArrowRight" ? 1 : -1)];
          if (to) scrollEl.scrollTop = to.offsetTop;
          return;
        }
        case "ArrowDown": amount = 120; break;
        case "ArrowUp":   amount = -120; break;
        case "PageDown":  amount = scrollEl.clientHeight; break;
        case "PageUp":    amount = -scrollEl.clientHeight; break;
        case "Home":
          e.preventDefault(); e.stopPropagation();
          scrollEl.kmvUserMoved = true;
          scrollEl.scrollTop = 0;
          return;
        case "End":
          e.preventDefault(); e.stopPropagation();
          scrollEl.kmvUserMoved = true;
          scrollEl.scrollTop = scrollEl.scrollHeight;
          return;
        default: return;
      }

      e.preventDefault();
      e.stopPropagation();
      scrollEl.kmvUserMoved = true;
      // scrollBy smooth는 키 리피트 시 애니메이션이 덮어써져 느려짐 → 직접 누적
      scrollEl.scrollTop += amount;
    }, true); // true = capture phase
  }

  // ── 화면 조작: 뒤로 가기로 닫기 + 클릭 영역 (spec R7~R11) ───────────────

  var TOP_ZONE_REM = 8.5; // 위 막대 4rem + 그 밑으로 옮긴 아래 막대 4.5rem (Stash lightbox.scss)

  var CSS_VIEWER_CONTROLS = `
.kmv-zones {
  position: absolute; top: 0; left: 0; right: 0; bottom: 0;
  display: flex; pointer-events: none; z-index: 5;
}
.kmv-zones > div { flex: 1; opacity: 0; transition: opacity 0.2s, background 0.2s; }
.kmv-ui-active .kmv-zones[data-zone="prev"] > [data-z="prev"],
.kmv-ui-active .kmv-zones[data-zone="next"] > [data-z="next"] {
  opacity: 0.8; background: rgba(255, 255, 255, 0.06);
}
.kmv-lb-scroll-active .kmv-zones { display: none; }
.kmv-quiet .popover { visibility: hidden; }
.kmv-resizing * { transition: none !important; }
.kmv-ui-hidden .Lightbox-header,
.kmv-ui-hidden .Lightbox-nav,
.kmv-ui-hidden .Lightbox-navbutton,
.kmv-ui-hidden .Lightbox-footer { visibility: hidden; }
.Lightbox-header button[title="Close Lightbox"] {
  font-size: 1.3rem; padding: 0.3rem 1rem; margin-left: 0.5rem;
  background: rgba(255, 255, 255, 0.15); border-radius: 0.4rem; color: #fff;
}
.Lightbox-header button[title="Close Lightbox"]:hover { background: rgba(220, 53, 69, 0.9); }
.Lightbox-header button[title="Close Lightbox"]::after { content: " 닫기"; font-size: 1rem; }
`;

  // 영역 클릭을 받을 그림 칸. 버튼·링크·입력칸 위, 세로 스크롤 모드면 null
  function zoneDisplay(e) {
    var t = e.target;
    if (!t || !t.closest) return null;
    var display = t.closest(".Lightbox-display");
    if (!display || t.closest("button, a, input, select, textarea, .popover")) return null;
    var lb = display.closest(".Lightbox");
    if (!lb || lb.classList.contains("kmv-lb-scroll-active")) return null;
    return display;
  }

  function zoneAt(display, clientX) {
    var r = display.getBoundingClientRect();
    var f = (clientX - r.left) / r.width;
    return f < 1 / 3 ? "prev" : f > 2 / 3 ? "next" : "menu";
  }

  function closeLightbox(lb) {
    var btn = lb.querySelector('.Lightbox-header button[title="Close Lightbox"]');
    if (btn) btn.click();
    else document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  }

  function isMarkerState() {
    return !!(history.state && history.state.kmvLightbox);
  }

  // 뷰어가 나타나고 사라질 때 setupLightboxScrollMode 의 감시자가 부른다
  function onLightboxShown(lb) {
    pagerOpen(lb);
    if (!isMarkerState()) {
      history.pushState(Object.assign({}, history.state, { kmvLightbox: true }), "", location.href);
    }
  }

  function onLightboxHidden() {
    pager = null;
    idsCache = {}; // 다음에 열 때 장 목록을 새로 받는다
    // X·Esc 로 닫혔으면 넣은 기록을 되돌린다. 링크로 다른 페이지에 갔으면 state 가 바뀌어 있어 건너뜀
    if (isMarkerState()) history.back();
  }

  function setupViewerControls() {
    injectStyle("kmv-viewer-controls", CSS_VIEWER_CONTROLS);

    window.addEventListener("popstate", function () {
      var lb = document.querySelector(".Lightbox");
      if (lb && !isMarkerState()) closeLightbox(lb);
    });

    var down = null;
    window.addEventListener("mousedown", function (e) {
      down = e.button === 0 && zoneDisplay(e) ? { x: e.clientX, y: e.clientY } : null;
    }, true);

    // Stash 는 그림 위 mouseup 으로 반쪽 넘김, 빈 곳 click 으로 닫기를 한다 — 둘 다 여기서 막고 영역으로 처리
    window.addEventListener("mouseup", function (e) {
      if (e.button === 0 && zoneDisplay(e)) e.stopPropagation();
    }, true);

    window.addEventListener("click", function (e) {
      var display = zoneDisplay(e);
      if (!display) return;
      e.stopPropagation();
      var start = down;
      down = null;
      if (!start || Math.abs(e.clientX - start.x) > 5 || Math.abs(e.clientY - start.y) > 5) return; // 끌기
      var zone = zoneAt(display, e.clientX);
      if (zone === "menu") {
        display.closest(".Lightbox").classList.toggle("kmv-ui-hidden");
      } else {
        document.dispatchEvent(new KeyboardEvent("keydown", {
          key: zone === "prev" ? "ArrowLeft" : "ArrowRight", bubbles: true,
        }));
      }
    }, true);

    // 영역 표시 막은 여기서 만든다 — Stash 가 쪽 묶음을 바꿀 때 그림 칸을 새로 만들어 미리 넣은 막이 사라진다
    var uiTimer = null, uiAnchor = null, lastZone = null;
    var remPx = parseFloat(getComputedStyle(document.documentElement).fontSize);
    window.addEventListener("mousemove", function (e) {
      var lb = document.querySelector(".Lightbox");
      if (!lb) return;
      var display = zoneDisplay(e);
      var zone = display ? zoneAt(display, e.clientX) : null;
      // Simple Lightbox 로 숨긴 막대를 움직일 때 보인다 — 맨 위 hover 는 파이어폭스 전체화면 주소창과 겹친다 (R10).
      // 숨어 있을 땐 꼼지락은 무시하고, 멈춘 자리에서 40px 넘게 움직이거나 다른 칸에 들어올 때만 띄운다
      var active = lb.classList.contains("kmv-ui-active");
      var far = !uiAnchor || Math.abs(e.clientX - uiAnchor.x) + Math.abs(e.clientY - uiAnchor.y) > 40;
      if (active || far || zone !== lastZone) {
        uiAnchor = { x: e.clientX, y: e.clientY };
        lb.classList.add("kmv-ui-active");
        clearTimeout(uiTimer);
        uiTimer = setTimeout(function () { lb.classList.remove("kmv-ui-active"); }, 1000);
      }
      // 위 막대 두 줄(4rem + 4.5rem)은 마우스가 그 높이 안에 있을 때만. 맨 끝까지 안 올려도 되게 두 줄 높이 전체를 잡는다
      // 옵션 창·챕터 메뉴가 열려 있으면 그 아래로 내려가도 막대를 둔다 — 챕터 메뉴는 위 막대 안이라 같이 숨는다
      lb.classList.toggle("kmv-ui-top", e.clientY < TOP_ZONE_REM * remPx ||
        !!lb.querySelector(".popover, .Lightbox-header .dropdown-menu.show"));
      lastZone = zone;
      var zones = (display || lb).querySelector(".kmv-zones");
      if (display && !zones) {
        zones = document.createElement("div");
        zones.className = "kmv-zones";
        // 글씨는 넣지 않는다 — Stash 좌우 화살표 버튼과 겹쳐 보인다 (R9)
        zones.innerHTML = '<div data-z="prev"></div><div data-z="menu"></div><div data-z="next"></div>';
        display.appendChild(zones);
      }
      if (!zones) return;
      if (display) zones.setAttribute("data-zone", zone);
      else zones.removeAttribute("data-zone");
    });

    // 창 크기가 바뀌면(전체화면 포함) 장 묶음이 미끄러지지 않게 넘김 효과를 끄고, 멈추면 그림을 다시 맞춘다 (R38)
    var resizeTimer = null;
    window.addEventListener("resize", function () {
      var lb = document.querySelector(".Lightbox");
      if (!lb) return;
      lb.classList.add("kmv-resizing");
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        lb.classList.remove("kmv-resizing");
        if (!scrollActive(lb)) refit(lb);
      }, 300);
    });

    // 단축키 Home·End·F·Tab (R35~R37). document capture 로 받아 뒤 갤러리 페이지의 Mousetrap 키(f = 파일 정보 탭)보다 먼저 멈춘다.
    // 세로 모드의 Home·End 는 그냥 흘려 R14 처리기가 받게 한다
    document.addEventListener("keydown", function (e) {
      var lb = document.querySelector(".Lightbox");
      var t = e.target;
      if (!lb || e.ctrlKey || e.altKey || e.metaKey || (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)))) return;
      var act;
      if (e.key === "Home" || e.key === "End") {
        if (!pager || !pager.ids || scrollActive(lb)) return;
        act = function () { pagerJump(e.key === "Home" ? 0 : pager.ids.length - 1); };
      } else if (e.key === "f" || e.key === "F") {
        var fs = lb.querySelector('button[title="Toggle Fullscreen"]');
        if (!fs) return;
        act = function () { fs.click(); };
      } else if (e.key === "Tab") {
        if (scrollActive(lb)) return;
        act = function () { toggleFitMode(lb); };
      } else return;
      e.preventDefault();
      e.stopPropagation();
      if (!e.repeat) act(); // 누르고 있어도 한 번만 — Tab 반복은 설정 저장 요청을, F 반복은 전체화면 깜빡임을 낸다
    }, true);
  }

  // Stash 옵션 창을 안 보이게 열고 fn(표시 방식 칸)을 부른 뒤 닫는다.
  // 열고 닫기만 해도 뷰어가 다시 그려지며 그림 칸 크기를 새로 잰다 — Stash 는 창 크기 변화를 따로 듣지 않는다
  async function withOptions(lb, fn) {
    var optBtn = lb.querySelector(".Lightbox-header-options-icon button");
    if (!optBtn) return;
    // 같은 id 의 숨은 칸(넓은 화면용 옵션)이 페이지에 하나 더 있다 — 옵션 창 안의 것만
    var find = function () { return document.querySelector(".popover #displayMode"); };
    // shortcut: 사용자가 옵션 창을 열어 둔 채 창 크기가 바뀌면 다시 그리지 않아 refit 이 안 된다. 드물어 둔다
    var wasOpen = !!document.querySelector(".popover.show #displayMode"); // 닫히며 흐려지는 중인 창은 열림으로 치지 않는다
    document.body.classList.add("kmv-quiet");
    try {
      if (!wasOpen) optBtn.click();
      if (!(await waitUntil(find, 1000))) return;
      if (fn) fn(find());
      if (!wasOpen) {
        optBtn.click();
        // 닫힘 효과(흐려지기) 동안 창이 남아 있다 — 다 빠진 뒤에 숨김을 푼다
        await waitUntil(function () { return !document.querySelector(".Lightbox .popover"); }, 500);
      }
    } finally {
      document.body.classList.remove("kmv-quiet");
    }
  }

  // 「화면 맞춤」↔「폭 맞춤」 (R37)
  function toggleFitMode(lb) {
    return withOptions(lb, function (sel) {
      var next = sel.value === "FIT_XY" ? "FIT_X" : "FIT_XY";
      // React 가 관리하는 칸이라 값 설정기를 직접 불러야 change 를 알아챈다
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(sel, next);
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  // 그림을 지금 그림 칸 크기에 다시 맞춘다 (R38)
  function refit(lb) {
    if (lb.isConnected) return withOptions(lb, null);
  }

  // ── 쪽 표시·쪽 고르기·끝 안내 (spec R20~R24) ──────────────────────────────

  var CSS_PAGER = `
.kmv-pg { position: absolute; left: 0; right: 0; bottom: 0; z-index: 10000; pointer-events: none; }
.kmv-pg-bar { position: absolute; left: 0; right: 0; bottom: 0; height: 14px; pointer-events: auto; cursor: pointer;
  opacity: 0; transition: opacity 0.3s; }
.kmv-pg-bar::before, .kmv-pg-fill { position: absolute; left: 0; bottom: 0; height: 3px; transition: height 0.15s; }
.kmv-pg-bar::before { content: ""; right: 0; background: rgba(255, 255, 255, 0.2); }
.kmv-pg-fill { background: rgba(255, 255, 255, 0.6); }
.kmv-pg-bar:hover::before, .kmv-pg-bar:hover .kmv-pg-fill { height: 10px; }
.kmv-pg-badge { position: absolute; right: 12px; bottom: 16px; padding: 2px 10px; border-radius: 999px;
  background: rgba(0, 0, 0, 0.6); color: #fff; font-size: 0.85rem; opacity: 0; transition: opacity 0.3s; }
.kmv-pg-show .kmv-pg-bar, .kmv-pg-show .kmv-pg-badge { opacity: 1; }
.kmv-pg-tip { position: absolute; bottom: 18px; transform: translateX(-50%); display: none;
  background: #000; border: 1px solid #666; border-radius: 4px; padding: 2px; text-align: center; color: #fff; font-size: 0.8rem; }
.kmv-pg-tip img { display: block; height: 160px; max-width: 200px; object-fit: contain; }
.kmv-pg-strip { position: absolute; left: 0; right: 0; bottom: 14px; display: none; gap: 4px; padding: 6px;
  overflow-x: auto; background: rgba(0, 0, 0, 0.85); pointer-events: auto; }
.kmv-pg-strip-open .kmv-pg-strip { display: flex; }
.kmv-pg-strip > div { flex: 0 0 auto; width: 90px; height: 128px; cursor: pointer; position: relative;
  border: 2px solid transparent; color: #fff; font-size: 0.75rem; }
.kmv-pg-strip > div.kmv-pg-cur { border-color: #fff; }
.kmv-pg-strip img { width: 100%; height: 100%; object-fit: cover; display: block; background: #222; }
.kmv-pg-strip span { position: absolute; left: 2px; bottom: 2px; background: rgba(0, 0, 0, 0.7); padding: 0 4px; border-radius: 3px; }
.kmv-pg-end { position: absolute; left: 50%; top: 45%; transform: translate(-50%, -50%); z-index: 10001;
  background: rgba(0, 0, 0, 0.8); color: #fff; padding: 12px 24px; border-radius: 8px; font-size: 1.1rem; pointer-events: none; }
`;

  var pager = null; // { lb, ids, el, cur, timer, chain }

  function thumbUrl(id) { return "/image/" + id + "/thumbnail"; }

  function scrollActive(lb) {
    var s = lb.querySelector("#" + SCROLL_ID);
    return s && s.querySelector(".kmv-lb-scroll-row") ? s : null;
  }

  // 갤러리 페이지에서 경로순(Stash 기본)으로 연 뷰어만 (R20) — 다른 순서면 쪽 번호가 Stash 넘김과 어긋난다
  function pagerGalleryId() {
    var m = location.pathname.match(/^\/galleries\/(\d+)/);
    var q = new URLSearchParams(location.search);
    var sort = q.get("sortby");
    // 검색어(q)·필터(c)로 걸러 연 뷰어도 뺀다 — 장 수가 갤러리 전체와 다르다
    if (!m || (sort && sort !== "path") || q.get("sortdir") === "desc" || q.get("q") || q.get("c")) return null;
    return m[1];
  }

  function pagerOpen(lb) {
    var gid = pagerGalleryId();
    if (!gid) return;
    var p = { lb: lb, ids: null, el: null, cur: -1, timer: null, chain: Promise.resolve(), panY: false };
    pager = p;
    // 휠 모드 — 「세로 이동」일 때만 휠로 장이 넘어간다(확대 모드는 휠이 확대). 옵션에서 바꿀 수 있어 열 때마다 읽는다
    fetch("/graphql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: "{ configuration { interface { imageLightbox { scrollMode } } } }" }),
    }).then(function (r) { return r.json(); }).then(function (d) {
      p.panY = d.data.configuration.interface.imageLightbox.scrollMode === "PAN_Y";
    }).catch(function () {});
    galleryIds(gid).then(function (ids) {
      if (pager !== p || !lb.isConnected || ids.length < 2) return;
      p.ids = ids;
      buildPager(p);
      pagerUpdate(true);
    }).catch(function (e) { console.error("[kmv] 쪽 목록 오류:", e); });
  }

  function buildPager(p) {
    var el = document.createElement("div");
    el.className = "kmv-pg";
    el.innerHTML = '<div class="kmv-pg-strip"></div><div class="kmv-pg-tip"><img><div></div></div>' +
      '<div class="kmv-pg-bar"><div class="kmv-pg-fill"></div></div><div class="kmv-pg-badge"></div>';
    p.lb.appendChild(el);
    p.el = el;
    var bar = el.querySelector(".kmv-pg-bar");
    var tip = el.querySelector(".kmv-pg-tip");
    function at(e) {
      var r = bar.getBoundingClientRect();
      return Math.min(p.ids.length - 1, Math.max(0, Math.floor((e.clientX - r.left) / r.width * p.ids.length)));
    }
    // 막대 미리보기와 누르기 (R22)
    bar.addEventListener("mousemove", function (e) {
      var k = at(e);
      tip.style.display = "block";
      tip.style.left = Math.min(Math.max(e.clientX, 110), innerWidth - 110) + "px";
      var img = tip.querySelector("img");
      var src = thumbUrl(p.ids[k]);
      if (img.getAttribute("src") !== src) img.src = src;
      tip.lastChild.textContent = (k + 1) + " / " + p.ids.length;
    });
    bar.addEventListener("mouseleave", function () { tip.style.display = "none"; });
    bar.addEventListener("click", function (e) { pagerJump(at(e)); });
  }

  // 쪽 목록 줄 (R23) — 처음 열 때 만든다. 썸네일은 loading=lazy 로 줄에서 보일 때 불러온다
  function toggleStrip() {
    var p = pager;
    if (!p || !p.el) return;
    var strip = p.el.querySelector(".kmv-pg-strip");
    if (!strip.firstChild) {
      p.ids.forEach(function (id, i) {
        var d = document.createElement("div");
        d.innerHTML = '<img loading="lazy" alt=""><span>' + (i + 1) + "</span>";
        d.firstChild.src = thumbUrl(id);
        d.addEventListener("click", function () {
          p.el.classList.remove("kmv-pg-strip-open");
          pagerJump(i);
        });
        strip.appendChild(d);
      });
      if (strip.children[p.cur]) strip.children[p.cur].classList.add("kmv-pg-cur");
    }
    var open = p.el.classList.toggle("kmv-pg-strip-open");
    if (open) {
      var cur = strip.children[Math.max(0, p.cur)];
      strip.scrollLeft = cur.offsetLeft - (strip.clientWidth - cur.offsetWidth) / 2;
    }
    pagerFlash();
  }

  function pagerJump(k) {
    var p = pager;
    var s = scrollActive(p.lb);
    if (s) {
      s.kmvUserMoved = true;
      var row = s.querySelectorAll(".kmv-lb-scroll-row")[k];
      if (row) s.scrollTop = row.offsetTop;
      return;
    }
    // 다른 묶음이면 R18 과 같은 길로 묶음을 차례로 부른다. 여러 번 누르면 차례로
    p.chain = p.chain.then(function () { return moveStashTo(p.lb, p.ids[k], p.ids); })
      .catch(function (e) { console.error("[kmv] 쪽 이동 오류:", e); });
  }

  // 지금 장 — 세로 모드면 보이는 장, 아니면 Stash 의 지금 장
  function pagerIndex(p, fromScroll) {
    var s = scrollActive(p.lb);
    if (s && !fromScroll) return p.cur; // 세로 모드는 scroll 이벤트에서만 다시 잰다(모든 장 위치를 재서 무겁다)
    return p.ids.indexOf(s ? getScrollCurrentImageId(s) : stashCurrentId(p.lb));
  }

  function pagerUpdate(fromScroll) {
    var p = pager;
    if (!p || !p.el || !p.lb.isConnected) return;
    // 쪽 목록 버튼 — Stash 가 위 막대를 다시 그리면 사라질 수 있어 매번 확인
    var right = p.lb.querySelector(".Lightbox-header-right");
    if (right && !right.querySelector(".kmv-pg-btn")) {
      var btn = document.createElement("button");
      btn.className = "btn btn-link kmv-pg-btn";
      btn.title = "쪽 목록";
      btn.textContent = "쪽 목록";
      btn.addEventListener("click", toggleStrip);
      right.insertBefore(btn, right.firstChild);
    }
    var idx = pagerIndex(p, fromScroll);
    if (idx < 0 || idx === p.cur) return;
    p.cur = idx;
    var n = p.ids.length;
    p.el.querySelector(".kmv-pg-fill").style.width = ((idx + 1) / n * 100) + "%";
    p.el.querySelector(".kmv-pg-badge").textContent = (idx + 1) + " / " + n;
    var strip = p.el.querySelector(".kmv-pg-strip");
    var old = strip.querySelector(".kmv-pg-cur");
    if (old) old.classList.remove("kmv-pg-cur");
    if (strip.children[idx]) strip.children[idx].classList.add("kmv-pg-cur");
    pagerFlash();
  }

  var mouseY = 0;
  // 1.5초 보였다 사라진다. 쪽 목록·옵션 창이 열려 있거나 마우스가 아래 100px 안이면 계속 (R21)
  function pagerFlash() {
    var p = pager;
    if (!p || !p.el) return;
    p.el.classList.add("kmv-pg-show");
    clearTimeout(p.timer);
    p.timer = setTimeout(function hide() {
      var keep = p.el.classList.contains("kmv-pg-strip-open") || p.lb.querySelector(".popover") ||
        mouseY > innerHeight - 100;
      if (keep) p.timer = setTimeout(hide, 500);
      else p.el.classList.remove("kmv-pg-show");
    }, 1500);
  }

  // 한 장씩 보기에서 그쪽 끝 장인가(forward = 마지막, 아니면 첫) — 더 가면 Stash 는 반대쪽 끝으로 돈다 (R24)
  function atEdge(forward) {
    var p = pager;
    if (!p || !p.ids || !p.lb.isConnected || syncingKey || scrollActive(p.lb)) return false;
    return stashCurrentId(p.lb) === p.ids[forward ? p.ids.length - 1 : 0];
  }

  function showEnd(forward) {
    var p = pager;
    var box = p.lb.querySelector(".kmv-pg-end");
    if (!box) {
      box = document.createElement("div");
      box.className = "kmv-pg-end";
      p.lb.appendChild(box);
    }
    box.textContent = (forward ? "마지막 장이에요" : "첫 장이에요") + " — 총 " + p.ids.length + "장";
    clearTimeout(box.kmvTimer);
    box.kmvTimer = setTimeout(function () { box.remove(); }, 2000);
    pagerFlash();
  }

  function setupPager() {
    injectStyle("kmv-pager", CSS_PAGER);

    window.addEventListener("mousemove", function (e) {
      mouseY = e.clientY;
      if (pager && pager.lb.isConnected) pagerFlash();
    }, true);

    // 좌우 키·좌우 1/3 클릭(키로 보낸다). 클릭 영역이 document 에 직접 보내는 키도 잡게 stopImmediatePropagation
    document.addEventListener("keydown", function (e) {
      var forward = e.key === "ArrowRight";
      if ((!forward && e.key !== "ArrowLeft") || !atEdge(forward)) return;
      var t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      showEnd(forward);
    }, true);

    // 그림 칸 좌우 넘김 버튼
    window.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest(".Lightbox-display > .Lightbox-navbutton");
      if (!b) return;
      var forward = b === b.parentNode.querySelector(".Lightbox-navbutton:last-of-type");
      if (!atEdge(forward)) return;
      e.stopPropagation();
      showEnd(forward);
    }, true);

    // 그림 바닥에서 휠 아래·그림 위에서 휠 위 — 그 끝이 보일 때만 막는다(긴 그림은 내려 읽어야 한다)
    window.addEventListener("wheel", function (e) {
      var forward = e.deltaY > 0;
      // Shift 는 Stash 에서 두 모드를 뒤바꾼다
      if (!e.deltaY || !atEdge(forward) || pager.panY === e.shiftKey || !e.target.closest || !e.target.closest(".Lightbox-display")) return;
      var d = pager.lb.querySelector(".Lightbox-display").getBoundingClientRect();
      var img = Array.prototype.find.call(pager.lb.querySelectorAll(".Lightbox-carousel picture img, .Lightbox-carousel video"),
        function (i) { var r = i.getBoundingClientRect(); return r.width && r.left < innerWidth / 2 && r.right > innerWidth / 2; });
      if (img && (forward ? img.getBoundingClientRect().bottom > d.bottom + 2 : img.getBoundingClientRect().top < d.top - 2)) return;
      e.stopPropagation();
      showEnd(forward);
    }, true);
  }

  // ── Init ──────────────────────────────────────────────────────────────────

  applyConfig();
  setupGalleryRatioVisibility();
  setupViewerControls();
  setupLightboxScrollMode();
  setupPager();
  console.log("[kokkengMangaViewer] loaded");
})();

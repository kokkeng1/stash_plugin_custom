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
  background-color: #0008;
  transition: opacity 0.5s ease;
}
.Lightbox-footer { bottom: 0; }
.Lightbox-navbutton {
  opacity: 0;
  transition: opacity 0.5s ease;
}
.Lightbox-navbutton:hover,
.Lightbox-header:hover,
.Lightbox-footer:hover { opacity: 1; }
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
    rows.forEach(function (row) {
      var rRect = row.getBoundingClientRect();
      var visible = Math.max(0, Math.min(rRect.bottom, cRect.bottom) - Math.max(rRect.top, cRect.top));
      if (visible > bestArea) {
        bestArea = visible;
        best = row;
      }
    });
    return best;
  }

  function getScrollCurrentImageId(scrollEl) {
    var row = getScrollCurrentRow(scrollEl);
    var img = row && row.querySelector("img");
    return img ? idFromSrc(img.src) : null;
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
    var stuck = 0;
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
      var navIds = navs.map(function (n) {
        var img = n.querySelector("img");
        return img ? idFromSrc(img.src) : null;
      });
      var forward = order.indexOf(targetId) > order.indexOf(cur);
      var k = navIds.indexOf(targetId);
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
      var res = await fetch("/graphql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query:
            "{ findImages(" +
            '  image_filter: { galleries: { value: ["' + m[1] + '"], modifier: INCLUDES } }' +
            '  filter: { per_page: -1, sort: "path", direction: ASC }' +
            ") { images { id } } }",
        }),
      });
      var data = await res.json();
      var images =
        (data && data.data && data.data.findImages && data.data.findImages.images) || [];
      var ids = images.map(function (img) { return img.id; });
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

  var CSS_VIEWER_CONTROLS = `
.kmv-zones {
  position: absolute; top: 0; left: 0; right: 0; bottom: 0;
  display: flex; pointer-events: none; z-index: 5;
}
.kmv-zones > div {
  flex: 1; display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: 1.4rem; opacity: 0; transition: opacity 0.2s, background 0.2s;
  text-shadow: 0 0 6px #000;
}
.kmv-zones[data-zone="prev"] > [data-z="prev"],
.kmv-zones[data-zone="menu"] > [data-z="menu"],
.kmv-zones[data-zone="next"] > [data-z="next"] {
  opacity: 0.8; background: rgba(255, 255, 255, 0.06);
}
.kmv-lb-scroll-active .kmv-zones { display: none; }
.kmv-ui-hidden .Lightbox-header,
.kmv-ui-hidden .Lightbox-nav,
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
    if (!isMarkerState()) {
      history.pushState(Object.assign({}, history.state, { kmvLightbox: true }), "", location.href);
    }
  }

  function onLightboxHidden() {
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
    window.addEventListener("mousemove", function (e) {
      var lb = document.querySelector(".Lightbox");
      if (!lb) return;
      var display = zoneDisplay(e);
      var zones = (display || lb).querySelector(".kmv-zones");
      if (display && !zones) {
        zones = document.createElement("div");
        zones.className = "kmv-zones";
        zones.innerHTML = '<div data-z="prev">‹ 이전</div><div data-z="menu">메뉴</div><div data-z="next">다음 ›</div>';
        display.appendChild(zones);
      }
      if (!zones) return;
      if (display) zones.setAttribute("data-zone", zoneAt(display, e.clientX));
      else zones.removeAttribute("data-zone");
    });
  }

  // ── Init ──────────────────────────────────────────────────────────────────

  applyConfig();
  setupGalleryRatioVisibility();
  setupViewerControls();
  setupLightboxScrollMode();
  console.log("[kokkengMangaViewer] loaded");
})();

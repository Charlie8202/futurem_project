/*
 * addInitScript 로 매 페이지(및 리로드/네비게이션)마다 주입되는 오버레이.
 * 실제 Playwright 녹화 영상에는 OS 커서가 찍히지 않으므로,
 * 가상 커서·클릭 효과·자막·챕터 간지·하이라이트 박스를 전부 DOM 으로 그린다.
 * window.__demo.* 함수를 player.mjs 가 page.evaluate() 로 호출해 조작한다.
 */
(() => {
  try {
    // Streamlit 차트(Altair/Vega-Lite 등)는 내부적으로 iframe 에서 렌더링된다.
    // addInitScript 는 모든 프레임에 주입되므로, iframe 안에서까지 실행되면
    // 그 iframe 문서 상태(교차 출처 sandbox 등)에 따라 예외가 나서 최상위
    // 페이지 쪽 초기화까지 통째로 실패할 수 있다 — 최상위 프레임에서만
    // 동작하도록 제한한다. window.top 접근 자체가 막힌 sandbox 도 있어
    // try/catch 로 감싼다.
    if (window.self !== window.top) return;
  } catch {
    return;
  }
  if (window.__demo) return; // 중복 주입 방지

  const STYLE_ID = "__demo_overlay_style";

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
      #__demo_root { position: fixed; inset: 0; z-index: 2147483000; pointer-events: none; }
      #__demo_cursor {
        position: fixed; left: 0; top: 0; width: 52px; height: 52px;
        background: url('data:image/svg+xml;utf8,\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">\
<path d="M1 1 L1 15.5 L5 12 L7.5 18 L10 17 L7.5 11 L13 11 Z" \
fill="%23FFD400" stroke="%23000000" stroke-width="1.4" stroke-linejoin="round"/>\
</svg>') no-repeat center / contain;
        filter: drop-shadow(0 2px 3px rgba(0,0,0,.45));
        transition: left 16ms linear, top 16ms linear;
        z-index: 2147483003;
      }
      #__demo_ripple {
        position: fixed; left: 0; top: 0; width: 46px; height: 46px;
        margin-left: -23px; margin-top: -23px;
        border-radius: 50%; border: 3px solid #ff8800; opacity: 0;
        z-index: 2147483002;
      }
      #__demo_ripple.play {
        animation: __demo_ripple_kf 480ms ease-out;
      }
      @keyframes __demo_ripple_kf {
        0%   { transform: scale(0.3); opacity: .9; }
        100% { transform: scale(1.6); opacity: 0; }
      }
      #__demo_caption {
        position: fixed; left: 6%; right: 6%; bottom: 5%;
        background: rgba(10,14,20,.86); color: #fff; text-align: center;
        font: 600 26px/1.5 "Malgun Gothic","Noto Sans KR",system-ui,sans-serif;
        padding: 14px 28px; border-radius: 10px;
        box-shadow: 0 6px 22px rgba(0,0,0,.35);
        opacity: 0; transform: translateY(10px);
        transition: opacity 220ms ease, transform 220ms ease;
        z-index: 2147483001;
        white-space: pre-wrap;
      }
      #__demo_caption.show { opacity: 1; transform: translateY(0); }
      #__demo_chapter {
        position: fixed; inset: 0; display: flex; flex-direction: column;
        align-items: center; justify-content: center; text-align: center;
        background: linear-gradient(135deg,#0A2A52,#0E7490);
        color: #fff; opacity: 0; transition: opacity 320ms ease;
        z-index: 2147483004;
      }
      #__demo_chapter.show { opacity: 1; }
      #__demo_chapter .t { font: 800 56px/1.3 "Malgun Gothic","Noto Sans KR",system-ui,sans-serif; }
      #__demo_chapter .s { margin-top: 14px; font: 400 24px/1.5 "Malgun Gothic","Noto Sans KR",system-ui,sans-serif; opacity: .85; }
      #__demo_highlight {
        position: fixed; left: 0; top: 0; width: 0; height: 0;
        border: 3px solid #ff3b30; border-radius: 8px;
        box-shadow: 0 0 0 4000px rgba(0,0,0,.35), 0 0 18px rgba(255,59,48,.9);
        opacity: 0; transition: opacity 220ms ease, left 260ms ease, top 260ms ease, width 260ms ease, height 260ms ease;
        z-index: 2147483000;
      }
      #__demo_highlight.show { opacity: 1; }
    `;
    document.head ? document.head.appendChild(style) : document.documentElement.appendChild(style);
  }

  function ensureRoot() {
    ensureStyle();
    let root = document.getElementById("__demo_root");
    if (root) return root;
    root = document.createElement("div");
    root.id = "__demo_root";
    root.innerHTML = `
      <div id="__demo_highlight"></div>
      <div id="__demo_chapter"><div class="t"></div><div class="s"></div></div>
      <div id="__demo_caption"></div>
      <div id="__demo_ripple"></div>
      <div id="__demo_cursor"></div>
    `;
    document.body.appendChild(root);
    return root;
  }

  // addInitScript 는 문서가 아직 비어있는(파싱 시작 전) 시점에도 실행될 수 있어,
  // document.documentElement/body 가 존재할 때까지 폴링 후 콜백을 실행한다.
  // (DOMContentLoaded 리스너 하나만 걸어두면, 이미 그 이벤트가 지나간 뒤에
  //  호출된 콜백은 영원히 실행 안 되는 경우가 있어 폴링이 더 안전하다.)
  function onReady(fn) {
    if (document.body) {
      fn();
      return;
    }
    const t = setInterval(() => {
      if (document.body) {
        clearInterval(t);
        fn();
      }
    }, 10);
  }

  const api = {
    setCursor(x, y) {
      onReady(() => {
        ensureRoot();
        const c = document.getElementById("__demo_cursor");
        if (c) { c.style.left = x + "px"; c.style.top = y + "px"; }
      });
    },
    click(x, y) {
      onReady(() => {
        ensureRoot();
        const r = document.getElementById("__demo_ripple");
        if (!r) return;
        r.style.left = x + "px";
        r.style.top = y + "px";
        r.classList.remove("play");
        // reflow 로 애니메이션 재시작
        void r.offsetWidth;
        r.classList.add("play");
      });
    },
    caption(text) {
      onReady(() => {
        ensureRoot();
        const el = document.getElementById("__demo_caption");
        if (!el) return;
        if (!text) { el.classList.remove("show"); return; }
        el.textContent = text;
        el.classList.add("show");
      });
    },
    clearCaption() {
      api.caption("");
    },
    chapter(title, subtitle) {
      onReady(() => {
        ensureRoot();
        const el = document.getElementById("__demo_chapter");
        if (!el) return;
        el.querySelector(".t").textContent = title || "";
        el.querySelector(".s").textContent = subtitle || "";
        el.classList.add("show");
      });
    },
    hideChapter() {
      onReady(() => {
        const el = document.getElementById("__demo_chapter");
        if (el) el.classList.remove("show");
      });
    },
    highlight(x, y, w, h) {
      onReady(() => {
        ensureRoot();
        const el = document.getElementById("__demo_highlight");
        if (!el) return;
        el.style.left = x + "px";
        el.style.top = y + "px";
        el.style.width = w + "px";
        el.style.height = h + "px";
        el.classList.add("show");
      });
    },
    hideHighlight() {
      onReady(() => {
        const el = document.getElementById("__demo_highlight");
        if (el) el.classList.remove("show");
      });
    },
  };

  window.__demo = api;
})();

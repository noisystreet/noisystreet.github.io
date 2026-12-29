/* 全站阅读增强：
 * - 阅读进度条、回到顶部、返回文档导航
 * - 连续翻页：滚动到页尾自动拉取并接续下一章（Sphinx 的 rel="next" 链）
 * - 快捷键 N 加载下一章
 *
 * 由各文档站 CI 在构建后注入到每个页面，不修改各项目 conf.py。
 * 本文件统一托管在 https://noisystreet.github.io/reader/，各站通过 <script defer> 引用。
 */
(function () {
  "use strict";

  var CONTENT_SELECTORS = [
    "article.bd-article",
    'div[role="main"].document',
    'div.body[role="main"]',
    'main[role="main"]',
    "main",
  ];
  var SKIP_PAGE = /\/(genindex|py-modindex|modindex|search)\.html$/;
  var AUTO_KEY = "deepbooks.reader.auto";
  var HOME_URL = "https://noisystreet.github.io/";
  var MERMAID_URL = "https://noisystreet.github.io/reader/mermaid.min.js";

  if (SKIP_PAGE.test(window.location.pathname)) return;

  var content = null;
  for (var i = 0; i < CONTENT_SELECTORS.length; i += 1) {
    content = document.querySelector(CONTENT_SELECTORS[i]);
    if (content) break;
  }
  if (!content) return;

  var next = readRel("next", window.location.href);
  var prev = readRel("prev", window.location.href);
  var hasNeighbor = !!(next || prev);

  var loading = false;
  var loadingNext = false;
  var failed = false;
  var autoLoad = readAutoPreference();
  var loadedCount = 0;
  var armed = true;
  var hasScrolled = false;
  var lastLoadY = -1;
  var footer = null;
  var progressFill = null;

  /* ---------- URL 与链接 ---------- */

  function readRel(rel, base) {
    var link = document.querySelector('link[rel="' + rel + '"]');
    if (!link) return null;
    var href = link.getAttribute("href");
    if (!href) return null;
    try {
      return {
        href: new URL(href, base).href,
        title: (link.getAttribute("title") || "").trim(),
      };
    } catch (err) {
      return null;
    }
  }

  function rewriteUrls(root, base) {
    var attrs = ["href", "src", "poster", "action", "data"];
    root.querySelectorAll(attrs.map(function (a) { return "[" + a + "]"; }).join(",")).forEach(
      function (el) {
        attrs.forEach(function (attr) {
          var value = el.getAttribute(attr);
          if (!value) return;
          if (value.charAt(0) === "#") return;
          if (/^(mailto:|tel:|javascript:|data:|blob:)/i.test(value)) return;
          try {
            el.setAttribute(attr, new URL(value, base).href);
          } catch (err) {
            /* 保留原值 */
          }
        });
      }
    );

    root.querySelectorAll("[srcset]").forEach(function (el) {
      var value = el.getAttribute("srcset");
      if (!value) return;
      var rewritten = value.split(",").map(function (item) {
        var bits = item.trim().split(/\s+/);
        if (!bits[0]) return item;
        try {
          bits[0] = new URL(bits[0], base).href;
        } catch (err) {
          return item;
        }
        return bits.join(" ");
      });
      el.setAttribute("srcset", rewritten.join(", "));
    });

    root.querySelectorAll("[xlink\\:href]").forEach(function (el) {
      var value = el.getAttribute("xlink:href");
      if (!value || value.charAt(0) === "#") return;
      try {
        el.setAttribute("xlink:href", new URL(value, base).href);
      } catch (err) {
        /* 保留原值 */
      }
    });
  }

  function setHeadLink(rel, href, title) {
    var el = document.head.querySelector('link[rel="' + rel + '"]');
    if (!href) {
      if (el) el.parentNode.removeChild(el);
      return;
    }
    if (!el) {
      el = document.createElement("link");
      el.setAttribute("rel", rel);
      document.head.appendChild(el);
    }
    el.setAttribute("href", href);
    if (title) el.setAttribute("title", title);
  }

  function syncNav(current) {
    document.querySelectorAll('a[rel="next"]').forEach(function (link) {
      if (!next) {
        link.style.display = "none";
        return;
      }
      link.setAttribute("href", next.href);
      if (next.title) link.setAttribute("title", next.title);
    });

    if (!current) return;
    document.querySelectorAll('a[rel="prev"]').forEach(function (link) {
      link.setAttribute("href", current.href);
      if (current.title) link.setAttribute("title", current.title);
    });
  }

  /* ---------- 页尾续读卡片 ---------- */

  function buildFooter() {
    footer = document.createElement("div");
    footer.className = "reader-continue";
    footer.setAttribute("role", "region");
    footer.setAttribute("aria-label", "连续阅读");
    content.appendChild(footer);
    renderFooter();
  }

  function renderFooter() {
    if (!footer) return;
    footer.textContent = "";
    footer.classList.remove("reader-continue-end");

    if (!next) {
      footer.classList.add("reader-continue-end");
      var endTitle = document.createElement("div");
      endTitle.className = "reader-continue-title";
      endTitle.textContent = loadedCount > 0 ? "已经读到最后一页" : "这里是最后一页";
      var homeLink = document.createElement("a");
      homeLink.className = "reader-continue-button";
      homeLink.href = HOME_URL;
      homeLink.textContent = "返回主页";
      footer.appendChild(endTitle);
      footer.appendChild(homeLink);
      return;
    }

    var label = document.createElement("div");
    label.className = "reader-continue-label";
    label.textContent = "下一章";

    var title = document.createElement("div");
    title.className = "reader-continue-title";
    title.textContent = next.title || "继续阅读";

    var actions = document.createElement("div");
    actions.className = "reader-continue-actions";

    var loadButton = document.createElement("button");
    loadButton.type = "button";
    loadButton.className = "reader-continue-button";
    loadButton.textContent = "继续阅读";
    loadButton.addEventListener("click", function () {
      loadNext();
    });

    var autoButton = document.createElement("button");
    autoButton.type = "button";
    autoButton.className = "reader-continue-auto";
    autoButton.textContent = "自动加载：" + (autoLoad ? "开" : "关");
    autoButton.setAttribute("aria-pressed", autoLoad ? "true" : "false");
    autoButton.addEventListener("click", function () {
      setAutoPreference(!autoLoad);
    });

    var hint = document.createElement("div");
    hint.className = "reader-continue-hint";
    hint.setAttribute("role", "status");
    hint.textContent = autoLoad
      ? "滚动到页尾自动接续下一章 · 快捷键 N"
      : "自动接续已关闭 · 点击“继续阅读”或按 N";

    actions.appendChild(loadButton);
    actions.appendChild(autoButton);
    footer.appendChild(label);
    footer.appendChild(title);
    footer.appendChild(actions);
    footer.appendChild(hint);

    if (loadingNext) {
      loadButton.disabled = true;
      loadButton.textContent = "正在加载…";
    }
  }

  function setAutoPreference(value) {
    autoLoad = value;
    try {
      window.localStorage.setItem(AUTO_KEY, value ? "1" : "0");
    } catch (err) {
      /* 隐私模式下忽略 */
    }
    renderFooter();
  }

  function readAutoPreference() {
    try {
      return window.localStorage.getItem(AUTO_KEY) !== "0";
    } catch (err) {
      return true;
    }
  }

  function showError() {
    if (!footer) return;
    var hint = footer.querySelector(".reader-continue-hint");
    if (hint) hint.textContent = "加载失败，请检查文档服务后重试";
    var button = footer.querySelector("button.reader-continue-button");
    if (button) {
      button.disabled = false;
      button.textContent = "重试";
    }
  }

  /* ---------- 连续加载 ---------- */

  function loadNext() {
    if (loading || !next) return;
    var target = next;
    loading = true;
    loadingNext = true;
    failed = false;
    armed = false;
    lastLoadY = window.scrollY;
    renderFooter();

    fetch(target.href, { credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.text();
      })
      .then(function (html) {
        var parsed = new DOMParser().parseFromString(html, "text/html");
        var source = null;
        for (var i = 0; i < CONTENT_SELECTORS.length; i += 1) {
          source = parsed.querySelector(CONTENT_SELECTORS[i]);
          if (source) break;
        }
        if (!source) throw new Error("未找到正文内容");

        var wrapper = document.createElement("section");
        wrapper.className = "reader-section";
        wrapper.dataset.source = target.href;

        var divider = document.createElement("div");
        divider.className = "reader-divider";
        divider.textContent = target.title || getHeading(source) || "下一章";
        wrapper.appendChild(divider);

        var clone = source.cloneNode(true);
        clone.querySelectorAll("script").forEach(function (el) {
          el.parentNode.removeChild(el);
        });
        clone.querySelectorAll(".rst-footer-buttons, .prev-next-area, .bd-footer").forEach(
          function (el) {
            el.parentNode.removeChild(el);
          }
        );
        rewriteUrls(clone, target.href);
        wrapper.appendChild(clone);

        content.appendChild(wrapper);
        content.appendChild(footer);

        var parsedNext = parsed.querySelector('link[rel="next"]');
        if (parsedNext && parsedNext.getAttribute("href")) {
          try {
            next = {
              href: new URL(parsedNext.getAttribute("href"), target.href).href,
              title: (parsedNext.getAttribute("title") || "").trim(),
            };
          } catch (err) {
            next = null;
          }
        } else {
          next = null;
        }

        setHeadLink("next", next ? next.href : "", next ? next.title : "");
        setHeadLink("prev", target.href, target.title);
        syncNav(target);

        loadedCount += 1;
        if (parsed.title) document.title = parsed.title;
        try {
          window.history.pushState({ reader: true }, "", target.href);
        } catch (err) {
          /* file:// 等环境忽略 */
        }

        /* 先复位加载状态并重绘页尾，再交给公式/图表异步排版，
           避免排版卡住时按钮永久停留在“正在加载…” */
        loading = false;
        loadingNext = false;
        renderFooter();
        updateProgress();
        window.setTimeout(function () {
          armed = true;
        }, 600);
        return typeset(wrapper);
      })
      .catch(function (err) {
        failed = true;
        if (window.console && console.warn) {
          console.warn("[reader] 加载下一章失败：", err);
        }
        showError();
      })
      .then(function () {
        loading = false;
        loadingNext = false;
        if (!failed) renderFooter();
      });
  }

  function getHeading(root) {
    var heading = root.querySelector("h1");
    return heading ? heading.textContent.replace(/¶|#\s*$/, "").trim() : "";
  }

  /* ---------- 数学公式与图表 ---------- */

  function typeset(root) {
    return renderMath(root)
      .then(function () {
        return renderMermaid(root);
      })
      .catch(function (err) {
        if (window.console && console.warn) {
          console.warn("[reader] 内容渲染失败：", err);
        }
      });
  }

  function renderMath(root) {
    var mathJax = window.MathJax;
    if (!mathJax) return Promise.resolve();

    function run() {
      if (typeof mathJax.typeset === "function") {
        var result = mathJax.typeset([root]);
        return result && typeof result.then === "function" ? result : null;
      }
      if (typeof mathJax.typesetPromise === "function") {
        return mathJax.typesetPromise([root]);
      }
      return null;
    }

    try {
      var immediate = run();
      return immediate && typeof immediate.then === "function"
        ? immediate
        : Promise.resolve();
    } catch (err) {
      /* 启动尚未完成时，等待就绪后重试 */
      if (mathJax.startup && mathJax.startup.promise) {
        return mathJax.startup.promise.then(run);
      }
      return Promise.reject(err);
    }
  }

  function renderMermaid(root) {
    var nodes = Array.prototype.slice.call(root.querySelectorAll(".mermaid")).filter(
      function (el) {
        return el.getAttribute("data-processed") !== "true";
      }
    );
    if (!nodes.length) return Promise.resolve();

    var apiPromise;
    if (window.mermaid && typeof window.mermaid.run === "function") {
      apiPromise = Promise.resolve(window.mermaid);
    } else {
      /* 托管的是 UMD 单文件包，用 script 标签按需加载 */
      apiPromise = new Promise(function (resolve) {
        var script = document.createElement("script");
        script.src = MERMAID_URL;
        script.onload = function () {
          resolve(window.mermaid || null);
        };
        script.onerror = function () {
          resolve(null);
        };
        document.head.appendChild(script);
      });
    }

    return apiPromise
      .then(function (mermaid) {
        if (!mermaid || typeof mermaid.run !== "function") return null;
        return mermaid.run({ nodes: nodes, suppressErrors: true });
      })
      .catch(function (err) {
        if (window.console && console.warn) {
          console.warn("[reader] Mermaid 渲染失败：", err);
        }
      });
  }

  /* ---------- 进度条与工具栏 ---------- */

  function mountChrome() {
    var bar = document.createElement("div");
    bar.className = "reader-progress";
    bar.setAttribute("aria-hidden", "true");
    progressFill = document.createElement("span");
    bar.appendChild(progressFill);
    document.body.appendChild(bar);

    var toolbar = document.createElement("div");
    toolbar.className = "reader-toolbar";

    var topButton = document.createElement("button");
    topButton.type = "button";
    topButton.textContent = "↑";
    topButton.title = "回到顶部";
    topButton.setAttribute("aria-label", "回到顶部");
    topButton.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    var homeLink = document.createElement("a");
    homeLink.className = "reader-home-link";
    homeLink.href = HOME_URL;
    homeLink.textContent = "返回主页";
    homeLink.title = "返回主页";
    homeLink.setAttribute("aria-label", "返回主页");

    toolbar.appendChild(topButton);
    toolbar.appendChild(homeLink);
    document.body.appendChild(toolbar);
  }

  function updateProgress() {
    if (!progressFill) return;
    var doc = document.documentElement;
    var max = doc.scrollHeight - window.innerHeight;
    var percent = max > 0 ? Math.min(100, Math.max(0, (window.scrollY / max) * 100)) : 0;
    progressFill.style.width = percent.toFixed(2) + "%";
  }

  function maybeAutoLoad() {
    if (!footer) return;
    if (!autoLoad || !next || armed === false || loading || !hasScrolled) return;
    if (window.scrollY <= lastLoadY + 80) return;
    if (!footer) return;
    var rect = footer.getBoundingClientRect();
    if (rect.top < window.innerHeight + 480) loadNext();
  }

  function watchScroll() {
    var scheduled = false;
    function onScroll() {
      hasScrolled = true;
      maybeAutoLoad();
      if (scheduled) return;
      scheduled = true;
      window.requestAnimationFrame(function () {
        scheduled = false;
        updateProgress();
      });
    }
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("wheel", onScroll, { passive: true });
    window.addEventListener("touchmove", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    updateProgress();
  }

  function watchFooter() {
    if (!footer || !("IntersectionObserver" in window)) return;
    var observer = new IntersectionObserver(
      function (entries) {
        var visible = entries.some(function (entry) {
          return entry.isIntersecting;
        });
        if (
          visible &&
          autoLoad &&
          next &&
          armed &&
          !loading &&
          hasScrolled &&
          window.scrollY > lastLoadY + 80
        ) {
          loadNext();
        }
      },
      { rootMargin: "0px 0px 560px 0px" }
    );
    observer.observe(footer);
  }

  function bindKeyboard() {
    document.addEventListener("keydown", function (event) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      var target = event.target;
      if (target && target.closest && target.closest("input, textarea, select, [contenteditable='true']")) {
        return;
      }
      if ((event.key === "n" || event.key === "N") && next && !loading) {
        event.preventDefault();
        loadNext();
      }
    });
  }

  window.addEventListener("popstate", function () {
    if (loadedCount > 0) window.location.reload();
  });

  mountChrome();
  if (hasNeighbor) {
    buildFooter();
  }
  watchScroll();
  watchFooter();
  bindKeyboard();
})();

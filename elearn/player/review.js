/* Preview-only review comments. Loaded only by the preview build. */
(function () {
  "use strict";

  var review = window.COURSE_REVIEW;
  if (!review || !window.COURSE_DATA) return;

  var course = window.COURSE_DATA;
  var storageKey = "one4all-review:" + (review.course_id || course.id || "course");
  var state = loadState();
  var panel = null;

  function loadState() {
    var stored = null;
    try { stored = JSON.parse(localStorage.getItem(storageKey) || "null"); } catch (err) { stored = null; }
    var comments = mergeComments(review.comments || [], stored && stored.comments);
    return {
      author: (stored && stored.author) || "",
      comments: comments
    };
  }

  function mergeComments(base, extra) {
    var byId = {};
    (base || []).concat(extra || []).forEach(function (item) {
      if (!item || !item.id || !item.text) return;
      byId[item.id] = item;
    });
    return Object.keys(byId).map(function (id) { return byId[id]; });
  }

  function persist() {
    try {
      localStorage.setItem(storageKey, JSON.stringify({ author: state.author, comments: state.comments }));
    } catch (err) { /* private mode */ }
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function ensurePanel() {
    if (panel) return panel;
    panel = el("aside", "review-panel");
    panel.id = "review-panel";
    panel.setAttribute("aria-label", "Review comments");
    var title = el("h2", "", "Review");
    var authorLabel = el("label", "", "Your name");
    authorLabel.setAttribute("for", "review-author");
    var author = el("input");
    author.id = "review-author";
    author.type = "text";
    author.value = state.author;
    author.autocomplete = "name";
    author.addEventListener("input", function () {
      state.author = author.value;
      persist();
    });
    var hint = el("p", "review-hint", "Turn on review mode, then click a block or simulation step to pin a comment.");
    var mode = el("button", "", "Review mode");
    mode.type = "button";
    mode.id = "review-mode";
    mode.setAttribute("aria-pressed", "false");
    mode.addEventListener("click", function () {
      var on = mode.getAttribute("aria-pressed") !== "true";
      mode.setAttribute("aria-pressed", on ? "true" : "false");
      document.body.classList.toggle("review-mode", on);
    });
    var download = el("button", "primary", "Download review.json");
    download.type = "button";
    download.id = "review-download";
    download.addEventListener("click", downloadReview);
    var importLabel = el("label", "", "Import review.json");
    importLabel.setAttribute("for", "review-import");
    var importer = el("input");
    importer.id = "review-import";
    importer.type = "file";
    importer.accept = "application/json,.json";
    importer.addEventListener("change", importReview);
    var list = el("ol", "review-list");
    list.id = "review-list";
    panel.appendChild(title);
    panel.appendChild(authorLabel);
    panel.appendChild(author);
    panel.appendChild(hint);
    panel.appendChild(mode);
    panel.appendChild(download);
    panel.appendChild(importLabel);
    panel.appendChild(importer);
    panel.appendChild(list);
    document.body.appendChild(panel);
    var style = el("style");
    style.textContent = [
      ".review-panel{position:fixed;right:0;top:0;bottom:0;width:18rem;overflow:auto;background:#fffdf8;border-left:1px solid #d9d1c3;padding:1rem;z-index:30}",
      ".review-panel label,.review-panel input,.review-panel button{display:block;width:100%;margin:0.35rem 0}",
      ".review-hint{color:#5b6573;font-size:0.9rem}",
      ".review-pin{position:absolute;z-index:5;width:1.4rem;height:1.4rem;border-radius:50%;border:0;background:#c2410c;color:#fff;font-size:0.75rem;padding:0}",
      ".review-pin.resolved{background:#5b6573}",
      ".review-mode [data-block]{cursor:crosshair}",
      "body.review-mode{padding-right:18rem}"
    ].join("");
    document.head.appendChild(style);
    return panel;
  }

  function downloadReview() {
    var payload = {
      version: 1,
      course_id: review.course_id || course.id,
      comments: state.comments
    };
    var blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "review.json";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  function importReview(event) {
    var file = event.target.files && event.target.files[0];
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      try {
        var data = JSON.parse(String(reader.result || ""));
        state.comments = mergeComments(state.comments, data.comments || []);
        persist();
        paint();
      } catch (err) {
        window.alert("That file is not a review.json.");
      }
    };
    reader.readAsText(file);
  }

  function targetFrom(node) {
    var block = node.closest("[data-block]");
    if (!block) return null;
    var stage = node.closest("[data-step]");
    return {
      block: block,
      blockId: block.getAttribute("data-block") || "",
      stepId: stage ? (stage.getAttribute("data-step") || "") : "",
      host: stage || block
    };
  }

  function onClick(event) {
    if (!document.body.classList.contains("review-mode")) return;
    if (event.target.closest("#review-panel")) return;
    var target = targetFrom(event.target);
    if (!target) return;
    event.preventDefault();
    event.stopPropagation();
    var text = window.prompt("Comment");
    if (text == null) return;
    text = String(text).trim();
    if (!text) return;
    var rect = target.host.getBoundingClientRect();
    var comment = {
      id: "c-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 8),
      author: state.author.trim() || "Reviewer",
      text: text,
      created: new Date().toISOString(),
      resolved: false,
      lesson_id: currentLessonId(),
      block_id: target.blockId,
      step_id: target.stepId,
      x: rect.width ? (event.clientX - rect.left) / rect.width : 0,
      y: rect.height ? (event.clientY - rect.top) / rect.height : 0
    };
    state.comments.push(comment);
    persist();
    paint();
  }

  function currentLessonId() {
    var current = document.querySelector("#lesson-nav button[aria-current='page']");
    return current ? (current.getAttribute("data-lesson") || "") : "";
  }

  function paint() {
    ensurePanel();
    document.querySelectorAll(".review-pin").forEach(function (pin) { pin.remove(); });
    var list = document.getElementById("review-list");
    list.textContent = "";
    state.comments.forEach(function (comment, index) {
      var item = el("li");
      var summary = el("p", "", comment.author + ": " + comment.text);
      var meta = el("p", "review-hint", (comment.resolved ? "Resolved" : "Open") + " · " + comment.created);
      var resolve = el("button", "", comment.resolved ? "Reopen" : "Resolve");
      resolve.type = "button";
      resolve.addEventListener("click", function () {
        comment.resolved = !comment.resolved;
        persist();
        paint();
      });
      item.appendChild(summary);
      item.appendChild(meta);
      item.appendChild(resolve);
      list.appendChild(item);
      placePin(comment, index + 1);
    });
  }

  function placePin(comment, number) {
    var host = null;
    if (comment.step_id) {
      host = document.querySelector('[data-step="' + cssEscape(comment.step_id) + '"]');
    }
    if (!host && comment.block_id) {
      host = document.querySelector('[data-block="' + cssEscape(comment.block_id) + '"]');
    }
    if (!host) return;
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    var pin = el("button", "review-pin" + (comment.resolved ? " resolved" : ""), String(number));
    pin.type = "button";
    pin.title = comment.author + ": " + comment.text;
    pin.style.left = (comment.x * 100) + "%";
    pin.style.top = (comment.y * 100) + "%";
    pin.addEventListener("click", function (event) {
      event.stopPropagation();
      var item = document.getElementById("review-list").children[number - 1];
      if (item) item.scrollIntoView({ block: "nearest" });
    });
    host.appendChild(pin);
  }

  function cssEscape(value) {
    if (window.CSS && CSS.escape) return CSS.escape(value);
    return String(value).replace(/"/g, "");
  }

  function boot() {
    ensurePanel();
    document.addEventListener("click", onClick, true);
    paint();
  }

  window.ElearnReview = { refresh: paint };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();

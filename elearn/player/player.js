/* Vanilla course player: lessons, search, quizzes, and Show/Try/Test simulations. */
(function () {
  "use strict";

  var course = window.COURSE_DATA;
  var tracker = window.ElearnTracker.create();
  var state = {
    lessonId: "",
    blockId: "",
    simMode: "",
    simStep: 0,
    quiz: {},
    simResults: {},
    visited: [],
    completed: false,
    passed: false,
    score: null
  };
  var simRuntime = {};
  var showTimer = null;

  function $(id) { return document.getElementById(id); }

  var ALLOWED_TAGS = {
    p: 1, br: 1, strong: 1, em: 1, b: 1, i: 1, u: 1, ul: 1, ol: 1, li: 1,
    h1: 1, h2: 1, h3: 1, h4: 1, h5: 1, h6: 1, blockquote: 1, code: 1, pre: 1,
    span: 1, div: 1, a: 1, table: 1, thead: 1, tbody: 1, tr: 1, th: 1, td: 1
  };

  function safeHref(value) {
    var raw = String(value || "").trim();
    var lower = raw.toLowerCase();
    if (!raw || lower.indexOf("javascript:") === 0 || lower.indexOf("data:") === 0 || lower.indexOf("vbscript:") === 0) {
      return "";
    }
    return raw;
  }

  function sanitizeNode(node, outDoc) {
    if (node.nodeType === 3) return outDoc.createTextNode(node.textContent || "");
    if (node.nodeType !== 1) return null;
    var tag = node.tagName.toLowerCase();
    if (tag === "script" || tag === "style" || tag === "iframe" || tag === "object" || tag === "embed") {
      return null;
    }
    if (!ALLOWED_TAGS[tag]) {
      var frag = outDoc.createDocumentFragment();
      Array.prototype.forEach.call(node.childNodes, function (child) {
        var cleaned = sanitizeNode(child, outDoc);
        if (cleaned) frag.appendChild(cleaned);
      });
      return frag;
    }
    var el = outDoc.createElement(tag);
    if (tag === "a") {
      var href = safeHref(node.getAttribute("href"));
      if (href) el.setAttribute("href", href);
      if (node.getAttribute("title")) el.setAttribute("title", node.getAttribute("title"));
    }
    Array.prototype.forEach.call(node.childNodes, function (child) {
      var cleaned = sanitizeNode(child, outDoc);
      if (cleaned) el.appendChild(cleaned);
    });
    return el;
  }

  function sanitizeHtml(html) {
    var parsed = new DOMParser().parseFromString(String(html || ""), "text/html");
    var wrap = document.createElement("div");
    Array.prototype.forEach.call(parsed.body.childNodes, function (child) {
      var cleaned = sanitizeNode(child, document);
      if (cleaned) wrap.appendChild(cleaned);
    });
    return wrap;
  }

  function stripHtml(html) {
    var parsed = new DOMParser().parseFromString(String(html || ""), "text/html");
    return parsed.body.textContent || "";
  }

  function lessonById(id) {
    return (course.lessons || []).find(function (lesson) { return lesson.id === id; });
  }

  function markVisited(lessonId) {
    if (state.visited.indexOf(lessonId) === -1) state.visited.push(lessonId);
  }

  function persist() {
    tracker.save(state);
  }

  function judgedScores() {
    var scores = [];
    (course.lessons || []).forEach(function (lesson) {
      (lesson.blocks || []).forEach(function (block) {
        if (block.type === "quiz" && state.quiz[block.id] && state.quiz[block.id].percent != null) {
          scores.push(state.quiz[block.id].percent);
        }
        if (block.type === "sim" && state.simResults[block.id] && state.simResults[block.id].percent != null) {
          scores.push(state.simResults[block.id].percent);
        }
      });
    });
    return scores;
  }

  function allJudgedDone() {
    var needed = 0;
    var done = 0;
    (course.lessons || []).forEach(function (lesson) {
      (lesson.blocks || []).forEach(function (block) {
        if (block.type === "quiz") {
          needed += 1;
          if (state.quiz[block.id] && state.quiz[block.id].submitted) done += 1;
        }
        if (block.type === "sim") {
          needed += 1;
          if (state.simResults[block.id] && state.simResults[block.id].finished) done += 1;
        }
      });
    });
    var lessonsSeen = (course.lessons || []).every(function (lesson) {
      return state.visited.indexOf(lesson.id) !== -1;
    });
    return lessonsSeen && done >= needed;
  }

  function recomputeScore() {
    var scores = judgedScores();
    if (!scores.length) {
      state.score = null;
      state.passed = true;
      return;
    }
    var total = scores.reduce(function (a, b) { return a + b; }, 0);
    state.score = Math.round((total / scores.length) * 100) / 100;
    var pass = course.pass_score == null ? 80 : course.pass_score;
    state.passed = state.score >= pass;
  }

  function maybeComplete() {
    recomputeScore();
    if (!allJudgedDone()) {
      persist();
      return;
    }
    state.completed = true;
    persist();
    tracker.complete(state);
    var pill = $("status-pill");
    pill.hidden = false;
    pill.textContent = state.passed ? "Completed · Passed" : "Completed · Not passed";
  }

  function renderNav() {
    var list = $("lesson-nav");
    list.innerHTML = "";
    (course.lessons || []).forEach(function (lesson) {
      var li = document.createElement("li");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = lesson.title;
      btn.setAttribute("data-lesson", lesson.id);
      if (lesson.id === state.lessonId) btn.setAttribute("aria-current", "page");
      btn.addEventListener("click", function () { showLesson(lesson.id); });
      li.appendChild(btn);
      list.appendChild(li);
    });
  }

  function maskApplies(sim, mask, step, index) {
    if ((step.opt_out_masks || []).indexOf(mask.id) !== -1) return false;
    var ids = (sim.steps || []).map(function (item) { return item.id; });
    var start = mask.from_step ? ids.indexOf(mask.from_step) : 0;
    var end = mask.to_step ? ids.indexOf(mask.to_step) : ids.length - 1;
    if (start < 0) start = 0;
    if (end < 0) end = ids.length - 1;
    if (start > end) { var tmp = start; start = end; end = tmp; }
    return index >= start && index <= end;
  }

  function effectiveMasks(sim, step, index) {
    var masks = (step.masks || []).slice();
    (sim.masks || []).forEach(function (mask) {
      if (maskApplies(sim, mask, step, index)) masks.push(mask);
    });
    return masks;
  }

  function drawMasks(stage, img, masks) {
    var old = stage.querySelector("canvas.mask-layer");
    if (old) old.remove();
    if (!masks.length) return;
    var canvas = document.createElement("canvas");
    canvas.className = "mask-layer";
    canvas.setAttribute("aria-hidden", "true");
    var w = img.naturalWidth || img.width;
    var h = img.naturalHeight || img.height;
    canvas.width = w;
    canvas.height = h;
    var ctx = canvas.getContext("2d");
    masks.forEach(function (mask) {
      var x = mask.x, y = mask.y, mw = mask.w, mh = mask.h;
      if (mask.style === "pixelate") {
        var block = Math.max(4, Math.floor(Math.min(mw, mh) / 8) || 4);
        var tmp = document.createElement("canvas");
        tmp.width = Math.max(1, Math.floor(mw / block));
        tmp.height = Math.max(1, Math.floor(mh / block));
        var tctx = tmp.getContext("2d");
        tctx.imageSmoothingEnabled = false;
        tctx.drawImage(img, x, y, mw, mh, 0, 0, tmp.width, tmp.height);
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(tmp, 0, 0, tmp.width, tmp.height, x, y, mw, mh);
      } else {
        ctx.save();
        ctx.beginPath();
        ctx.rect(x, y, mw, mh);
        ctx.clip();
        ctx.filter = "blur(8px)";
        ctx.drawImage(img, 0, 0);
        ctx.restore();
      }
    });
    stage.appendChild(canvas);
  }

  function placeHotspot(stage, img, step, mode) {
    var scaleX = img.clientWidth / (img.naturalWidth || img.clientWidth || 1);
    var scaleY = img.clientHeight / (img.naturalHeight || img.clientHeight || 1);
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "hotspot" + (mode === "show" ? " show-mode" : "");
    btn.style.left = (step.hotspot.x * scaleX) + "px";
    btn.style.top = (step.hotspot.y * scaleY) + "px";
    btn.style.width = (step.hotspot.w * scaleX) + "px";
    btn.style.height = (step.hotspot.h * scaleY) + "px";
    var label = step.caption || ("Step action: " + step.action);
    if (step.field_name) label = step.field_name + ". " + label;
    btn.setAttribute("aria-label", label);
    btn.id = "sim-hotspot";
    stage.appendChild(btn);
    return btn;
  }

  function normalizeAnswer(value) {
    return String(value || "").trim().toLowerCase().replace(/\s+/g, " ");
  }

  function answerMatches(given, accepted) {
    var needle = normalizeAnswer(given);
    if (!needle) return false;
    return (accepted || []).some(function (item) { return normalizeAnswer(item) === needle; });
  }

  function renderSim(block) {
    var wrap = document.createElement("section");
    wrap.className = "block sim-block";
    wrap.setAttribute("data-block", block.id);
    var heading = document.createElement("h2");
    heading.textContent = block.title || "Simulation";
    wrap.appendChild(heading);

    var runtime = simRuntime[block.id] || {
      mode: state.simMode || "",
      step: 0,
      misses: 0,
      results: [],
      startedAt: Date.now(),
      stepStartedAt: Date.now(),
      finished: false
    };
    simRuntime[block.id] = runtime;

    var toolbar = document.createElement("div");
    toolbar.className = "sim-toolbar";
    toolbar.setAttribute("role", "group");
    toolbar.setAttribute("aria-label", "Simulation mode");
    ["show", "try", "test"].forEach(function (mode) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mode-btn";
      btn.id = "mode-" + mode;
      btn.textContent = mode === "show" ? "Show Me" : mode === "try" ? "Try Me" : "Test Me";
      btn.setAttribute("aria-pressed", runtime.mode === mode ? "true" : "false");
      btn.addEventListener("click", function () {
        runtime.mode = mode;
        runtime.step = 0;
        runtime.misses = 0;
        runtime.results = [];
        runtime.finished = false;
        runtime.startedAt = Date.now();
        runtime.stepStartedAt = Date.now();
        state.simMode = mode;
        state.blockId = block.id;
        state.simStep = 0;
        persist();
        showLesson(state.lessonId);
      });
      toolbar.appendChild(btn);
    });
    wrap.appendChild(toolbar);

    if (!runtime.mode) {
      var prompt = document.createElement("p");
      prompt.textContent = "Choose Show Me, Try Me, or Test Me to start.";
      wrap.appendChild(prompt);
      return wrap;
    }

    if (runtime.finished) {
      wrap.appendChild(renderSimResults(block, runtime));
      return wrap;
    }

    var step = block.steps[runtime.step];
    var stage = document.createElement("div");
    stage.className = "sim-stage";
    stage.setAttribute("data-step", step.id);
    var img = document.createElement("img");
    img.src = step.screenshot;
    img.alt = step.caption || ("Simulation step " + (runtime.step + 1));
    stage.appendChild(img);
    wrap.appendChild(stage);

    var caption = document.createElement("p");
    caption.className = "caption";
    caption.id = "sim-caption";
    caption.textContent = step.caption || "";
    wrap.appendChild(caption);

    var live = document.createElement("p");
    live.className = "live";
    live.id = "sim-live";
    live.setAttribute("aria-live", "polite");
    wrap.appendChild(live);

    var hintEl = document.createElement("p");
    hintEl.className = "hint";
    hintEl.id = "sim-hint";
    hintEl.hidden = true;
    wrap.appendChild(hintEl);

    function afterImage() {
      if (!course.masks_burned) {
        drawMasks(stage, img, effectiveMasks(block, step, runtime.step));
      }
      var hotspot = placeHotspot(stage, img, step, runtime.mode);
      if (runtime.mode === "show") {
        runShowMe(block, runtime, stage, img, hotspot, live);
      } else {
        bindTryOrTest(block, runtime, step, hotspot, hintEl, live, wrap, stage);
      }
    }
    if (img.complete) afterImage();
    else img.addEventListener("load", afterImage);
    window.addEventListener("resize", function () {
      var existing = stage.querySelector(".hotspot");
      if (!existing) return;
      var scaleX = img.clientWidth / (img.naturalWidth || img.clientWidth || 1);
      var scaleY = img.clientHeight / (img.naturalHeight || img.clientHeight || 1);
      existing.style.left = (step.hotspot.x * scaleX) + "px";
      existing.style.top = (step.hotspot.y * scaleY) + "px";
      existing.style.width = (step.hotspot.w * scaleX) + "px";
      existing.style.height = (step.hotspot.h * scaleY) + "px";
    });
    return wrap;
  }

  function runShowMe(block, runtime, stage, img, hotspot, live) {
    var step = block.steps[runtime.step];
    var cursor = document.createElement("div");
    cursor.className = "cursor-ghost";
    cursor.setAttribute("aria-hidden", "true");
    cursor.style.left = "8px";
    cursor.style.top = "8px";
    stage.appendChild(cursor);
    var scaleX = img.clientWidth / (img.naturalWidth || img.clientWidth || 1);
    var scaleY = img.clientHeight / (img.naturalHeight || img.clientHeight || 1);
    requestAnimationFrame(function () {
      cursor.style.left = ((step.hotspot.x + step.hotspot.w / 2) * scaleX) + "px";
      cursor.style.top = ((step.hotspot.y + step.hotspot.h / 2) * scaleY) + "px";
    });
    live.textContent = "Show Me: " + (step.caption || "Watch the highlighted action.");
    var next = document.createElement("button");
    next.type = "button";
    next.className = "primary";
    next.id = "sim-continue";
    next.textContent = runtime.step + 1 >= block.steps.length ? "Finish Show Me" : "Continue";
    next.addEventListener("click", function () {
      if (showTimer) { clearTimeout(showTimer); showTimer = null; }
      advanceSim(block, runtime, true, "");
    });
    hotspot.parentNode.parentNode.appendChild(next);
    setTimeout(function () {
      if (!runtime.finished && runtime.mode === "show" && document.getElementById("sim-continue") === next) {
        next.focus();
      }
    }, 900);
    if (showTimer) clearTimeout(showTimer);
    showTimer = setTimeout(function () {
      showTimer = null;
      if (!runtime.finished && runtime.mode === "show" && runtime.step < block.steps.length && document.body.contains(next)) {
        advanceSim(block, runtime, true, "");
      }
    }, 2200);
  }

  function bindTryOrTest(block, runtime, step, hotspot, hintEl, live, wrap, stage) {
    var input = null;
    if (step.action === "type") {
      var form = document.createElement("form");
      form.id = "sim-type-form";
      var label = document.createElement("label");
      label.setAttribute("for", "sim-type-input");
      label.textContent = step.field_name || "Type the answer";
      input = document.createElement("input");
      input.id = "sim-type-input";
      input.className = "type-answer";
      input.type = "text";
      input.autocomplete = "off";
      var submit = document.createElement("button");
      submit.type = "submit";
      submit.className = "primary";
      submit.textContent = "Submit";
      form.appendChild(label);
      form.appendChild(input);
      form.appendChild(submit);
      wrap.appendChild(form);
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        handleAttempt(block, runtime, step, input.value, hintEl, live);
      });
      input.focus();
    }

    function onHotspot(event) {
      if (step.action === "type") {
        if (input) input.focus();
        return;
      }
      if (step.action === "double_click" && event.type === "click" && event.detail < 2 && event.detail !== 0) {
        return;
      }
      if (step.action === "right_click" && event.type === "click") {
        return;
      }
      event.preventDefault();
      handleAttempt(block, runtime, step, step.action, hintEl, live);
    }

    stage.addEventListener("click", function (event) {
      if (runtime.mode === "show" || step.action === "type") return;
      if (event.target === hotspot || hotspot.contains(event.target)) return;
      handleAttempt(block, runtime, step, "miss", hintEl, live, false);
    });
    hotspot.addEventListener("click", onHotspot);
    hotspot.addEventListener("dblclick", function (event) {
      if (step.action === "double_click") {
        event.preventDefault();
        handleAttempt(block, runtime, step, "double_click", hintEl, live);
      }
    });
    hotspot.addEventListener("contextmenu", function (event) {
      if (step.action === "right_click") {
        event.preventDefault();
        handleAttempt(block, runtime, step, "right_click", hintEl, live);
      }
    });
    hotspot.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        if (step.action === "type") {
          if (input) input.focus();
        } else if (step.action === "key") {
          handleAttempt(block, runtime, step, step.key || "Enter", hintEl, live);
        } else {
          handleAttempt(block, runtime, step, step.action, hintEl, live);
        }
      } else if (step.action === "key" && event.key === (step.key || "Enter")) {
        event.preventDefault();
        handleAttempt(block, runtime, step, event.key, hintEl, live);
      } else if (step.action === "right_click" && (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10"))) {
        event.preventDefault();
        handleAttempt(block, runtime, step, "right_click", hintEl, live);
      }
    });
    if (runtime.mode !== "show" && step.action !== "type") hotspot.focus();
  }

  function handleAttempt(block, runtime, step, response, hintEl, live, forceOk) {
    var ok = false;
    if (forceOk === false) ok = false;
    else if (step.action === "type") ok = answerMatches(response, step.accepted_answers || []);
    else if (step.action === "key") ok = !step.key || String(response) === String(step.key) || response === step.action;
    else ok = true;

    tracker.interaction({
      id: block.id + "/" + step.id,
      name: step.caption || step.id,
      interactionType: step.action === "type" ? "fill-in" : "choice",
      success: ok,
      response: response,
      durationMs: Date.now() - runtime.stepStartedAt,
      objectives: step.objectives || []
    });

    if (ok) {
      live.textContent = "Correct.";
      runtime.results.push({ id: step.id, success: true, response: String(response) });
      advanceSim(block, runtime, true, response);
      return;
    }

    runtime.misses += 1;
    if (runtime.mode === "try") {
      hintEl.hidden = false;
      hintEl.textContent = step.hint || "Try the highlighted area.";
      live.textContent = "Not quite. A hint is shown.";
    } else {
      live.textContent = "Incorrect.";
      runtime.results.push({ id: step.id, success: false, response: String(response) });
      advanceSim(block, runtime, false, response);
    }
  }

  function advanceSim(block, runtime, success, response) {
    if (runtime.mode === "show") {
      runtime.results.push({ id: block.steps[runtime.step].id, success: true, response: "show" });
    }
    runtime.step += 1;
    runtime.stepStartedAt = Date.now();
    state.simStep = runtime.step;
    state.blockId = block.id;
    if (runtime.step >= block.steps.length) {
      runtime.finished = true;
      var correct = runtime.results.filter(function (item) { return item.success; }).length;
      var percent = block.steps.length ? Math.round(10000 * correct / block.steps.length) / 100 : 100;
      if (runtime.mode === "test") {
        state.simResults[block.id] = {
          finished: true,
          percent: percent,
          results: runtime.results,
          mode: "test"
        };
      } else {
        state.simResults[block.id] = state.simResults[block.id] || {};
        if (runtime.mode === "try" || runtime.mode === "show") {
          state.simResults[block.id].practiced = true;
          if (!state.simResults[block.id].finished) {
            state.simResults[block.id].finished = runtime.mode !== "test" && !!state.simResults[block.id].finished;
          }
        }
        if (!state.simResults[block.id].finished && runtime.mode !== "test") {
          /* Show/Try practice does not score the sim; Test Me does. */
        }
      }
      maybeComplete();
    } else {
      persist();
    }
    showLesson(state.lessonId);
  }

  function renderSimResults(block, runtime) {
    var box = document.createElement("div");
    box.id = "sim-results";
    var title = document.createElement("h3");
    title.textContent = runtime.mode === "test" ? "Test Me results" : "Simulation complete";
    box.appendChild(title);
    if (runtime.mode === "test") {
      var correct = runtime.results.filter(function (item) { return item.success; }).length;
      var summary = document.createElement("p");
      summary.id = "sim-score";
      summary.textContent = "Score: " + correct + " / " + block.steps.length;
      box.appendChild(summary);
      var table = document.createElement("table");
      table.className = "results-table";
      table.innerHTML = "<thead><tr><th>Step</th><th>Result</th><th>Response</th></tr></thead>";
      var tbody = document.createElement("tbody");
      runtime.results.forEach(function (item, idx) {
        var tr = document.createElement("tr");
        tr.innerHTML = "<td>" + (idx + 1) + "</td><td>" + (item.success ? "Correct" : "Incorrect") + "</td><td></td>";
        tr.lastChild.textContent = item.response;
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      box.appendChild(table);
    } else {
      var p = document.createElement("p");
      p.textContent = "You finished " + (runtime.mode === "show" ? "Show Me" : "Try Me") + ". Use Test Me when you are ready to be scored.";
      box.appendChild(p);
    }
    var again = document.createElement("button");
    again.type = "button";
    again.textContent = "Choose another mode";
    again.addEventListener("click", function () {
      runtime.mode = "";
      runtime.finished = false;
      runtime.step = 0;
      showLesson(state.lessonId);
    });
    box.appendChild(again);
    return box;
  }

  function renderQuiz(block) {
    var wrap = document.createElement("section");
    wrap.className = "block quiz-block";
    wrap.setAttribute("data-block", block.id);
    var heading = document.createElement("h2");
    heading.textContent = block.title || "Quiz";
    wrap.appendChild(heading);
    var saved = state.quiz[block.id] || { answers: {}, submitted: false };
    (block.questions || []).forEach(function (question) {
      var field = document.createElement("fieldset");
      var legend = document.createElement("legend");
      legend.textContent = question.prompt;
      field.appendChild(legend);
      (question.options || []).forEach(function (opt) {
        var row = document.createElement("label");
        row.className = "quiz-option";
        var input = document.createElement("input");
        input.type = question.kind === "multi" ? "checkbox" : "radio";
        input.name = question.id;
        input.value = opt.id;
        input.disabled = !!saved.submitted;
        var chosen = (saved.answers[question.id] || []).indexOf(opt.id) !== -1;
        input.checked = chosen;
        input.addEventListener("change", function () {
          saved.answers[question.id] = saved.answers[question.id] || [];
          if (question.kind === "single") saved.answers[question.id] = [opt.id];
          else if (input.checked) saved.answers[question.id].push(opt.id);
          else saved.answers[question.id] = saved.answers[question.id].filter(function (id) { return id !== opt.id; });
          state.quiz[block.id] = saved;
          persist();
        });
        row.appendChild(input);
        row.appendChild(document.createTextNode(opt.text));
        field.appendChild(row);
        if (saved.submitted && opt.feedback && chosen) {
          var fb = document.createElement("p");
          fb.className = "feedback " + (opt.correct ? "ok" : "bad");
          fb.textContent = opt.feedback;
          field.appendChild(fb);
        }
      });
      wrap.appendChild(field);
    });
    var actions = document.createElement("div");
    actions.className = "quiz-actions";
    if (!saved.submitted) {
      var submit = document.createElement("button");
      submit.type = "button";
      submit.className = "primary";
      submit.id = "quiz-submit";
      submit.textContent = "Submit quiz";
      submit.addEventListener("click", function () {
        var correct = 0;
        (block.questions || []).forEach(function (question) {
          var expected = (question.options || []).filter(function (opt) { return opt.correct; }).map(function (opt) { return opt.id; }).sort().join(",");
          var given = (saved.answers[question.id] || []).slice().sort().join(",");
          var ok = expected === given && expected !== "";
          if (ok) correct += 1;
          tracker.interaction({
            id: block.id + "/" + question.id,
            name: question.prompt,
            interactionType: question.kind === "multi" ? "choice" : "choice",
            success: ok,
            response: (saved.answers[question.id] || []).join("[,]"),
            durationMs: 0,
            objectives: question.objectives || []
          });
        });
        var total = (block.questions || []).length;
        saved.submitted = true;
        saved.percent = total ? Math.round(10000 * correct / total) / 100 : 0;
        var passScore = block.pass_score == null
          ? (course.pass_score == null ? 80 : course.pass_score)
          : block.pass_score;
        saved.passed = saved.percent >= passScore;
        state.quiz[block.id] = saved;
        maybeComplete();
        showLesson(state.lessonId);
      });
      actions.appendChild(submit);
    } else {
      var result = document.createElement("p");
      result.id = "quiz-score";
      result.textContent = "Quiz score: " + saved.percent + "% " + (saved.passed ? "(passed)" : "(not passed)");
      actions.appendChild(result);
    }
    wrap.appendChild(actions);
    return wrap;
  }

  function renderBlock(block) {
    if (block.type === "text") {
      var text = document.createElement("section");
      text.className = "block text-block";
      text.setAttribute("data-block", block.id);
      text.appendChild(sanitizeHtml(block.html || ""));
      return text;
    }
    if (block.type === "image") {
      var fig = document.createElement("figure");
      fig.className = "block image-block";
      fig.setAttribute("data-block", block.id);
      var img = document.createElement("img");
      img.src = block.src;
      img.alt = block.alt || "";
      fig.appendChild(img);
      if (block.caption) {
        var cap = document.createElement("figcaption");
        cap.textContent = block.caption;
        fig.appendChild(cap);
      }
      return fig;
    }
    if (block.type === "video") {
      var videoWrap = document.createElement("section");
      videoWrap.className = "block video-block";
      videoWrap.setAttribute("data-block", block.id);
      var video = document.createElement("video");
      video.controls = true;
      video.src = block.src;
      if (block.poster) video.poster = block.poster;
      if (block.captions) {
        var track = document.createElement("track");
        track.kind = "captions";
        track.src = block.captions;
        track.srclang = course.language || "en";
        track.label = "Captions";
        track.default = true;
        video.appendChild(track);
      }
      videoWrap.appendChild(video);
      return videoWrap;
    }
    if (block.type === "quiz") return renderQuiz(block);
    if (block.type === "sim") return renderSim(block);
    var unknown = document.createElement("p");
    unknown.textContent = "Unsupported block.";
    return unknown;
  }

  function showLesson(lessonId) {
    var lesson = lessonById(lessonId) || course.lessons[0];
    state.lessonId = lesson.id;
    markVisited(lesson.id);
    persist();
    renderNav();
    var article = $("lesson-article");
    article.innerHTML = "";
    var h = document.createElement("h2");
    h.textContent = lesson.title;
    article.appendChild(h);
    (lesson.blocks || []).forEach(function (block) {
      article.appendChild(renderBlock(block));
    });
    var nav = document.createElement("div");
    nav.className = "lesson-nav-row";
    var idx = course.lessons.indexOf(lesson);
    if (idx > 0) {
      var prev = document.createElement("button");
      prev.type = "button";
      prev.textContent = "Previous lesson";
      prev.addEventListener("click", function () { showLesson(course.lessons[idx - 1].id); });
      nav.appendChild(prev);
    }
    if (idx < course.lessons.length - 1) {
      var next = document.createElement("button");
      next.type = "button";
      next.className = "primary";
      next.id = "next-lesson";
      next.textContent = "Next lesson";
      next.addEventListener("click", function () { showLesson(course.lessons[idx + 1].id); });
      nav.appendChild(next);
    }
    article.appendChild(nav);
    $("lesson-main").focus();
    maybeComplete();
    if (window.ElearnReview) window.ElearnReview.refresh();
  }

  function searchableItems() {
    var items = [];
    (course.lessons || []).forEach(function (lesson) {
      items.push({ lessonId: lesson.id, text: lesson.title, label: lesson.title });
      (lesson.blocks || []).forEach(function (block) {
        if (block.type === "text") {
          items.push({ lessonId: lesson.id, text: stripHtml(block.html), label: lesson.title });
        } else if (block.type === "image") {
          items.push({ lessonId: lesson.id, text: (block.alt || "") + " " + (block.caption || ""), label: block.alt || lesson.title });
        } else if (block.type === "quiz") {
          (block.questions || []).forEach(function (q) {
            items.push({ lessonId: lesson.id, text: q.prompt, label: q.prompt });
          });
        } else if (block.type === "sim") {
          (block.steps || []).forEach(function (step) {
            items.push({ lessonId: lesson.id, text: (step.caption || "") + " " + (step.hint || ""), label: step.caption || block.title });
          });
        }
      });
    });
    return items;
  }

  function runSearch(query) {
    var box = $("search-results");
    var list = $("search-list");
    list.innerHTML = "";
    var q = (query || "").trim().toLowerCase();
    if (!q) {
      box.hidden = true;
      return;
    }
    var hits = searchableItems().filter(function (item) {
      return (item.text || "").toLowerCase().indexOf(q) !== -1;
    });
    hits.slice(0, 20).forEach(function (item) {
      var li = document.createElement("li");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = item.label;
      btn.addEventListener("click", function () { showLesson(item.lessonId); });
      li.appendChild(btn);
      list.appendChild(li);
    });
    box.hidden = false;
  }

  function boot(saved) {
    document.documentElement.lang = course.language || "en";
    $("course-title").textContent = course.title;
    document.title = course.title;
    if (saved) {
      state.lessonId = saved.lessonId || state.lessonId;
      state.blockId = saved.blockId || "";
      state.simMode = saved.simMode || "";
      state.simStep = saved.simStep || 0;
      state.quiz = saved.quiz || {};
      state.simResults = saved.simResults || {};
      state.visited = saved.visited || [];
      state.completed = !!saved.completed;
      state.passed = !!saved.passed;
      state.score = saved.score;
    }
    $("search-form").addEventListener("submit", function (event) {
      event.preventDefault();
      runSearch($("search-input").value);
    });
    $("search-input").addEventListener("input", function () {
      runSearch($("search-input").value);
    });
    showLesson(state.lessonId || course.lessons[0].id);
    window.addEventListener("pagehide", function () { tracker.finish(state); });
  }

  if (!course) {
    $("course-title").textContent = "Course data missing";
    return;
  }

  tracker.init().then(boot).catch(function (err) {
    $("course-title").textContent = "Could not start tracking";
    console.error(err);
  });
})();

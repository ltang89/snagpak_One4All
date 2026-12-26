/* Tracking adapters: none, SCORM 1.2, SCORM 2004, and cmi5. */
(function (global) {
  "use strict";

  var SCORM12_LIMIT = 4096;
  var SCORM2004_LIMIT = 64000;

  function findApi(name) {
    var win = global;
    for (var i = 0; i < 10 && win; i++) {
      try {
        if (win[name]) return win[name];
      } catch (err) { /* cross-origin parent */ }
      if (win.parent && win.parent !== win) win = win.parent;
      else break;
    }
    try {
      if (global.opener && global.opener[name]) return global.opener[name];
    } catch (err2) { /* ignore */ }
    return null;
  }

  function compactQuiz(quiz) {
    var out = {};
    Object.keys(quiz || {}).forEach(function (key) {
      var item = quiz[key] || {};
      out[key] = {
        s: item.submitted ? 1 : 0,
        p: item.percent == null ? "" : item.percent,
        a: item.answers || {}
      };
    });
    return out;
  }

  function compactSim(results) {
    var out = {};
    Object.keys(results || {}).forEach(function (key) {
      var item = results[key] || {};
      out[key] = {
        f: item.finished ? 1 : 0,
        p: item.percent == null ? "" : item.percent,
        m: item.mode || ""
      };
    });
    return out;
  }

  function compactEncode(state, limit) {
    var payload = {
      v: 1,
      l: state.lessonId || "",
      b: state.blockId || "",
      m: state.simMode || "",
      s: state.simStep || 0,
      q: state.quiz || {},
      r: state.simResults || {},
      d: state.visited || [],
      c: state.completed ? 1 : 0,
      p: state.passed ? 1 : 0,
      n: state.score == null ? "" : state.score
    };
    var text = JSON.stringify(payload);
    if (limit == null || text.length <= limit) return text;
    payload.q = compactQuiz(state.quiz);
    payload.r = compactSim(state.simResults);
    text = JSON.stringify(payload);
    if (text.length <= limit) return text;
    payload.d = (state.visited || []).length;
    payload.q = {};
    Object.keys(state.quiz || {}).forEach(function (key) {
      payload.q[key] = (state.quiz[key] && state.quiz[key].percent) || 0;
    });
    payload.r = {};
    Object.keys(state.simResults || {}).forEach(function (key) {
      payload.r[key] = (state.simResults[key] && state.simResults[key].percent) || 0;
    });
    text = JSON.stringify(payload);
    if (text.length <= limit) return text;
    return JSON.stringify({
      v: 1,
      l: state.lessonId || "",
      c: state.completed ? 1 : 0,
      p: state.passed ? 1 : 0,
      n: state.score == null ? "" : state.score
    });
  }

  function compactDecode(text) {
    if (!text) return null;
    try {
      var data = JSON.parse(text);
      return {
        lessonId: data.l || "",
        blockId: data.b || "",
        simMode: data.m || "",
        simStep: data.s || 0,
        quiz: data.q || {},
        simResults: data.r || {},
        visited: Array.isArray(data.d) ? data.d : [],
        completed: !!data.c,
        passed: !!data.p,
        score: data.n === "" || data.n == null ? null : Number(data.n)
      };
    } catch (err) {
      return null;
    }
  }

  function NoneTracker() {}
  NoneTracker.prototype.init = function () { return Promise.resolve(null); };
  NoneTracker.prototype.save = function () { return Promise.resolve(); };
  NoneTracker.prototype.complete = function () { return Promise.resolve(); };
  NoneTracker.prototype.interaction = function () { return Promise.resolve(); };
  NoneTracker.prototype.finish = function () { return Promise.resolve(); };

  function Scorm12Tracker() {
    this.api = findApi("API");
    this.started = false;
  }
  Scorm12Tracker.prototype.init = function () {
    if (!this.api) return Promise.resolve(null);
    this.api.LMSInitialize("");
    this.started = true;
    var status = this.api.LMSGetValue("cmi.core.lesson_status");
    if (!status || status === "not attempted") {
      this.api.LMSSetValue("cmi.core.lesson_status", "incomplete");
    }
    var suspend = this.api.LMSGetValue("cmi.suspend_data") || "";
    var location = this.api.LMSGetValue("cmi.core.lesson_location") || "";
    this.api.LMSCommit("");
    var state = compactDecode(suspend) || {};
    if (location && !state.lessonId) state.lessonId = location;
    return Promise.resolve(state);
  };
  Scorm12Tracker.prototype.save = function (state) {
    if (!this.started) return Promise.resolve();
    var encoded = compactEncode(state, SCORM12_LIMIT);
    this.api.LMSSetValue("cmi.suspend_data", encoded);
    this.api.LMSSetValue("cmi.core.lesson_location", state.lessonId || "");
    if (state.score != null) {
      this.api.LMSSetValue("cmi.core.score.raw", String(state.score));
      this.api.LMSSetValue("cmi.core.score.min", "0");
      this.api.LMSSetValue("cmi.core.score.max", "100");
    }
    this.api.LMSCommit("");
    return Promise.resolve();
  };
  Scorm12Tracker.prototype.complete = function (state) {
    if (!this.started) return Promise.resolve();
    this.save(state);
    var status = state.passed ? "passed" : (state.score != null ? "failed" : "completed");
    if (state.score == null) status = "completed";
    this.api.LMSSetValue("cmi.core.lesson_status", status);
    this.api.LMSSetValue("cmi.core.exit", "suspend");
    this.api.LMSCommit("");
    return Promise.resolve();
  };
  Scorm12Tracker.prototype.interaction = function () { return Promise.resolve(); };
  Scorm12Tracker.prototype.finish = function (state) {
    if (!this.started) return Promise.resolve();
    this.save(state);
    this.api.LMSFinish("");
    this.started = false;
    return Promise.resolve();
  };

  function Scorm2004Tracker() {
    this.api = findApi("API_1484_11");
    this.started = false;
  }
  Scorm2004Tracker.prototype.init = function () {
    if (!this.api) return Promise.resolve(null);
    this.api.Initialize("");
    this.started = true;
    var completion = this.api.GetValue("cmi.completion_status");
    if (!completion || completion === "unknown" || completion === "not attempted") {
      this.api.SetValue("cmi.completion_status", "incomplete");
    }
    var suspend = this.api.GetValue("cmi.suspend_data") || "";
    var location = this.api.GetValue("cmi.location") || "";
    this.api.Commit("");
    var state = compactDecode(suspend) || {};
    if (location && !state.lessonId) state.lessonId = location;
    return Promise.resolve(state);
  };
  Scorm2004Tracker.prototype.save = function (state) {
    if (!this.started) return Promise.resolve();
    this.api.SetValue("cmi.suspend_data", compactEncode(state, SCORM2004_LIMIT));
    this.api.SetValue("cmi.location", state.lessonId || "");
    if (state.score != null) {
      var scaled = Math.max(0, Math.min(1, Number(state.score) / 100));
      this.api.SetValue("cmi.score.raw", String(state.score));
      this.api.SetValue("cmi.score.min", "0");
      this.api.SetValue("cmi.score.max", "100");
      this.api.SetValue("cmi.score.scaled", String(scaled));
    }
    this.api.Commit("");
    return Promise.resolve();
  };
  Scorm2004Tracker.prototype.complete = function (state) {
    if (!this.started) return Promise.resolve();
    this.save(state);
    this.api.SetValue("cmi.completion_status", "completed");
    this.api.SetValue("cmi.success_status", state.passed ? "passed" : "failed");
    this.api.SetValue("cmi.progress_measure", "1");
    this.api.SetValue("cmi.exit", "suspend");
    this.api.Commit("");
    return Promise.resolve();
  };
  Scorm2004Tracker.prototype.interaction = function () { return Promise.resolve(); };
  Scorm2004Tracker.prototype.finish = function (state) {
    if (!this.started) return Promise.resolve();
    this.save(state);
    this.api.Terminate("");
    this.started = false;
    return Promise.resolve();
  };

  function uuid() {
    if (global.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
      var r = Math.random() * 16 | 0;
      var v = c === "x" ? r : (r & 0x3 | 0x8);
      return v.toString(16);
    });
  }

  function isoDuration(ms) {
    var seconds = Math.max(0, ms) / 1000;
    return "PT" + seconds.toFixed(2) + "S";
  }

  function queryParams() {
    var params = {};
    var search = global.location.search.replace(/^\?/, "");
    if (!search) return params;
    search.split("&").forEach(function (pair) {
      var idx = pair.indexOf("=");
      var key = decodeURIComponent(idx >= 0 ? pair.slice(0, idx) : pair);
      var value = decodeURIComponent(idx >= 0 ? pair.slice(idx + 1) : "");
      params[key] = value;
    });
    return params;
  }

  function Cmi5Tracker() {
    this.params = queryParams();
    this.ready = !!(this.params.endpoint && this.params.fetch && this.params.actor);
    this.auth = "";
    this.actor = null;
    this.launchData = null;
    this.startedAt = 0;
    this.initialized = false;
    this.terminated = false;
    this.completedSent = false;
    this.passedSent = false;
    this.failedSent = false;
  }

  Cmi5Tracker.prototype._headers = function (extra) {
    var headers = {
      "Authorization": "Basic " + this.auth,
      "X-Experience-API-Version": "1.0.3"
    };
    if (extra) {
      Object.keys(extra).forEach(function (key) { headers[key] = extra[key]; });
    }
    return headers;
  };

  Cmi5Tracker.prototype._endpoint = function (path) {
    var base = this.params.endpoint;
    if (base.slice(-1) !== "/") base += "/";
    return base + path.replace(/^\//, "");
  };

  Cmi5Tracker.prototype._stateUrl = function (stateId) {
    var url = this._endpoint("activities/state")
      + "?stateId=" + encodeURIComponent(stateId)
      + "&activityId=" + encodeURIComponent(this.params.activityId)
      + "&agent=" + encodeURIComponent(JSON.stringify(this.actor))
      + "&registration=" + encodeURIComponent(this.params.registration);
    return url;
  };

  Cmi5Tracker.prototype._context = function (defined, moveon) {
    var template = (this.launchData && this.launchData.contextTemplate) || {};
    var context = JSON.parse(JSON.stringify(template));
    context.registration = this.params.registration;
    context.extensions = context.extensions || {};
    context.contextActivities = context.contextActivities || {};
    if (defined) {
      var cats = context.contextActivities.category || [];
      cats = cats.filter(function (item) {
        return item.id !== "https://w3id.org/xapi/cmi5/context/categories/cmi5"
          && item.id !== "https://w3id.org/xapi/cmi5/context/categories/moveon";
      });
      cats.push({ id: "https://w3id.org/xapi/cmi5/context/categories/cmi5" });
      if (moveon) cats.push({ id: "https://w3id.org/xapi/cmi5/context/categories/moveon" });
      context.contextActivities.category = cats;
    } else if (context.contextActivities.category) {
      context.contextActivities.category = context.contextActivities.category.filter(function (item) {
        return item.id !== "https://w3id.org/xapi/cmi5/context/categories/cmi5";
      });
    }
    return context;
  };

  Cmi5Tracker.prototype._statement = function (verbId, verbDisplay, extras) {
    var stmt = {
      id: uuid(),
      actor: this.actor,
      verb: { id: verbId, display: { en: verbDisplay } },
      object: {
        objectType: "Activity",
        id: this.params.activityId
      },
      timestamp: new Date().toISOString()
    };
    extras = extras || {};
    if (extras.object) stmt.object = extras.object;
    if (extras.result) stmt.result = extras.result;
    stmt.context = extras.context;
    return stmt;
  };

    Cmi5Tracker.prototype._postStatement = function (stmt, keepalive) {
    var self = this;
    return fetch(self._endpoint("statements"), {
      method: "POST",
      headers: self._headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(stmt),
      keepalive: !!keepalive
    }).then(function (res) {
      if (!res.ok) throw new Error("statement failed: " + res.status);
      return res;
    });
  };

  Cmi5Tracker.prototype.init = function () {
    var self = this;
    if (!self.ready) return Promise.resolve(null);
    self.actor = JSON.parse(self.params.actor);
    self.startedAt = Date.now();
    return fetch(self.params.fetch, { method: "POST" })
      .then(function (res) { return res.json(); })
      .then(function (body) {
        if (!body || body["error-code"] || !body["auth-token"]) {
          throw new Error("cmi5 fetch failed");
        }
        self.auth = body["auth-token"];
        return fetch(self._stateUrl("LMS.LaunchData"), { headers: self._headers() });
      })
      .then(function (res) { return res.json(); })
      .then(function (launchData) {
        self.launchData = launchData;
        var agent = encodeURIComponent(JSON.stringify(self.actor));
        var prefUrl = self._endpoint("agents/profile")
          + "?profileId=cmi5LearnerPreferences&agent=" + agent;
        return fetch(prefUrl, { headers: self._headers() }).catch(function () { return null; });
      })
      .then(function () {
        return fetch(self._stateUrl("elearn.progress"), { headers: self._headers() })
          .then(function (res) { return res.ok ? res.json() : null; })
          .catch(function () { return null; });
      })
      .then(function (saved) {
        var stmt = self._statement(
          "http://adlnet.gov/expapi/verbs/initialized",
          "initialized",
          { context: self._context(true, false) }
        );
        return self._postStatement(stmt).then(function () {
          self.initialized = true;
          if (saved && saved.suspend) return compactDecode(saved.suspend) || saved;
          return saved;
        });
      });
  };

  Cmi5Tracker.prototype.save = function (state) {
    var self = this;
    if (!self.initialized) return Promise.resolve();
    return fetch(self._stateUrl("elearn.progress"), {
      method: "PUT",
      headers: self._headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ suspend: compactEncode(state) }),
      keepalive: true
    }).then(function () { return null; });
  };

  Cmi5Tracker.prototype.interaction = function (detail) {
    var self = this;
    if (!self.initialized || self.terminated) return Promise.resolve();
    if (self.launchData && self.launchData.launchMode && self.launchData.launchMode !== "Normal") {
      return Promise.resolve();
    }
    var objectId = self.params.activityId.replace(/\/$/, "") + "/interactions/" + detail.id;
    var stmt = self._statement(
      "http://adlnet.gov/expapi/verbs/answered",
      "answered",
      {
        object: {
          objectType: "Activity",
          id: objectId,
          definition: {
            type: "http://adlnet.gov/expapi/activities/cmi.interaction",
            interactionType: detail.interactionType || "other",
            name: { en: detail.name || detail.id }
          }
        },
        result: {
          success: !!detail.success,
          response: detail.response == null ? "" : String(detail.response),
          duration: isoDuration(detail.durationMs || 0)
        },
        context: self._objectiveContext(detail.objectives)
      }
    );
    return self._postStatement(stmt);
  };

  Cmi5Tracker.prototype._objectiveContext = function (objectives) {
    var context = this._context(false, false);
    if (!objectives || !objectives.length) return context;
    context.contextActivities = context.contextActivities || {};
    context.contextActivities.other = objectives.map(function (id) {
      return {
        objectType: "Activity",
        id: "https://one4all.local/objectives/" + id,
        definition: { type: "http://adlnet.gov/expapi/activities/objective" }
      };
    });
    return context;
  };

  Cmi5Tracker.prototype.complete = function (state) {
    var self = this;
    if (!self.initialized || self.terminated) return Promise.resolve();
    var mode = (self.launchData && self.launchData.launchMode) || "Normal";
    if (mode !== "Normal") return self.save(state);
    var duration = isoDuration(Date.now() - self.startedAt);
    var chain = self.save(state);
    var moveOn = (self.launchData && self.launchData.moveOn) || "CompletedAndPassed";
    if (moveOn === "NotApplicable") {
      return chain;
    }
    if (!self.completedSent) {
      self.completedSent = true;
      chain = chain.then(function () {
        return self._postStatement(self._statement(
          "http://adlnet.gov/expapi/verbs/completed",
          "completed",
          {
            result: { completion: true, duration: duration },
            context: self._context(true, true)
          }
        ));
      });
    }
    var mastery = self.launchData && self.launchData.masteryScore;
    var scaled = state.score == null ? null : Number(state.score) / 100;
    var passed = state.passed;
    if (mastery != null && scaled != null) passed = scaled >= Number(mastery);
    var sendPassFail = moveOn === "Passed" || moveOn === "CompletedAndPassed" || moveOn === "CompletedOrPassed";
    if (sendPassFail && passed && !self.passedSent && !self.failedSent) {
      self.passedSent = true;
      chain = chain.then(function () {
        var result = { success: true, duration: duration };
        if (scaled != null) result.score = { scaled: scaled, raw: state.score, min: 0, max: 100 };
        var context = self._context(true, true);
        if (mastery != null) {
          context.extensions = context.extensions || {};
          context.extensions["https://w3id.org/xapi/cmi5/context/extensions/masteryscore"] = mastery;
        }
        return self._postStatement(self._statement(
          "http://adlnet.gov/expapi/verbs/passed",
          "passed",
          { result: result, context: context }
        ));
      });
    } else if (sendPassFail && !passed && state.score != null && !self.failedSent && !self.passedSent) {
      self.failedSent = true;
      chain = chain.then(function () {
        var result = { success: false, duration: duration };
        if (scaled != null) result.score = { scaled: scaled, raw: state.score, min: 0, max: 100 };
        var context = self._context(true, true);
        if (mastery != null) {
          context.extensions = context.extensions || {};
          context.extensions["https://w3id.org/xapi/cmi5/context/extensions/masteryscore"] = mastery;
        }
        return self._postStatement(self._statement(
          "http://adlnet.gov/expapi/verbs/failed",
          "failed",
          { result: result, context: context }
        ));
      });
    }
    return chain;
  };

  Cmi5Tracker.prototype.finish = function (state) {
    var self = this;
    if (!self.initialized || self.terminated) return Promise.resolve();
    var terminated = self._postStatement(self._statement(
      "http://adlnet.gov/expapi/verbs/terminated",
      "terminated",
      {
        result: { duration: isoDuration(Date.now() - self.startedAt) },
        context: self._context(true, false)
      }
    ), true);
    self.terminated = true;
    self.save(state);
    return terminated.then(function () {
      var returnURL = self.launchData && self.launchData.returnURL;
      if (returnURL) global.location = returnURL;
    });
  };

  function createTracker() {
    var params = queryParams();
    if (params.endpoint && params.fetch) return new Cmi5Tracker();
    if (findApi("API_1484_11")) return new Scorm2004Tracker();
    if (findApi("API")) return new Scorm12Tracker();
    return new NoneTracker();
  }

  global.ElearnTracker = {
    create: createTracker,
    compactEncode: compactEncode,
    compactDecode: compactDecode,
    SCORM12_LIMIT: SCORM12_LIMIT,
    SCORM2004_LIMIT: SCORM2004_LIMIT
  };
})(window);

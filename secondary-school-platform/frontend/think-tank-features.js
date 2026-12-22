/* Think Tank shared features, injected site-wide by backend/app.py:
   day/night toggle (localStorage 'tt-theme', else prefers-color-scheme),
   Notification Centre bell + badge, global search, bookmarks (saved
   topics), Continue Learning and the weak-topic coach. On admin pages the
   bell becomes a broadcast composer (admin API enforces authorisation). */
(function () {
  "use strict";
  if (window.__ttFeatures) return;
  window.__ttFeatures = true;
  var THEME_KEY = "tt-theme";
  var isAdmin = location.pathname.indexOf("/admin") === 0;

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function cookie(name) {
    var match = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return match ? decodeURIComponent(match[1]) : "";
  }
  function api(path, options) {
    options = options || {};
    options.credentials = "same-origin";
    options.headers = options.headers || {};
    var csrf = cookie(isAdmin ? "learnwise_admin_csrf" : "learnwise_csrf");
    if (csrf && options.method && options.method !== "GET") {
      options.headers["X-CSRF-Token"] = csrf;
    }
    if (options.body) options.headers["Content-Type"] = "application/json";
    return fetch(path, options).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        return { ok: r.ok, status: r.status, data: data };
      });
    });
  }

  /* --- Day / night ---------------------------------------------------- */
  function currentTheme() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }
  function applyTheme(theme, persist) {
    document.documentElement.dataset.theme = theme;
    document.documentElement.classList.toggle("tt-dark", theme === "dark");
    document.documentElement.classList.toggle("tt-light", theme === "light");
    document.documentElement.style.colorScheme = theme;
    if (persist) {
      try { localStorage.setItem(THEME_KEY, theme); } catch (e) { /* session only */ }
    }
    var btn = document.getElementById("ttThemeToggle");
    if (btn) {
      btn.textContent = theme === "dark" ? "☀️" : "🌙";
      btn.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
      btn.title = theme === "dark" ? "Switch to day mode" : "Switch to night mode";
      btn.setAttribute("aria-label", btn.title);
    }
  }
  if (window.matchMedia) {
    var media = matchMedia("(prefers-color-scheme: dark)");
    var onSystemChange = function (event) {
      var stored = null;
      try { stored = localStorage.getItem(THEME_KEY); } catch (e) { /* ignore */ }
      if (stored !== "dark" && stored !== "light") {
        applyTheme(event.matches ? "dark" : "light", false);
      }
    };
    if (media.addEventListener) media.addEventListener("change", onSystemChange);
  }

  /* --- Toolbar + panel -------------------------------------------------- */
  var tools = document.createElement("span");
  tools.className = "tt-tools";
  tools.innerHTML =
    '<button type="button" class="tt-tool" id="ttThemeToggle">🌙</button>' +
    '<button type="button" class="tt-tool" id="ttSearchBtn" title="Search topics and subjects" aria-label="Search topics and subjects">🔍</button>' +
    (isAdmin ? "" :
      '<button type="button" class="tt-tool" id="ttSavedBtn" title="Bookmarks, continue learning and coach" aria-label="Bookmarks, continue learning and coach">🔖</button>') +
    '<button type="button" class="tt-tool" id="ttBellBtn" title="' +
      (isAdmin ? "Broadcast to all students" : "Notifications") + '" aria-label="' +
      (isAdmin ? "Broadcast to all students" : "Notifications") + '">' +
      (isAdmin ? "📣" : "🔔") + '<span class="tt-badge" id="ttBellBadge" hidden></span></button>';
  var host = document.querySelector(".topright") ||
    document.querySelector(".topbar") || document.querySelector("header.top") ||
    document.querySelector("header");
  if (host) host.appendChild(tools);
  else { tools.classList.add("tt-fixed"); document.body.appendChild(tools); }

  var panel = document.createElement("section");
  panel.className = "tt-panel";
  panel.id = "ttPanel";
  panel.hidden = true;
  panel.setAttribute("aria-live", "polite");
  document.body.appendChild(panel);
  var openKind = null;
  function showPanel(kind, html) {
    if (openKind === kind && !panel.hidden) { panel.hidden = true; openKind = null; return false; }
    openKind = kind;
    panel.innerHTML = html;
    panel.hidden = false;
    return true;
  }
  document.addEventListener("click", function (event) {
    if (!panel.hidden && !panel.contains(event.target) && !tools.contains(event.target)) {
      panel.hidden = true; openKind = null;
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { panel.hidden = true; openKind = null; }
  });

  applyTheme(currentTheme(), false);
  document.getElementById("ttThemeToggle").addEventListener("click", function () {
    applyTheme(currentTheme() === "dark" ? "light" : "dark", true);
  });

  /* --- Global search ---------------------------------------------------- */
  document.getElementById("ttSearchBtn").addEventListener("click", function () {
    if (!showPanel("search",
      "<h2>Search Think Tank</h2><p>Find topics and subjects.</p>" +
      '<input class="tt-search" id="ttSearchInput" type="search" ' +
      'placeholder="e.g. quadratic, cells, English…" aria-label="Search topics and subjects">' +
      '<div id="ttSearchResults"></div>')) return;
    var input = document.getElementById("ttSearchInput");
    var results = document.getElementById("ttSearchResults");
    input.focus();
    var timer = null;
    input.addEventListener("input", function () {
      clearTimeout(timer);
      var query = input.value.trim();
      if (query.length < 2) { results.innerHTML = ""; return; }
      timer = setTimeout(function () {
        api("/api/v1/search?q=" + encodeURIComponent(query)).then(function (res) {
          if (!res.ok) { results.innerHTML = "<p>Search is unavailable right now.</p>"; return; }
          var html = "";
          (res.data.subjects || []).forEach(function (s) {
            html += '<a class="tt-item" href="' + esc(s.url) + '"><b>📚 ' + esc(s.name) +
              "</b><span>Subject</span></a>";
          });
          (res.data.topics || []).forEach(function (t) {
            html += '<a class="tt-item" href="' + esc(t.url) + '"><b>' + esc(t.title) +
              "</b><span>" + esc(t.subject) +
              (t.class_level ? " · " + esc(t.class_level) : "") + "</span></a>";
          });
          results.innerHTML = html || "<p>No topics or subjects matched. Try another word.</p>";
        }).catch(function () { results.innerHTML = "<p>Search is unavailable right now.</p>"; });
      }, 250);
    });
  });

  /* --- Bookmarks + Continue Learning + weak-topic coach ----------------- */
  var savedBtn = document.getElementById("ttSavedBtn");
  if (savedBtn) savedBtn.addEventListener("click", function () {
    if (!showPanel("saved",
      "<h2>Your learning</h2><div id=\"ttContinue\"><p>Loading…</p></div>" +
      "<h3>🔖 Bookmarked topics</h3><div id=\"ttBookmarks\"><p>Loading…</p></div>" +
      "<h3>🎯 Weak-topic coach</h3><div id=\"ttCoach\"><p>Loading…</p></div>")) return;
    var signedOut = '<p><a href="/account.html">Sign in</a> to use this.</p>';
    api("/api/v1/student/continue-learning").then(function (res) {
      var box = document.getElementById("ttContinue");
      if (!box) return;
      if (!res.ok) { box.innerHTML = signedOut; return; }
      var resume = res.data.resume;
      box.innerHTML = resume
        ? "<h3>▶️ Continue learning</h3>" +
          '<a class="tt-item" href="' + esc(resume.url) + '"><b>' + esc(resume.title) +
          "</b><span>" + esc(resume.subject || "") +
          (resume.completed ? " · completed — revise it" : " · pick up where you left off") +
          "</span></a>"
        : "<h3>▶️ Continue learning</h3><p>Open a lesson or take a test and it will appear here.</p>";
    }).catch(function () { /* panel keeps its loading text */ });
    api("/api/v1/student/saved-lessons").then(function (res) {
      var box = document.getElementById("ttBookmarks");
      if (!box) return;
      if (!res.ok) { box.innerHTML = signedOut; return; }
      var items = res.data.items || [];
      box.innerHTML = items.length ? items.map(function (item) {
        return '<div class="tt-row"><a class="tt-item" href="/lesson.html?topic=' +
          esc(item.topic_id) + '"><b>' + esc(item.title) + "</b><span>" +
          esc(item.subject) + " · " + esc(item.class_level) + "</span></a>" +
          '<button type="button" class="tt-btn" data-unbookmark="' + esc(item.topic_id) +
          '" aria-label="Remove bookmark">✕</button></div>';
      }).join("") : "<p>No bookmarks yet. Open a lesson and tap 🔖 Bookmark this lesson.</p>";
      box.querySelectorAll("[data-unbookmark]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          api("/api/v1/student/saved-lessons/" + btn.dataset.unbookmark,
            { method: "DELETE" }).then(function () { savedBtn.click(); savedBtn.click(); });
        });
      });
    }).catch(function () { /* ignore */ });
    api("/api/v1/student/weak-topics").then(function (res) {
      var box = document.getElementById("ttCoach");
      if (!box) return;
      if (!res.ok) { box.innerHTML = signedOut; return; }
      var html = "<p>" + esc(res.data.message) + "</p>";
      (res.data.weak_topics || []).forEach(function (t) {
        html += '<a class="tt-item" href="' + esc(t.url) + '"><b>' + esc(t.title) +
          "</b><span>" + esc(t.subject) + " · practice accuracy " + esc(t.accuracy) +
          "% — " + esc(t.advice) + "</span></a>";
      });
      (res.data.weak_subjects || []).forEach(function (s) {
        html += "<p><b>" + esc(s.subject) + "</b> — average " + esc(s.average) +
          "% across " + esc(s.attempts) + " test(s). Try:</p>";
        (s.recommended_topics || []).forEach(function (t) {
          html += '<a class="tt-item" href="' + esc(t.url) + '"><b>' + esc(t.title) +
            "</b><span>" + esc(t.class_level) + (t.completed ? " · revise" : "") + "</span></a>";
        });
      });
      box.innerHTML = html;
    }).catch(function () { /* ignore */ });
  });

  /* Bookmark toggle on a lesson page (?topic=<id>) */
  var topicId = new URLSearchParams(location.search).get("topic");
  if (!isAdmin && topicId && /lesson/.test(location.pathname)) {
    var bookmarkBtn = document.createElement("button");
    bookmarkBtn.type = "button";
    bookmarkBtn.className = "tt-btn";
    bookmarkBtn.textContent = "🔖 Bookmark this lesson";
    bookmarkBtn.style.margin = "10px 0";
    var anchor = document.querySelector("main .card, main, body");
    if (anchor) anchor.appendChild(bookmarkBtn);
    var refreshBookmark = function () {
      api("/api/v1/student/saved-lessons").then(function (res) {
        if (!res.ok) return;
        var saved = (res.data.items || []).some(function (i) { return i.topic_id === topicId; });
        bookmarkBtn.textContent = saved ? "🔖 Bookmarked — tap to remove" : "🔖 Bookmark this lesson";
        bookmarkBtn.setAttribute("aria-pressed", saved ? "true" : "false");
      }).catch(function () { /* signed out */ });
    };
    bookmarkBtn.addEventListener("click", function () {
      api("/api/v1/student/saved-lessons/" + encodeURIComponent(topicId) + "/toggle",
        { method: "POST", body: "{}" }).then(function (res) {
          if (res.status === 401) { location.href = "/account.html"; return; }
          refreshBookmark();
        });
    });
    if (cookie("learnwise_csrf")) refreshBookmark();
  }

  /* --- Notification Centre (student) ------------------------------------ */
  function setBadge(count) {
    var badge = document.getElementById("ttBellBadge");
    if (!badge) return;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count || "");
  }
  function loadBadge() {
    if (isAdmin || !cookie("learnwise_csrf")) return;
    api("/api/v1/student/notifications?limit=1").then(function (res) {
      if (res.ok) setBadge(res.data.unread_count);
    }).catch(function () { /* offline */ });
  }
  loadBadge();

  document.getElementById("ttBellBtn").addEventListener("click", function () {
    if (isAdmin) return openBroadcast();
    if (!showPanel("notifications",
      '<div class="tt-row"><h2>🔔 Notifications</h2>' +
      '<button type="button" class="tt-btn" id="ttMarkAll">Mark all read</button></div>' +
      '<label class="tt-switch"><input type="checkbox" id="ttNotifToggle"> ' +
      "Notifications on</label><p id=\"ttNotifHint\"></p>" +
      '<div id="ttNotifList"><p>Loading…</p></div>')) return;
    var list = document.getElementById("ttNotifList");
    var toggle = document.getElementById("ttNotifToggle");
    var hint = document.getElementById("ttNotifHint");
    api("/api/v1/student/notifications").then(function (res) {
      if (!res.ok) {
        list.innerHTML = '<p><a href="/account.html">Sign in</a> to see your notifications.</p>';
        toggle.disabled = true;
        return;
      }
      toggle.checked = res.data.notifications_enabled !== false;
      hint.textContent = toggle.checked
        ? "Announcements from Think Tank will appear here."
        : "Off — new announcements will not be delivered to you.";
      setBadge(res.data.unread_count);
      var items = res.data.items || [];
      list.innerHTML = items.length ? items.map(function (n) {
        return '<button type="button" class="tt-item' + (n.read ? "" : " tt-unread") +
          '" data-notif="' + esc(n.id) + '" data-link="' + esc(n.link_url || "") +
          '"><b>' + esc(n.title) + "</b><span>" + esc(n.body) + "</span></button>";
      }).join("") : "<p>No notifications yet.</p>";
      list.querySelectorAll("[data-notif]").forEach(function (item) {
        item.addEventListener("click", function () {
          api("/api/v1/student/notifications/" + item.dataset.notif + "/read",
            { method: "POST", body: "{}" }).then(function (r) {
              if (r.ok) setBadge(r.data.unread_count);
              item.classList.remove("tt-unread");
              if (item.dataset.link) location.href = item.dataset.link;
            });
        });
      });
    }).catch(function () { list.innerHTML = "<p>Notifications are unavailable right now.</p>"; });
    toggle.addEventListener("change", function () {
      api("/api/v1/student/notifications/preferences", {
        method: "PUT",
        body: JSON.stringify({ notifications_enabled: toggle.checked })
      }).then(function (res) {
        if (!res.ok) { toggle.checked = !toggle.checked; return; }
        hint.textContent = toggle.checked
          ? "Announcements from Think Tank will appear here."
          : "Off — new announcements will not be delivered to you.";
      });
    });
    document.getElementById("ttMarkAll").addEventListener("click", function () {
      api("/api/v1/student/notifications/read-all", { method: "POST", body: "{}" })
        .then(function (res) {
          if (!res.ok) return;
          setBadge(0);
          list.querySelectorAll(".tt-unread").forEach(function (el) {
            el.classList.remove("tt-unread");
          });
        });
    });
  });

  /* --- Admin broadcast ---------------------------------------------------- */
  function openBroadcast() {
    if (!showPanel("broadcast",
      "<h2>📣 Broadcast to all students</h2>" +
      "<p>Delivered to every active student who has notifications on. " +
      "Students who turned notifications off are skipped.</p>" +
      '<form class="tt-form" id="ttBroadcastForm">' +
      '<input id="ttBcTitle" maxlength="120" required placeholder="Title (e.g. New Physics lessons)">' +
      '<textarea id="ttBcBody" maxlength="1000" rows="4" required placeholder="Message for students"></textarea>' +
      '<input id="ttBcLink" maxlength="300" placeholder="Optional link, e.g. /modules.html">' +
      '<button type="submit" class="tt-btn tt-primary">Send broadcast</button>' +
      '<p class="tt-msg" id="ttBcMsg" aria-live="polite"></p></form>' +
      "<h3>Recent broadcasts</h3><div id=\"ttBcHistory\"><p>Loading…</p></div>")) return;
    var msg = document.getElementById("ttBcMsg");
    var history = document.getElementById("ttBcHistory");
    var loadHistory = function () {
      api("/api/v1/admin/notifications/broadcasts").then(function (res) {
        if (!res.ok) {
          history.innerHTML = "<p>Broadcast history is unavailable (sign in as an admin with student-support access).</p>";
          return;
        }
        var items = res.data.items || [];
        history.innerHTML = items.length ? items.map(function (b) {
          return '<div class="tt-item"><b>' + esc(b.title) + "</b><span>Delivered to " +
            esc(b.delivered_count) + " · skipped " + esc(b.skipped_opted_out_count) +
            " opted out · read by " + esc(b.read_count) + "</span></div>";
        }).join("") : "<p>No broadcasts sent yet.</p>";
      }).catch(function () { history.innerHTML = "<p>Broadcast history is unavailable.</p>"; });
    };
    loadHistory();
    document.getElementById("ttBroadcastForm").addEventListener("submit", function (event) {
      event.preventDefault();
      var title = document.getElementById("ttBcTitle").value.trim();
      if (!window.confirm("Send this broadcast to all opted-in students?")) return;
      msg.textContent = "Sending…";
      api("/api/v1/admin/notifications/broadcast", {
        method: "POST",
        body: JSON.stringify({
          title: title,
          body: document.getElementById("ttBcBody").value.trim(),
          link_url: document.getElementById("ttBcLink").value.trim() || null
        })
      }).then(function (res) {
        if (!res.ok) {
          msg.textContent = "Could not send (" + esc(res.data.error || res.status) + "). Check the title, message and link.";
          return;
        }
        msg.textContent = "Sent to " + res.data.delivered_count + " student(s); " +
          res.data.skipped_opted_out_count + " skipped (notifications off).";
        document.getElementById("ttBroadcastForm").reset();
        loadHistory();
      }).catch(function () { msg.textContent = "Could not send. Try again."; });
    });
  }
})();

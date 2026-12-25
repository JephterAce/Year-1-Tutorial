/* Think Tank shared features, injected site-wide by backend/app.py:
   day/night toggle (localStorage 'tt-theme', else prefers-color-scheme),
   Notification Centre bell + badge, global search, bookmarks (saved
   topics), Continue Learning and the weak-topic coach. On admin pages the
   bell becomes a broadcast composer (admin API enforces authorisation). */
(function () {
  "use strict";
  if (window.__ttFeatures) return;
  window.__ttFeatures = true;
  // Desktop mode by default (Emmanuel 2026-12-24)
  try{var vp=document.querySelector('meta[name="viewport"]');if(!vp){vp=document.createElement("meta");vp.name="viewport";document.head.appendChild(vp);}vp.content="width=1280";}catch(e){}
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
      btn.textContent = theme === "dark" ? "Day" : "Night";
      btn.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
      btn.title = theme === "dark" ? "Switch to day mode — bright and clear" : "Switch to night mode — gentle on your eyes when NEPA takes light";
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
    '<button type="button" class="tt-tool" id="ttThemeToggle">Night</button>' +
    '<button type="button" class="tt-tool" id="ttSearchBtn" title="Search topics and subjects — find where you are struggling" aria-label="Search topics and subjects">Search</button>' +
    (isAdmin ? "" :
      '<button type="button" class="tt-tool" id="ttSavedBtn" title="Your saved lessons, continue learning and your coach" aria-label="Your saved lessons, continue learning and your coach">Saved</button>') +
    (isAdmin ? '' : '<button type="button" class="tt-tool" id="ttSuggestBtn" title="Suggest a course, topic or practical">Suggest</button>') +
    (isAdmin ? '' : '<a class="tt-tool" href="/updates" title="Latest school updates - JAMB, WAEC, NECO news, tips and deadlines" style="text-decoration:none">Updates</a>') +
    '<button type="button" class="tt-tool" id="ttBellBtn" title="' +
      (isAdmin ? "Broadcast to all students" : "Your notifications — news that concerns you") + '" aria-label="' +
      (isAdmin ? "Broadcast to all students" : "Your notifications") + '">' +
      (isAdmin ? "Broadcast" : "Alerts") + '<span class="tt-badge" id="ttBellBadge" hidden></span></button>';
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

  /* --- Search Bank: long bar on every section ------------------------- */
  var bank = document.createElement("div");
  bank.className = "tt-searchbank";
  bank.innerHTML =
    '<form id="ttBankForm" role="search">' +
    '<input id="ttBankInput" type="search" autocomplete="off" ' +
    'placeholder="Search Bank — type the topic your teacher rushed, we go find am for you…" ' +
    'aria-label="Search Bank: search topics, lessons and questions">' +
    '<button type="button" class="tt-tool" id="ttVoiceBtn" title="Voice search — just talk, we are listening" aria-label="Voice search" hidden>Voice</button>' +
    '<button type="submit" class="tt-go">Find it for me</button>' +
    '<div class="tt-suggest" id="ttSuggest" hidden></div></form>';
  document.body.insertBefore(bank, document.body.firstChild);
  var bankInput = document.getElementById("ttBankInput");
  var suggest = document.getElementById("ttSuggest");
  var recentSearches = [];
  try { recentSearches = JSON.parse(localStorage.getItem("tt-recent-searches") || "[]"); } catch (e) {}
  function saveRecent(q) {
    recentSearches = [q].concat(recentSearches.filter(function (x) { return x !== q; })).slice(0, 8);
    try { localStorage.setItem("tt-recent-searches", JSON.stringify(recentSearches)); } catch (e) {}
  }
  function goSearch(q) { if (q.trim()) { saveRecent(q.trim()); location.href = "/search?q=" + encodeURIComponent(q.trim()); } }
  document.getElementById("ttBankForm").addEventListener("submit", function (e) {
    e.preventDefault(); goSearch(bankInput.value);
  });
  document.getElementById("ttSearchBtn").addEventListener("click", function () {
    bankInput.focus(); bankInput.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.addEventListener("keydown", function (e) {
    var tag = (document.activeElement || {}).tagName;
    if ((e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") ||
        ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k")) {
      e.preventDefault(); bankInput.focus();
    }
  });
  var bankTimer = null;
  bankInput.addEventListener("input", function () {
    clearTimeout(bankTimer);
    var q = bankInput.value.trim();
    if (q.length < 2) { suggest.hidden = true; return; }
    bankTimer = setTimeout(function () {
      api("/api/v1/search?q=" + encodeURIComponent(q)).then(function (res) {
        if (!res.ok) { suggest.hidden = true; return; }
        var items = (res.data.exact || []).concat(res.data.related || []).slice(0, 8);
        var html = items.map(function (r) {
          return '<a href="' + esc(r.url) + '"><b>' + esc(r.title) + "</b><span>" +
            esc(r.kind) + " · " + esc(r.subject) +
            (r.class_level ? " · " + esc(r.class_level) : "") + "</span></a>";
        }).join("");
        if (recentSearches.length) {
          html += '<div class="tt-head">Your recent searches — pick up where you stopped</div>' + recentSearches.slice(0, 4).map(function (r) {
            return '<a href="/search?q=' + encodeURIComponent(r) + '"><b>Again: ' + esc(r) + "</b></a>";
          }).join("");
        }
        html += '<div class="tt-head">Trending — what your fellow students are searching</div>' + (res.data.trending || []).slice(0, 4).map(function (r) {
          return '<a href="/search?q=' + encodeURIComponent(r) + '"><b>' + esc(r) + "</b></a>";
        }).join("");
        suggest.innerHTML = html || '<div class="tt-head">No matches yet — press Find it for me and we will search deeper</div>';
        suggest.hidden = false;
      }).catch(function () { suggest.hidden = true; });
    }, 200);
  });
  bankInput.addEventListener("focus", function () {
    if (bankInput.value.trim().length >= 2) bankInput.dispatchEvent(new Event("input"));
  });
  document.addEventListener("click", function (e) {
    if (!bank.contains(e.target)) suggest.hidden = true;
  });
  var SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRec) {
    var voiceBtn = document.getElementById("ttVoiceBtn");
    voiceBtn.hidden = false;
    voiceBtn.addEventListener("click", function () {
      var rec = new SpeechRec();
      rec.lang = "en-NG";
      rec.onresult = function (e) {
        bankInput.value = e.results[0][0].transcript;
        goSearch(bankInput.value);
      };
      rec.start();
    });
  }

  /* --- Bookmarks + Continue Learning + weak-topic coach ----------------- */
  var savedBtn = document.getElementById("ttSavedBtn");
  if (savedBtn) savedBtn.addEventListener("click", function () {
    if (!showPanel("saved",
      "<h2>Your learning</h2><div id=\"ttContinue\"><p>Bringing up your lessons…</p></div>" +
      "<h3>Saved topics — your own small library</h3><div id=\"ttBookmarks\"><p>Bringing up your saved topics…</p></div>" +
      "<h3>Your weak-topic coach — where you are struggling</h3><div id=\"ttCoach\"><p>Checking where you need help most…</p></div>")) return;
    var signedOut = '<p><a href="/account.html">Sign in</a> first, so we can save your progress and coach you properly.</p>';
    api("/api/v1/student/continue-learning").then(function (res) {
      var box = document.getElementById("ttContinue");
      if (!box) return;
      if (!res.ok) { box.innerHTML = signedOut; return; }
      var resume = res.data.resume;
      box.innerHTML = resume
        ? "<h3>Continue learning — no start from zero again</h3>" +
          '<a class="tt-item" href="' + esc(resume.url) + '"><b>' + esc(resume.title) +
          "</b><span>" + esc(resume.subject || "") +
          (resume.completed ? " · completed — revise it small and lock it in" : " · pick up exactly where you left off") +
          "</span></a>"
        : "<h3>Continue learning</h3><p>Open a lesson or take a test, and it will appear here — so even if light goes or data finishes, you never lose your place.</p>";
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
          '" aria-label="Remove this saved topic">Remove</button></div>';
      }).join("") : "<p>No saved topics yet. Open any lesson and tap Save this lesson, and it will wait for you here — perfect for the night before the test, without cramming everything.</p>";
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
          "</b><span>" + esc(t.subject) + " · your practice accuracy here is " + esc(t.accuracy) +
          "% — " + esc(t.advice) + "</span></a>";
      });
      (res.data.weak_subjects || []).forEach(function (s) {
        html += "<p><b>" + esc(s.subject) + "</b> — you are averaging " + esc(s.average) +
          "% across " + esc(s.attempts) + " test(s). No shame; this is exactly where we will work together. Try these, step by step:</p>";
        (s.recommended_topics || []).forEach(function (t) {
          html += '<a class="tt-item" href="' + esc(t.url) + '"><b>' + esc(t.title) +
            "</b><span>" + esc(t.class_level) + (t.completed ? " · revise it and lock it in" : " · start here") + "</span></a>";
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
    bookmarkBtn.textContent = "Save this lesson for later";
    bookmarkBtn.style.margin = "10px 0";
    var anchor = document.querySelector("main .card, main, body");
    if (anchor) anchor.appendChild(bookmarkBtn);
    var refreshBookmark = function () {
      api("/api/v1/student/saved-lessons").then(function (res) {
        if (!res.ok) return;
        var saved = (res.data.items || []).some(function (i) { return i.topic_id === topicId; });
        bookmarkBtn.textContent = saved ? "Saved for you — tap to remove" : "Save this lesson for later";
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
      '<div class="tt-row"><h2>Your notifications</h2>' +
      '<button type="button" class="tt-btn" id="ttMarkAll">Mark all as read</button></div>' +
      '<label class="tt-switch"><input type="checkbox" id="ttNotifToggle"> ' +
      "Keep my notifications on</label><p id=\"ttNotifHint\"></p>" +
      '<div id="ttNotifList"><p>Bringing up your news…</p></div>')) return;
    var list = document.getElementById("ttNotifList");
    var toggle = document.getElementById("ttNotifToggle");
    var hint = document.getElementById("ttNotifHint");
    api("/api/v1/student/notifications").then(function (res) {
      if (!res.ok) {
        list.innerHTML = '<p><a href="/account.html">Sign in</a> first to see news meant for you.</p>';
        toggle.disabled = true;
        return;
      }
      toggle.checked = res.data.notifications_enabled !== false;
      hint.textContent = toggle.checked
        ? "Announcements from Think Tank will appear here, so you never miss anything important."
        : "Off — new announcements will not reach you. We go miss you, but na your choice.";
      setBadge(res.data.unread_count);
      var items = res.data.items || [];
      list.innerHTML = items.length ? items.map(function (n) {
        return '<button type="button" class="tt-item' + (n.read ? "" : " tt-unread") +
          '" data-notif="' + esc(n.id) + '" data-link="' + esc(n.link_url || "") +
          '"><b>' + esc(n.title) + "</b><span>" + esc(n.body) + "</span></button>";
      }).join("") : "<p>No notifications yet. Rest small — when there is news for you, it will land here first.</p>";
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
    }).catch(function () { list.innerHTML = "<p>Notifications are unavailable right now — check your network and try again.</p>"; });
    toggle.addEventListener("change", function () {
      api("/api/v1/student/notifications/preferences", {
        method: "PUT",
        body: JSON.stringify({ notifications_enabled: toggle.checked })
      }).then(function (res) {
        if (!res.ok) { toggle.checked = !toggle.checked; return; }
        hint.textContent = toggle.checked
          ? "Announcements from Think Tank will appear here, so you never miss anything important."
          : "Off — new announcements will not reach you. We go miss you, but na your choice.";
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


  /* --- Suggestions: every section, friendly frequent prompt --- */
  function ttSection(){var p=location.pathname;
    if(/modules/.test(p))return"modules"; if(/lesson/.test(p))return"lesson";
    if(/test-centre/.test(p))return"test_centre"; if(/fun/.test(p))return"fun_zone";
    if(/search/.test(p))return"search"; if(/account/.test(p))return"account";
    if(/schools/.test(p))return"schools"; if(p==="/"||/index/.test(p))return"home"; return"other";}
  function openSuggest(){
    if(!showPanel("suggest",
      "<h2>Your idea fit change everything</h2>"+
      "<p>Welcome, we dey listen. Which course, topic, practical or exam help you need next? Tell us plainly, no wahala, and the strongest student ideas shape what we build.</p>"+
      '<form class="tt-form" id="ttSuggestForm">'+
      '<select id="ttSugCat" aria-label="Suggestion type"><option value="topic">Topic</option><option value="course">Course / subject</option><option value="practical">Practical</option><option value="exam">Exam help</option><option value="feature">Feature</option><option value="other">Other</option></select>'+
      '<input id="ttSugSubject" maxlength="80" placeholder="Subject, e.g. Physics">'+
      '<input id="ttSugTitle" maxlength="140" required placeholder="Your suggestion in one clear line">'+
      '<textarea id="ttSugDetails" maxlength="1000" rows="4" placeholder="Why will this help you? Tell us where shoe dey pain you small."></textarea>'+
      '<button type="submit" class="tt-btn tt-primary">Send my suggestion</button>'+
      '<p class="tt-msg" id="ttSugMsg" aria-live="polite"></p></form>'))return;
    document.getElementById("ttSuggestForm").addEventListener("submit",function(ev){
      ev.preventDefault();var msg=document.getElementById("ttSugMsg");msg.textContent="Sending...";
      api("/api/v1/student/suggestions",{method:"POST",body:JSON.stringify({
        category:document.getElementById("ttSugCat").value,section:ttSection(),
        subject:document.getElementById("ttSugSubject").value.trim(),
        title:document.getElementById("ttSugTitle").value.trim(),
        details:document.getElementById("ttSugDetails").value.trim(),
        context_url:location.pathname+location.search})}).then(function(res){
        if(res.status===401){msg.innerHTML='<a href="/account.html">Sign in</a> first, so we know your class and can act on your idea.';return;}
        msg.textContent=res.ok?res.data.message:"Could not send yet. Check the line and try again.";
        if(res.ok){document.getElementById("ttSuggestForm").reset();try{localStorage.setItem("tt-suggest-prompt",String(Date.now()));}catch(e){}}
      }).catch(function(){msg.textContent="Network wahala small. Try again.";});
    });
  }
  window.__ttOpenSuggest=openSuggest;
  var suggestBtn=document.getElementById("ttSuggestBtn");
  if(suggestBtn)suggestBtn.addEventListener("click",openSuggest);
  if(!isAdmin&&cookie("learnwise_csrf")){
    var last=0;try{last=+localStorage.getItem("tt-suggest-prompt")||0;}catch(e){}
    if(Date.now()-last>3*24*60*60*1000){
      var prompt=document.createElement("div");prompt.className="tt-suggest-prompt";
      prompt.innerHTML="<b>Quick one, champion:</b> which topic still dey confuse you? Suggest am, make we build wetin you truly need. "+
        '<button type="button" class="tt-btn" id="ttPromptYes">Suggest now</button> '+
        '<button type="button" class="tt-btn" id="ttPromptNo">Later</button>';
      prompt.style.cssText="margin:10px;padding:12px;border:1px solid var(--tt-border,#ddd);border-radius:14px";
      document.body.insertBefore(prompt,bank.nextSibling);
      document.getElementById("ttPromptYes").addEventListener("click",function(){prompt.remove();openSuggest();});
      document.getElementById("ttPromptNo").addEventListener("click",function(){prompt.remove();try{localStorage.setItem("tt-suggest-prompt",String(Date.now()));}catch(e){}});
    }
  }

  /* --- Admin broadcast ---------------------------------------------------- */
  function openBroadcast() {
    if (!showPanel("broadcast",
      "<h2>Broadcast to all students</h2>" +
      "<p>Delivered to every active student who has notifications on, so your message reaches the students who want to hear from you. " +
      "Students who turned notifications off are skipped, as they asked.</p>" +
      '<form class="tt-form" id="ttBroadcastForm">' +
      '<input id="ttBcTitle" maxlength="120" required placeholder="Title students will see first (e.g. New Physics lessons have landed)">' +
      '<textarea id="ttBcBody" maxlength="1000" rows="4" required placeholder="Your message to students — warm, clear, encouraging"></textarea>' +
      '<input id="ttBcLink" maxlength="300" placeholder="Optional link for students, e.g. /modules.html">' +
      '<button type="submit" class="tt-btn tt-primary">Send to my students</button>' +
      '<p class="tt-msg" id="ttBcMsg" aria-live="polite"></p></form>' +
      "<h3>Recent broadcasts</h3><div id=\"ttBcHistory\"><p>Bringing up your past broadcasts…</p></div>")) return;
    var msg = document.getElementById("ttBcMsg");
    var history = document.getElementById("ttBcHistory");
    var loadHistory = function () {
      api("/api/v1/admin/notifications/broadcasts").then(function (res) {
        if (!res.ok) {
          history.innerHTML = "<p>Broadcast history is unavailable here (sign in as an admin with student-support access).</p>";
          return;
        }
        var items = res.data.items || [];
        history.innerHTML = items.length ? items.map(function (b) {
          return '<div class="tt-item"><b>' + esc(b.title) + "</b><span>Delivered to " +
            esc(b.delivered_count) + " students · skipped " + esc(b.skipped_opted_out_count) +
            " who opted out · read by " + esc(b.read_count) + " so far</span></div>";
        }).join("") : "<p>No broadcasts sent yet. Your first message to your students starts above.</p>";
      }).catch(function () { history.innerHTML = "<p>Broadcast history is unavailable right now.</p>"; });
    };
    loadHistory();
    document.getElementById("ttBroadcastForm").addEventListener("submit", function (event) {
      event.preventDefault();
      var title = document.getElementById("ttBcTitle").value.trim();
      if (!window.confirm("Send this broadcast to all opted-in students now?")) return;
      msg.textContent = "Sending to your students…";
      api("/api/v1/admin/notifications/broadcast", {
        method: "POST",
        body: JSON.stringify({
          title: title,
          body: document.getElementById("ttBcBody").value.trim(),
          link_url: document.getElementById("ttBcLink").value.trim() || null
        })
      }).then(function (res) {
        if (!res.ok) {
          msg.textContent = "Could not send (" + esc(res.data.error || res.status) + "). Check the title, message and link, then try again.";
          return;
        }
        msg.textContent = "Sent with love to " + res.data.delivered_count + " student(s); " +
          res.data.skipped_opted_out_count + " skipped because their notifications are off.";
        document.getElementById("ttBroadcastForm").reset();
        loadHistory();
      }).catch(function () { msg.textContent = "Could not send. Check your network and try again."; });
    });
  }

  /* --- Floating help bot: every interface --- */
  if (!isAdmin) {
    var BOT_KEY = "tt-help-bot-avatar";
    function botChoice() {
      try { return JSON.parse(localStorage.getItem(BOT_KEY) || "null"); } catch (e) { return null; }
    }
    function setBotChoice(gender, index) {
      var c = { gender: gender, index: index };
      try { localStorage.setItem(BOT_KEY, JSON.stringify(c)); } catch (e) {}
      return c;
    }
    function randomBot(gender) {
      return setBotChoice(gender, 1 + Math.floor(Math.random() * 10));
    }
    var choice = botChoice();
    if (!choice || (choice.gender !== "male" && choice.gender !== "female")) {
      choice = randomBot(Math.random() < 0.5 ? "male" : "female");
    }
    function botSrc(c) { return "/assets/help-bot/" + c.gender + "-" + c.index + ".jpg"; }
    function saveBotChoice(c) {
      choice = setBotChoice(c.gender, c.index);
      api("/api/v1/student/help-bot-avatar", { method: "PUT",
        body: JSON.stringify(choice) }).catch(function () {});
      return choice;
    }
    function pickerHtml() {
      var html = '<div class="tt-bot-picker" id="ttBotPicker">' +
        "<p><b>Choose your bot face, champion.</b> Pick any face you like " +
        "from the male or female set — we go save am for you.</p>";
      ["male", "female"].forEach(function (g) {
        html += '<p class="tt-bot-set">' + (g === "male" ? "Male set" : "Female set") +
          '</p><div class="tt-bot-grid" role="listbox" aria-label="' + g + ' bot faces">';
        for (var i = 1; i <= 10; i++) {
          var sel = choice.gender === g && choice.index === i;
          html += '<button type="button" class="tt-bot-face' + (sel ? " tt-bot-selected" : "") +
            '" data-gender="' + g + '" data-index="' + i + '" role="option" ' +
            'aria-selected="' + sel + '" aria-label="Choose ' + g + " face " + i + '">' +
            '<img loading="lazy" alt="" src="/assets/help-bot/' + g + "-" + i + '.jpg"></button>';
        }
        html += "</div>";
      });
      return html + '<p class="tt-msg" id="ttBotPickMsg" aria-live="polite"></p></div>';
    }
    var botWrap = document.createElement("div");
    botWrap.className = "tt-bot-wrap";
    botWrap.innerHTML =
      '<div class="tt-bot-bubble" id="ttBotBubble">Ask me anything, champion. I fit find topics, explain prices and guide you round Think Tank.</div>' +
      '<button type="button" class="tt-bot-btn" id="ttBotBtn" aria-label="Ask Think Tank help bot" title="Ask me anything">' +
      '<img id="ttBotImg" alt="Your Think Tank help bot" src="' + botSrc(choice) + '"></button>';
    document.body.appendChild(botWrap);
    api("/api/v1/student/help-bot-avatar").then(function (res) {
      if (!res.ok) return;
      var img = document.getElementById("ttBotImg");
      if (res.data.choice) {
        choice = setBotChoice(res.data.choice.gender, res.data.choice.index);
      } else if (res.data.gender === "male" || res.data.gender === "female") {
        // Auto-set by gender: no saved choice yet, so the face comes from
        // the student's own set even if a stale local choice differs.
        // A manually picked face is saved server-side and returned as
        // res.data.choice above, so it is never overridden here.
        var local = botChoice();
        if (!local || local.gender !== res.data.gender) {
          saveBotChoice({ gender: res.data.gender,
            index: 1 + Math.floor(Math.random() * 10) });
        } else choice = local;
      }
      if (img) img.src = botSrc(choice);
    }).catch(function () {});
    setTimeout(function () {
      var b = document.getElementById("ttBotBubble");
      if (b) b.classList.add("tt-bot-hidden");
    }, 4000);
    function botMsg(text, mine) {
      var log = document.getElementById("ttBotLog");
      var d = document.createElement("div");
      d.className = "tt-bot-msg" + (mine ? " tt-bot-mine" : "");
      d.textContent = text;
      log.appendChild(d); log.scrollTop = log.scrollHeight;
      return d;
    }
    function openBot() {
      if (!showPanel("helpbot",
        '<div class="tt-row"><h2>Ask me anything</h2>' +
        '<img class="tt-bot-head" src="' + botSrc(choice) + '" alt=""></div>' +
        "<p>Welcome, champion. Ask about any topic, price, exam or corner of Think Tank. No wahala, I dey for you.</p>" +
        '<div class="tt-bot-log" id="ttBotLog" aria-live="polite"></div>' +
        '<form class="tt-form" id="ttBotForm"><input id="ttBotQ" maxlength="500" required ' +
        'placeholder="Type your question, e.g. quadratic equations">' +
        '<button type="submit" class="tt-btn tt-primary">Ask</button></form>' +
        pickerHtml() +
        '<p class="tt-msg"><button type="button" class="tt-btn" id="ttBotShuffle">' +
        "Surprise me — random face</button></p>")) return;
      botMsg("How far, champion? Which topic still dey confuse you, or wetin you wan find?", false);
      function refreshFace() {
        document.getElementById("ttBotImg").src = botSrc(choice);
        var head = panel.querySelector(".tt-bot-head");
        if (head) head.src = botSrc(choice);
      }
      function markSelected() {
        panel.querySelectorAll(".tt-bot-face").forEach(function (b) {
          var sel = b.dataset.gender === choice.gender &&
            Number(b.dataset.index) === choice.index;
          b.classList.toggle("tt-bot-selected", sel);
          b.setAttribute("aria-selected", sel ? "true" : "false");
        });
      }
      panel.querySelectorAll(".tt-bot-face").forEach(function (b) {
        b.addEventListener("click", function () {
          saveBotChoice({ gender: b.dataset.gender, index: Number(b.dataset.index) });
          refreshFace(); markSelected();
          document.getElementById("ttBotPickMsg").textContent =
            "Saved, champion. Na this face go dey greet you now.";
        });
      });
      document.getElementById("ttBotShuffle").addEventListener("click", function () {
        saveBotChoice({ gender: choice.gender,
          index: 1 + Math.floor(Math.random() * 10) });
        refreshFace(); markSelected();
      });
      document.getElementById("ttBotForm").addEventListener("submit", function (ev) {
        ev.preventDefault();
        var q = document.getElementById("ttBotQ").value.trim();
        if (!q) return;
        botMsg(q, true);
        document.getElementById("ttBotQ").value = "";
        api("/api/v1/help-bot/ask", { method: "POST", body: JSON.stringify({ question: q }) })
          .then(function (res) {
            if (!res.ok) { botMsg("Network wahala small. Try again, champion.", false); return; }
            botMsg(res.data.reply, false);
            (res.data.topics || []).forEach(function (t) {
              var a = document.createElement("a");
              a.className = "tt-item"; a.href = t.url || "/modules";
              a.innerHTML = "<b>" + esc(t.title) + "</b><span>" +
                esc([t.subject, t.class_level].filter(Boolean).join(" · ")) + "</span>";
              document.getElementById("ttBotLog").appendChild(a);
            });
            if (res.data.escalate) {
              var btn = document.createElement("button");
              btn.type = "button"; btn.className = "tt-btn tt-primary";
              btn.textContent = "Send as suggestion";
              btn.addEventListener("click", function () {
                api("/api/v1/student/suggestions", { method: "POST", body: JSON.stringify({
                  category: "topic", section: ttSection(), subject: "",
                  title: q.slice(0, 140), details: "Help bot question: " + q,
                  context_url: location.pathname + location.search }) })
                  .then(function (r) {
                    botMsg(r.status === 401 ? "Sign in first so we know your class, then send am again."
                      : r.ok ? "Sent. Thank you, champion. Your idea don enter the ranked list."
                      : "Could not send yet. Tap Suggest at the top and try there.", false);
                  });
              });
              document.getElementById("ttBotLog").appendChild(btn);
            }
          }).catch(function () { botMsg("Network wahala small. Try again, champion.", false); });
      });
    }
    window.__ttOpenBot=openBot;
    document.getElementById("ttBotBtn").addEventListener("click", openBot);
  }


  /* --- Floating Fun Zone button + pop-up journey sheet (student pages) --- */
  if (!isAdmin) {
    var FUN_GROUPS = [
      ["Free to start", [
        ["Daily Challenge", "Five minutes, protect your streak", "daily-challenge", "quiz daily challenge questions", ""],
        ["Leaderboard and Streaks", "See where you stand", "leaderboard", "leaderboard streak rank champions prizes", ""],
        ["My Badges", "Small wins, big proof", "badges", "badges awards xp level", ""],
        ["3-Minute Lesson Cards", "Quick revision, small data", "lesson-cards", "lesson cards revision meme quick", ""],
        ["Invite a Friend", "Earn bonus XP together", "invite", "invite refer friend referral code", ""],
        ["My Avatar", "Choose your character", "avatar", "avatar character face profile", ""],
        ["Course Modules", "Free lessons for your class", "/modules.html", "modules lessons subjects course free", ""],
        ["Module After-Tests", "Free, always", "/test-centre.html", "after test module test free practice", ""],
        ["Suggest a Topic", "Tell us what you need next", "suggest", "suggest idea topic request", ""],
        ["Help Bot", "Ask anything, champion", "helpbot", "help bot ask question tutor", ""]
      ]],
      ["Fun Zone Pass", [
        ["Study Partners", "₦2,000/week — read with your people", "study-partners", "partner study partners friends group", "study_partners"],
        ["Exam Plan", "₦2,000/week — daily direction", "exam-plan", "exam plan countdown timetable waec jamb dates", "exam_plan"],
        ["All-Access", "₦4,000/week — Partners + Exam Plan", "plans", "all access bundle both join upgrade price pay", "all_access"],
        ["1v1 Battle", "Challenge a friend, same questions", "battle", "battle 1v1 versus friend code game", ""],
        ["Exam Countdown", "Know where you stand", "countdown", "countdown predicted score exam date", ""]
      ]],
      ["TEST DRILLER", [
        ["TEST DRILLER", "₦5,000/week per exam — practise like exam day", "/test-centre.html", "test driller jamb waec neco exam practice questions", ""],
        ["Join / Upgrade", "Clear prices, secure checkout", "plans", "join upgrade price pay plans subscribe", ""]
      ]]
    ];
    var funStatus = null, funKnown = false, funLoaded = false;
    function funActive(code) {
      if (!funStatus) return false;
      var s = funStatus.services || {};
      function on(e) { return !!(e && (typeof e === "object" ? e.active : e)); }
      return on(s[code]) || (code !== "all_access" && on(s.all_access)) ||
        (code === "all_access" && !!funStatus.active) ||
        (code !== "all_access" && !!funStatus.active);
    }
    function funExpiry(code) {
      var s = (funStatus && funStatus.services) || {};
      var e = s[code] || s.all_access;
      return e && typeof e === "object" ? (e.expires_at || e.expiry || e.ends_at) : null;
    }
    /* First entrance: constantly visible card with the 2 options.
       Afterwards: minimises to the student's avatar icon (no dash/pill);
       tapping the avatar pops the card options + hub back up. */
    var FUN_CARD_KEY = "tt-funzone-card-seen";
    var FUN_AVATAR_KEY = "tt-fun-avatar-id";
    var funCardSeen = false;
    try { funCardSeen = localStorage.getItem(FUN_CARD_KEY) === "1"; } catch (e) {}
    var funEntrance = /\/(fun\.html|index\.html)?$/.test(location.pathname) ||
      location.pathname === "/" || location.pathname === "/fun";
    var funBtn = document.createElement("button");
    funBtn.type = "button";
    funBtn.id = "ttFunBtn";
    funBtn.className = "tt-fun-btn";
    funBtn.title = "Open Fun Zone — begin your journey";
    funBtn.setAttribute("aria-label", "Open Fun Zone — begin your journey");
    funBtn.setAttribute("aria-haspopup", "dialog");
    document.body.appendChild(funBtn);
    var funCard = document.createElement("section");
    funCard.id = "ttFunCard";
    funCard.className = "tt-fun-card";
    funCard.hidden = true;
    funCard.setAttribute("aria-label", "Fun Zone — choose your avatar or begin your journey");
    document.body.appendChild(funCard);
    function markFunSeen() {
      funCardSeen = true;
      try { localStorage.setItem(FUN_CARD_KEY, "1"); } catch (e) {}
      funCard.hidden = true;
      showAvatarIcon();
    }
    function avatarFaceHtml() {
      var id = null;
      try { id = localStorage.getItem(FUN_AVATAR_KEY); } catch (e) {}
      if (window.ThinkTankAvatars) {
        var a = (id && ThinkTankAvatars.byId(id)) || ThinkTankAvatars.list[0];
        if (a) return ThinkTankAvatars.svg(a);
      }
      return '<span class="tt-fun-face-fallback">F</span>';
    }
    function showAvatarIcon() {
      funBtn.classList.add("tt-fun-avatar-icon");
      funBtn.innerHTML = avatarFaceHtml();
      funBtn.title = "Fun Zone — tap for CHOOSE MY AVATAR or BEGIN YOUR JOURNEY";
      funBtn.setAttribute("aria-label", funBtn.title);
      funBtn.hidden = false;
    }
    function showPill() {
      funBtn.classList.remove("tt-fun-avatar-icon");
      funBtn.textContent = "Fun Zone";
      funBtn.hidden = false;
    }
    function ensureAvatars(cb) {
      if (window.ThinkTankAvatars) { cb(); return; }
      var sc = document.createElement("script");
      sc.src = "/assets/avatars.js";
      sc.onload = cb; sc.onerror = cb;
      document.head.appendChild(sc);
    }
    function refreshAvatarIcon() {
      ensureAvatars(function () {
        if (funCardSeen) showAvatarIcon();
        var face = document.getElementById("ttFunCardFace");
        if (face) face.innerHTML = avatarFaceHtml();
      });
      api("/api/v1/student/profile/avatar").then(function (res) {
        if (res.ok && res.data && res.data.avatar_id) {
          try { localStorage.setItem(FUN_AVATAR_KEY, res.data.avatar_id); } catch (e) {}
          ensureAvatars(function () {
            if (funCardSeen) showAvatarIcon();
            var face = document.getElementById("ttFunCardFace");
            if (face) face.innerHTML = avatarFaceHtml();
          });
        }
      }).catch(function () {});
    }
    function renderFunCard() {
      funCard.innerHTML =
        '<div class="tt-fun-card-head"><span class="tt-fun-card-face" id="ttFunCardFace">' +
        avatarFaceHtml() + '</span><div><h2>Fun Zone</h2>' +
        "<p>Welcome, champion. Two easy steps:</p></div>" +
        '<button type="button" class="tt-btn" id="ttFunCardMin" aria-label="Minimise Fun Zone card">Minimise</button></div>' +
        '<p class="tt-fun-step">Step 1 — tap below to pick your face:</p>' +
        '<button type="button" class="tt-fun-big" id="ttFunCardAvatar">CHOOSE MY AVATAR</button>' +
        '<p class="tt-fun-step">Step 2 — tap below to start playing and learning:</p>' +
        '<button type="button" class="tt-fun-big tt-fun-big-go" id="ttFunCardBegin">BEGIN YOUR JOURNEY</button>';
      document.getElementById("ttFunCardMin").addEventListener("click", markFunSeen);
      document.getElementById("ttFunCardAvatar").addEventListener("click", function () {
        markFunSeen(); funGo("avatar");
      });
      document.getElementById("ttFunCardBegin").addEventListener("click", function () {
        markFunSeen(); openFun();
      });
    }
    if (funCardSeen) { showAvatarIcon(); }
    else if (funEntrance) { funBtn.hidden = true; }
    else { showPill(); }
    refreshAvatarIcon();
    window.addEventListener("tt-avatar-chosen", refreshAvatarIcon);

    var sheet = document.createElement("section");
    sheet.id = "ttFunSheet";
    sheet.className = "tt-fun-sheet";
    sheet.hidden = true;
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-label", "Fun Zone — begin your journey");
    document.body.appendChild(sheet);

    function funGo(target) {
      closeFun();
      if (target === "suggest") { if (window.__ttOpenSuggest) window.__ttOpenSuggest(); return; }
      if (target === "helpbot") { if (window.__ttOpenBot) window.__ttOpenBot(); return; }
      if (target.charAt(0) === "/") { location.href = target; return; }
      if (/fun\.html$/.test(location.pathname) || location.pathname === "/fun") {
        var el = document.getElementById(target);
        if (el) { el.scrollIntoView({ behavior: "smooth", block: "start" });
          history.replaceState(null, "", "#" + target); return; }
      }
      location.href = "/fun.html#" + target;
    }
    function statusHtml() {
      if (!funLoaded) return "Checking your Fun Zone status…";
      if (!funKnown) return 'Free start is open now: Daily Challenge, Leaderboard, Lesson Cards and Modules. <a href="/account.html">Sign in</a> to save XP and unlock your pass.';
      var parts = [];
      [["study_partners", "Study Partners"], ["exam_plan", "Exam Plan"],
       ["all_access", "All-Access"]].forEach(function (p) {
        if (funActive(p[0])) parts.push(p[1] +
          (funExpiry(p[0]) ? " until " + new Date(funExpiry(p[0])).toLocaleDateString() : ""));
      });
      return parts.length
        ? "Your Fun Zone is active: " + esc(parts.join(" · ")) + ". Tap any option and continue, champion."
        : "Free start is open now: Daily Challenge, Leaderboard, Lesson Cards and Modules. Fun Zone Pass options are below whenever you are ready.";
    }
    function renderFun(lockedLabel) {
      var html = '<div class="tt-row"><h2>Fun Zone</h2>' +
        '<button type="button" class="tt-btn" id="ttFunClose" aria-label="Close Fun Zone">Close</button></div>' +
        '<div class="tt-fun-two">' +
        '<button type="button" class="tt-fun-big" id="ttFunChooseAvatar">CHOOSE MY AVATAR</button>' +
        '<button type="button" class="tt-fun-big tt-fun-big-go" id="ttFunBeginJourney">BEGIN YOUR JOURNEY</button></div>' +
        "<p><b>Begin your journey, champion.</b> Tap any option below — free ones open immediately, no scrolling and hunting.</p>" +
        '<p class="tt-fun-status" id="ttFunStatus">' + statusHtml() + "</p>";
      if (lockedLabel) {
        html += '<div class="tt-fun-locked"><p><b>' + esc(lockedLabel) +
          " needs Fun Zone Pass.</b> Join below, or start free right now — no wahala either way.</p>" +
          '<div class="tt-fun-grid">' +
          '<button type="button" data-fun-go="plans">Join / Upgrade<small>Clear prices, secure checkout</small></button>' +
          '<button type="button" data-fun-go="daily-challenge">Daily Challenge<small>Free — start now</small></button>' +
          '<button type="button" data-fun-go="/modules.html">Course Modules<small>Free lessons</small></button>' +
          '<button type="button" id="ttFunBack">Back to all options<small>See everything again</small></button>' +
          "</div></div>";
      }
      html += '<input type="search" id="ttFunSearch" class="tt-fun-search" ' +
        'placeholder="Type what you want: quiz, battle, partner, driller, refer…" ' +
        'aria-label="Search Fun Zone options in plain English">' +
        '<p class="tt-msg" id="ttFunSearchMsg" aria-live="polite"></p>';
      FUN_GROUPS.forEach(function (g) {
        html += "<h3>" + esc(g[0]) + '</h3><div class="tt-fun-grid">';
        g[1].forEach(function (o) {
          html += '<button type="button" data-fun-go="' + esc(o[2]) + '" data-kw="' +
            esc(o[3]) + '"' + (o[4] ? ' data-locked="' + esc(o[4]) + '"' : "") +
            ">" + esc(o[0]) + "<small>" + esc(o[1]) + "</small></button>";
        });
        html += "</div>";
      });
      html += '<p class="tt-msg">Coming soon, honestly: birthday shoutouts, ' +
        "templates/checklists/topic maps, and a fuller AI Tutor beyond the help bot.</p>";
      sheet.innerHTML = html;
      document.getElementById("ttFunClose").addEventListener("click", closeFun);
      document.getElementById("ttFunChooseAvatar").addEventListener("click", function () { funGo("avatar"); });
      document.getElementById("ttFunBeginJourney").addEventListener("click", function () {
        var inp = document.getElementById("ttFunSearch");
        if (inp) { inp.scrollIntoView({ behavior: "smooth", block: "center" }); inp.focus({ preventScroll: true }); }
      });
      var back = document.getElementById("ttFunBack");
      if (back) back.addEventListener("click", function () { renderFun(null); });
      sheet.querySelectorAll("[data-fun-go]").forEach(function (b) {
        b.addEventListener("click", function () {
          var locked = b.dataset.locked;
          if (locked && funKnown && !funActive(locked)) {
            renderFun(b.textContent.split("₦")[0].trim());
            sheet.scrollTop = 0;
            return;
          }
          funGo(b.dataset.funGo);
        });
      });
      var search = document.getElementById("ttFunSearch");
      var msg = document.getElementById("ttFunSearchMsg");
      search.addEventListener("input", function () {
        var q = search.value.trim().toLowerCase(), shown = 0;
        sheet.querySelectorAll("[data-kw]").forEach(function (b) {
          var hit = !q || (b.textContent + " " + b.dataset.kw).toLowerCase().indexOf(q) > -1;
          b.style.display = hit ? "" : "none";
          if (hit) shown++;
        });
        if (q && !shown) {
          sheet.querySelectorAll("[data-kw]").forEach(function (b) { b.style.display = ""; });
          msg.textContent = "We no see that exact one, champion — here are all your options. Tap any one to begin.";
        } else {
          msg.textContent = q ? shown + " option(s) for you — tap one to begin." : "";
        }
      });
    }
    function loadFunStatus() {
      api("/api/v1/advanced/bundle/status").then(function (res) {
        funLoaded = true;
        if (res.ok) { funStatus = res.data; funKnown = true; }
        if (!funCardSeen && funEntrance) {
          if (funKnown) { ensureAvatars(function () { renderFunCard(); funCard.hidden = false; funBtn.hidden = true; }); }
          else { showPill(); }
        }
        var el = document.getElementById("ttFunStatus");
        if (el && !sheet.hidden) el.innerHTML = statusHtml();
      }).catch(function () {
        funLoaded = true;
        if (!funCardSeen && funEntrance) showPill();
        var el = document.getElementById("ttFunStatus");
        if (el && !sheet.hidden) el.innerHTML = statusHtml();
      });
    }
    function openFun() {
      renderFun(null);
      sheet.hidden = false;
      funBtn.setAttribute("aria-expanded", "true");
      if (!funLoaded) loadFunStatus();
      var s = document.getElementById("ttFunSearch");
      if (s) s.focus({ preventScroll: true });
    }
    function closeFun() {
      sheet.hidden = true;
      funBtn.setAttribute("aria-expanded", "false");
    }
    window.__ttOpenFunZone = openFun;
    if (!funCardSeen && funEntrance && !funLoaded) loadFunStatus();
    funBtn.addEventListener("click", function () {
      if (sheet.hidden) openFun(); else closeFun();
    });
    document.addEventListener("click", function (event) {
      if (!sheet.hidden && !sheet.contains(event.target) && !funBtn.contains(event.target)) closeFun();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !sheet.hidden) closeFun();
    });
  }

})();

/* Upscale behaviour tracking: topics opened + audio played (signed-in
   only; server rate-limits and is pre-migration tolerant). */
(function(){try{
  if(location.pathname.indexOf('/admin')===0)return;
  function csrf(){var m=document.cookie.match(/(?:^|; )learnwise_csrf=([^;]*)/);return m?decodeURIComponent(m[1]):''}
  function track(event_type,extra){var c=csrf();if(!c)return;
    fetch('/api/v1/student/behaviour',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json','X-CSRF-Token':c},
      body:JSON.stringify(Object.assign({event_type:event_type,
        section:location.pathname.replace(/^\//,'').replace(/\.html$/,'')||'home',
        topic_title:document.title.slice(0,160)},extra||{}))}).catch(function(){});}
  if(/lesson/.test(location.pathname))track('topic_opened');
  document.addEventListener('play',function(e){
    if(e.target&&e.target.tagName==='AUDIO')track('audio_played');
    if(e.target&&e.target.tagName==='VIDEO')track('video_opened');
  },true);
}catch(e){}})();

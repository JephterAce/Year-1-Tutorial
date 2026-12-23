/* Think Tank scaling basics (no dependencies):
   - registers the PWA service worker (/sw.js)
   - data-light mode toggle, persisted in localStorage, html.data-light class
   - WhatsApp / Telegram / copy-link share buttons carrying the student's
     referral code from the existing gamification API
     (GET /api/v1/gamification/summary -> referral_code), cached locally.
     Signed-out visitors share with the placeholder ref=THINKTANK, and an
     incoming ?ref= code is remembered for later referral claim. */
(function () {
  "use strict";
  var DATA_LIGHT_KEY = "tt-data-light";
  var REF_CODE_KEY = "tt-referral-code";
  var INCOMING_REF_KEY = "tt-incoming-ref";
  var PLACEHOLDER_REF = "THINKTANK";

  function store(key, value) {
    try {
      if (value === undefined) return window.localStorage.getItem(key);
      if (value === null) window.localStorage.removeItem(key);
      else window.localStorage.setItem(key, value);
    } catch (e) { /* private mode etc: feature still works for the session */ }
    return null;
  }

  /* --- referral code --------------------------------------------------- */
  var params = new URLSearchParams(window.location.search);
  var incoming = params.get("ref");
  if (incoming && incoming !== PLACEHOLDER_REF) store(INCOMING_REF_KEY, incoming);

  var referralCode = store(REF_CODE_KEY) || null;
  function fetchReferralCode() {
    if (referralCode || !window.fetch) return;
    fetch("/api/v1/gamification/summary", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (data && data.referral_code) {
          referralCode = String(data.referral_code);
          store(REF_CODE_KEY, referralCode);
          refreshShareLinks();
        }
      })
      .catch(function () { /* signed out: placeholder ref is used */ });
  }

  function shareUrl() {
    var url = new URL(window.location.href);
    url.searchParams.set("ref", referralCode || PLACEHOLDER_REF);
    url.hash = "";
    return url.toString();
  }
  function shareText() {
    return document.title + " — my padi, come learn with me on Think Tank, small small we go reach there: " + shareUrl();
  }
  function whatsappHref() {
    return "https://wa.me/?text=" + encodeURIComponent(shareText());
  }
  function telegramHref() {
    return "https://t.me/share/url?url=" + encodeURIComponent(shareUrl()) +
      "&text=" + encodeURIComponent(document.title + " — my padi, come learn with me on Think Tank");
  }
  function refreshShareLinks() {
    document.querySelectorAll("[data-share-network]").forEach(function (a) {
      a.href = a.getAttribute("data-share-network") === "telegram"
        ? telegramHref() : whatsappHref();
    });
  }

  /* --- data-light mode --------------------------------------------------- */
  function applyDataLight(on, persist) {
    document.documentElement.classList.toggle("data-light", on);
    if (persist) store(DATA_LIGHT_KEY, on ? "1" : "0");
    var btn = document.getElementById("ttDataLightToggle");
    if (btn) {
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.textContent = on ? "Save my data: on" : "Save my data: off";
    }
    if (on) {
      document.querySelectorAll("img").forEach(function (img) {
        img.loading = "lazy"; img.decoding = "async";
      });
      document.querySelectorAll("video").forEach(function (v) {
        v.preload = "none"; if (!v.paused) v.pause();
      });
    }
  }
  function initialDataLight() {
    var saved = store(DATA_LIGHT_KEY);
    if (saved !== null) return saved === "1";
    // Respect the browser/OS data-saver signal until the student chooses.
    return !!(navigator.connection && navigator.connection.saveData);
  }

  /* --- toolbar ----------------------------------------------------------- */
  function buildToolbar() {
    if (document.body.hasAttribute("data-no-scaling-toolbar")) return;
    var bar = document.createElement("div");
    bar.className = "tt-scaling-bar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Share with your padi, and data-saving options");

    var toggle = document.createElement("button");
    toggle.type = "button";
    toggle.id = "ttDataLightToggle";
    toggle.title = "Reduce images and animations to save your data — because data money no be small thing";
    toggle.addEventListener("click", function () {
      applyDataLight(!document.documentElement.classList.contains("data-light"), true);
    });

    var wa = document.createElement("a");
    wa.className = "tt-share-wa"; wa.textContent = "Share on WhatsApp";
    wa.target = "_blank"; wa.rel = "noopener";
    wa.setAttribute("data-share-network", "whatsapp");
    wa.setAttribute("aria-label", "Share this page with your padi on WhatsApp");

    var tg = document.createElement("a");
    tg.className = "tt-share-tg"; tg.textContent = "Share on Telegram";
    tg.target = "_blank"; tg.rel = "noopener";
    tg.setAttribute("data-share-network", "telegram");
    tg.setAttribute("aria-label", "Share this page with your padi on Telegram");

    var copy = document.createElement("button");
    copy.type = "button"; copy.textContent = "Copy link for my padi";
    copy.addEventListener("click", function () {
      var done = function () {
        copy.textContent = "Copied — go share am";
        setTimeout(function () { copy.textContent = "Copy link for my padi"; }, 2000);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(shareUrl()).then(done, done);
      } else { done(); }
    });

    bar.appendChild(toggle); bar.appendChild(wa);
    bar.appendChild(tg); bar.appendChild(copy);
    document.body.appendChild(bar);
  }

  function init() {
    buildToolbar();
    applyDataLight(initialDataLight(), false);
    refreshShareLinks();
    fetchReferralCode();
    if ("serviceWorker" in navigator) {
      window.addEventListener("load", function () {
        navigator.serviceWorker.register("/sw.js").catch(function () { /* PWA is progressive */ });
      });
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else { init(); }
})();

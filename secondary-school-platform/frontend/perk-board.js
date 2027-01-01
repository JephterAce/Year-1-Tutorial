/* Homepage perk board: every perk first interface, Teach me tour,
   daily reminder card. Plain terms. Student + parent views. */
(function () {
  var csrf = function () {
    var m = document.cookie.match(/learnwise_csrf=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  };
  function el(tag, text, style) {
    var e = document.createElement(tag);
    if (text) e.textContent = text;
    if (style) e.style.cssText = style;
    return e;
  }
  window.renderPerkBoard = function (root, data, opts) {
    opts = opts || {};
    root.replaceChildren();
    root.append(el('h2', data.heading, 'margin:0 0 4px'));
    root.append(el('p', data.note, 'margin:0 0 6px'));
    if (data.welcome) root.append(el('p', data.welcome,
      'font-weight:800;margin:0 0 6px'));
    if (data.sign_in_note) root.append(el('p', data.sign_in_note,
      'font-weight:700;margin:0 0 6px'));
    var daily = data.daily_reminder || {};
    var card = el('div', '', 'background:var(--mint);color:var(--ink);' +
      'border-radius:14px;padding:14px;margin:10px 0');
    card.append(el('b', 'Today\'s perk reminder: ' +
      (daily.title || 'Your perks')));
    card.append(el('p', daily.text || '', 'margin:6px 0'));
    if (daily.href) {
      var go = el('a', 'Tap to open', 'font-weight:900');
      go.href = daily.href; card.append(go);
    }
    root.append(card);
    var teach = el('button', data.teach_me_label || 'Teach me',
      'background:#73c219;color:#14240a;border:0;border-radius:12px;' +
      'padding:13px 18px;font-weight:900;font-size:16px;cursor:pointer');
    teach.type = 'button';
    root.append(teach);
    var tourBox = el('div', '', 'margin:12px 0');
    root.append(tourBox);
    var grid = el('div', '', 'display:grid;grid-template-columns:' +
      'repeat(auto-fit,minmax(210px,1fr));gap:10px;margin-top:12px');
    (data.perks || []).forEach(function (p) {
      var c = el('div', '', 'background:var(--white);color:var(--ink);border:2px solid ' +
        '#73c219;border-radius:14px;padding:14px');
      var badge = p.unread_count ? ' (' + p.unread_count + ' waiting)' : '';
      c.append(el('h3', p.icon + ' ' + p.title + badge,
        'margin:0 0 4px;font-size:16px'));
      c.append(el('p', p.plain, 'margin:0 0 8px'));
      var a = el('a', p.tap_label || 'Tap to use',
        'font-weight:900');
      a.href = p.href;
      a.addEventListener('click', function () {
        if (opts.onTap) opts.onTap(p.id);
      });
      c.append(a);
      var det = el('details', '', 'margin-top:8px');
      det.append(el('summary', 'Teach me this perk',
        'font-weight:800;cursor:pointer'));
      var ol = el('ol', '', 'line-height:1.65;padding-left:20px');
      (p.teach_steps || []).forEach(function (s) {
        ol.append(el('li', s));
      });
      det.append(ol);
      det.append(el('p', '🎬 ' + (p.video ? p.video.note : ''),
        'font-weight:700'));
      det.append(el('p', p.video ? p.video.script : '',
        'color:var(--muted)'));
      c.append(det);
      grid.append(c);
    });
    root.append(grid);
    function runTour(replay) {
      var steps = (data.tour && data.tour.steps) || [];
      var i = 0;
      function show() {
        tourBox.replaceChildren();
        if (i >= steps.length) {
          tourBox.append(el('p',
            'Tour finished. Well done. Tap Teach me anytime to ' +
            'see it again.', 'font-weight:900'));
          if (opts.onTourComplete) opts.onTourComplete(replay);
          return;
        }
        var s = steps[i];
        var box = el('div', '', 'background:var(--white);color:var(--ink);border:3px ' +
          'solid #73c219;border-radius:14px;padding:16px' +
          (replay ? '' : ';position:fixed;inset:auto 12px 12px 12px;' +
           'z-index:9999;box-shadow:0 12px 40px rgba(0,0,0,.35);' +
           'max-height:80vh;overflow:auto'));
        box.append(el('h3', s.title, 'margin:0 0 6px'));
        box.append(el('p', s.say, 'line-height:1.65;margin:0 0 10px'));
        var next = el('button',
          i === steps.length - 1 ? 'Finish' : 'Next',
          'background:#73c219;color:#14240a;border:0;border-radius:10px;' +
          'padding:11px 16px;font-weight:900;cursor:pointer');
        next.type = 'button';
        next.onclick = function () { i += 1; show(); };
        box.append(next);
        if (replay) {
          var close = el('button', 'Close',
            'background:none;border:0;font-weight:800;cursor:pointer;' +
            'margin-left:8px');
          close.type = 'button';
          close.onclick = function () { tourBox.replaceChildren(); };
          box.append(close);
        } else {
          box.append(el('p', 'Short tour, about 2 minutes. Tap ' +
            'Next, Next, Next till the end.',
            'font-weight:700;margin:8px 0 0'));
        }
        tourBox.append(box);
        box.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      show();
    }
    teach.onclick = function () { runTour(true); };
    if (data.tour_state && data.tour_state.show_first_entry &&
        opts.autoTour !== false) {
      runTour(false);
    }
    return { runTour: runTour };
  };
  window.perkBoardStudent = function (rootId) {
    var root = document.getElementById(rootId);
    if (!root) return;
    fetch('/api/v1/perk-board', { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        renderPerkBoard(root, d, {
          onTap: function (id) {
            fetch('/api/v1/perk-board/tap', {
              method: 'POST', credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json',
                         'X-CSRF-Token': csrf() },
              body: JSON.stringify({ perk_id: id }), keepalive: true
            }).catch(function () {});
          },
          onTourComplete: function (replay) {
            fetch('/api/v1/perk-board/tour-complete', {
              method: 'POST', credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json',
                         'X-CSRF-Token': csrf() },
              body: JSON.stringify({ replay: replay })
            }).catch(function () {});
          }
        });
      }).catch(function () {
        root.textContent = 'Perk board will load when the site is back.';
      });
  };
  window.perkBoardParent = function (rootId, code) {
    var root = document.getElementById(rootId);
    if (!root) return;
    fetch('/api/v1/parents/perk-board', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: code })
    }).then(function (r) { return r.json(); })
      .then(function (d) {
        if (d.error) return;
        renderPerkBoard(root, d, {
          onTap: function (id) {
            fetch('/api/v1/perk-board/tap', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ code: code, perk_id: id }),
              keepalive: true
            }).catch(function () {});
          },
          onTourComplete: function (replay) {
            fetch('/api/v1/perk-board/tour-complete', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ code: code, replay: replay })
            }).catch(function () {});
          }
        });
      }).catch(function () {});
  };
})();

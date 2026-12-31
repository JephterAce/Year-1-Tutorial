/* My AI Twin live rig — free-plan, in-browser, no paid AI.
   The photo itself moves: mesh warp bends the head, compresses the eyes
   to blink, opens the mouth while speaking, breathes at the chest, and
   animated arms gesture. Not a shaking circle.
   Face position: browser FaceDetector when available, else centred-face
   default, else student taps eyes/mouth once to calibrate (saved locally).
   Photo never leaves the phone for animation. */
(function (global) {
  'use strict';
  var NX = 20, NY = 26;                 // mesh grid (low-end Android friendly)
  var clamp = function (v, a, b) { return Math.max(a, Math.min(b, v)); };
  var gauss = function (dx, dy, sx, sy) {
    return Math.exp(-((dx * dx) / (2 * sx * sx) + (dy * dy) / (2 * sy * sy)));
  };
  var smooth = function (a, b, v) {
    var t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t);
  };

  function defaultFace() {
    return { cx: 0.5, eyeY: 0.36, eyeDX: 0.13, mouthY: 0.55, mouthW: 0.17, neckY: 0.68 };
  }

  function create(canvas, opts) {
    opts = opts || {};
    var ctx = canvas.getContext('2d');
    var W = canvas.width, H = canvas.height;
    var img = null, crop = null, live = !!opts.live, raf = 0, running = false;
    var face = defaultFace(), skin = '#8a5a3b', sleeve = opts.sleeve || '#73c219';
    var mode = 'idle', modeStart = 0, speakingUntil = 0, speakStart = 0;
    var nextBlink = 1200, blinkStart = -999, smileUntil = 0, visible = true;
    var reduced = global.matchMedia &&
      global.matchMedia('(prefers-reduced-motion: reduce)').matches;
    try {
      var saved = JSON.parse(localStorage.getItem('tt-twin-face') || 'null');
      if (saved && saved.eyeY) face = saved;
    } catch (e) {}

    function coverCrop() {
      var ar = W / H, ir = img.naturalWidth / img.naturalHeight, w, h, x, y;
      if (ir >= 0.95) { // square/landscape (often full body): zoom head+shoulders
        w = img.naturalWidth * 0.68; h = w / ar;
        x = (img.naturalWidth - w) / 2; y = 0;
        if (h > img.naturalHeight) { h = img.naturalHeight; w = h * ar; x = (img.naturalWidth - w) / 2; }
      } else if (ir > ar) { h = img.naturalHeight; w = h * ar; x = (img.naturalWidth - w) / 2; y = 0; }
      else { w = img.naturalWidth; h = w / ar; x = 0; y = Math.max(0, (img.naturalHeight - h) * 0.18); }
      crop = { x: x, y: y, w: w, h: h };
    }
    function sampleSkin() {
      try {
        var c = document.createElement('canvas'); c.width = c.height = 8;
        var g = c.getContext('2d');
        g.drawImage(img, crop.x + crop.w * (face.cx + face.eyeDX * 1.5),
          crop.y + crop.h * (face.eyeY + 0.09), crop.w * 0.05, crop.h * 0.05, 0, 0, 8, 8);
        var d = g.getImageData(4, 4, 1, 1).data;
        if (d[3] > 200) skin = 'rgb(' + d[0] + ',' + d[1] + ',' + d[2] + ')';
        g.drawImage(img, crop.x + crop.w * 0.80, crop.y + crop.h * 0.80,
          crop.w * 0.06, crop.h * 0.06, 0, 0, 8, 8);
        d = g.getImageData(4, 4, 1, 1).data;
        if (d[3] > 200 && !(d[0] > 235 && d[1] > 235 && d[2] > 235))
          sleeve = 'rgb(' + d[0] + ',' + d[1] + ',' + d[2] + ')';
      } catch (e) {}
    }
    function detectFace() {
      if (!global.FaceDetector) return;
      try {
        new global.FaceDetector({ fastMode: true }).detect(img).then(function (faces) {
          if (!faces || !faces.length) return;
          var b = faces[0].boundingBox;
          var cx = ((b.x + b.width / 2) - crop.x) / crop.w;
          var top = (b.y - crop.y) / crop.h, fh = b.height / crop.h, fw = b.width / crop.w;
          if (cx < 0.2 || cx > 0.8 || fh < 0.15 || fh > 0.9) return;
          // re-crop head+shoulders around the face, then recompute coords
          var cw = clamp(b.width * 3.1, img.naturalWidth * 0.35, img.naturalWidth);
          var ch = cw / (W / H);
          if (ch > img.naturalHeight) { ch = img.naturalHeight; cw = ch * (W / H); }
          crop = { x: clamp(b.x + b.width / 2 - cw / 2, 0, img.naturalWidth - cw),
                   y: clamp(b.y - ch * 0.16, 0, img.naturalHeight - ch), w: cw, h: ch };
          cx = ((b.x + b.width / 2) - crop.x) / crop.w;
          top = (b.y - crop.y) / crop.h; fh = b.height / crop.h; fw = b.width / crop.w;
          face = { cx: cx, eyeY: top + fh * 0.42, eyeDX: fw * 0.19,
                   mouthY: top + fh * 0.80, mouthW: fw * 0.42, neckY: top + fh * 1.12 };
          sampleSkin(); renderAt(performance.now());
        }).catch(function () {});
      } catch (e) {}
    }

    /* ---- pose at time t (ms): blink/mouth/head/gesture amounts ---- */
    function pose(t) {
      var p = { blink: 0, mouth: 0, smile: 0.25, sway: 0, nod: 0, bounce: 0,
                brow: 0, armL: null, armR: null, armAlpha: 0 };
      if (!live) return p;
      if (t > nextBlink) { blinkStart = t; nextBlink = t + 2200 + Math.random() * 2200; }
      var bt = (t - blinkStart) / 160;
      if (bt >= 0 && bt <= 1) p.blink = Math.sin(bt * Math.PI);
      if (!reduced) {
        p.sway = Math.sin(t / 1400) * 0.011 +
                 Math.sin(t / 5300) * 0.010;      // slow look-around at rest
        p.nod = Math.sin(t / 2100) * 0.004;
        if (Math.sin(t / 6700) > 0.86) p.smile = 0.75;  // warm smile pulse
      }
      if (t < speakingUntil) {
        var s = (t - speakStart) / 1000;
        var env = 0.45 + 0.55 * Math.abs(Math.sin(s * 7.3) * Math.sin(s * 2.9 + 1));
        p.mouth = clamp(env * (0.55 + 0.45 * Math.sin(s * 13)), 0.08, 1);
        p.nod += Math.sin(s * 4.5) * 0.006; p.smile = 0.45;
      }
      if (t < smileUntil) p.smile = 0.9;
      var mt = (t - modeStart) / 1000;           // seconds into gesture
      if (t < speakingUntil && (mode === 'idle' || mode === 'explain' ||
          mode === 'encourage' || mode === 'thinking')) {
        // gesticulate while speaking: hands beat the emphasis, head nods along
        var beat = Math.sin((t - speakStart) / 1000 * 6.8);
        var beat2 = Math.sin((t - speakStart) / 1000 * 6.8 + 2.4);
        p.armAlpha = Math.max(p.armAlpha, 0.92);
        if (mode !== 'explain')
          p.armR = { x: 0.82, y: 0.58 - Math.max(0, beat) * 0.10, hand: 'open' };
        p.armL = { x: 0.18, y: 0.62 - Math.max(0, beat2) * 0.07, hand: 'open' };
        p.sway += beat * 0.004;
      }
      var env2 = clamp(Math.min(mt / 0.25, 1), 0, 1);   // fade arms in
      if (mode === 'greet' && mt < 2.6) {
        p.armAlpha = env2; p.smile = 0.9;
        p.armR = { x: 0.84 + Math.sin(mt * 9) * 0.04, y: 0.42, hand: 'wave' };
        p.nod += Math.sin(mt * 5) * 0.008;
      } else if (mode === 'celebrate' && mt < 2.8) {
        p.armAlpha = env2; p.smile = 1; p.mouth = Math.max(p.mouth, 0.55);
        p.bounce = Math.abs(Math.sin(mt * 6.5)) * 0.035;
        p.armL = { x: 0.16, y: 0.44 + Math.sin(mt * 13) * 0.03, hand: 'open' };
        p.armR = { x: 0.84, y: 0.44 - Math.sin(mt * 13) * 0.03, hand: 'open' };
      } else if (mode === 'encourage' && mt < 2.6) {
        p.armAlpha = env2; p.smile = 0.85;
        p.armR = { x: 0.80, y: 0.60, hand: 'thumb' };
        p.nod += Math.abs(Math.sin(mt * 4.2)) * 0.012;
      } else if (mode === 'explain' && mt < 2.8) {
        p.armAlpha = env2;
        p.armR = { x: 0.88, y: 0.55 + Math.sin(mt * 3.4) * 0.02, hand: 'point' };
        p.sway += 0.014;
      } else if (mode === 'react' && mt < 2.2) {
        p.armAlpha = env2; p.brow = 1; p.mouth = Math.max(p.mouth, 0.7);
        p.armL = { x: 0.18, y: 0.45, hand: 'open' };
        p.armR = { x: 0.82, y: 0.45, hand: 'open' };
        p.bounce = Math.sin(clamp(mt / 0.4, 0, 1) * Math.PI) * 0.02;
      } else if (mode === 'battle' && mt < 3.4) {
        // quiz battle ready stance: guard fists, bounce, alternating jab
        p.armAlpha = env2; p.smile = 0.35; p.brow = -0.6;
        p.bounce = Math.abs(Math.sin(mt * 7.5)) * 0.022;
        var jab = Math.max(0, Math.sin(mt * 5.2));
        p.armL = { x: 0.24, y: 0.52 - jab * 0.05, hand: 'fist' };
        p.armR = { x: 0.76 + jab * 0.07, y: 0.50 - (1 - jab) * 0.05, hand: 'fist' };
        p.sway += Math.sin(mt * 7.5) * 0.008;
      } else if (mode === 'waiting' && mt < 7) {
        // waiting patiently: arms folded low, slow look-around, soft sigh
        p.armAlpha = env2 * 0.95; p.smile = 0.3;
        p.armL = { x: 0.38, y: 0.74, hand: 'fist' };
        p.armR = { x: 0.62, y: 0.74, hand: 'fist' };
        p.sway += Math.sin(mt * 0.9) * 0.020;
        p.nod += Math.sin(mt * 1.7) * 0.006;
        if (mt > 3 && mt < 3.7) p.mouth = Math.max(p.mouth, 0.35);
      } else if (mode === 'thinking' && mt < 4.5) {
        // working it out: hand to chin, head tilt, slow nods
        p.armAlpha = env2;
        p.armR = { x: face.cx + 0.10, y: face.mouthY + 0.16, hand: 'fist' };
        p.sway += 0.016 + Math.sin(mt * 1.4) * 0.006;
        p.nod += Math.sin(mt * 2.6) * 0.007; p.brow = 0.5;
      } else if (mode === 'waking' && mt < 2.8) {
        // waking stretch, then a wave
        p.armAlpha = env2; p.smile = 0.8;
        if (mt < 1.4) {
          p.armL = { x: 0.20, y: 0.30, hand: 'open' };
          p.armR = { x: 0.80, y: 0.30, hand: 'open' };
          p.bounce = Math.sin(mt / 1.4 * Math.PI) * 0.018;
        } else {
          p.armR = { x: 0.84 + Math.sin(mt * 9) * 0.04, y: 0.50, hand: 'wave' };
        }
      } else if (mode !== 'idle') { mode = 'idle'; }
      return p;
    }

    /* ---- warp one mesh vertex (u,v normalized) by pose ---- */
    function warp(u, v, p, t) {
      var dx = 0, dy = 0;
      var headF = Math.pow(clamp((face.neckY - v) / face.neckY, 0, 1), 1.25);
      dx += p.sway * headF;                              // head bends, shoulders stay
      dy += p.nod * headF - p.bounce * (0.35 + 0.65 * headF);
      if (live && !reduced) {                            // breathing chest
        var br = Math.sin(t / 900) * 0.0035 * smooth(0.62, 0.98, v);
        dy += br; dx += (u - face.cx) * br * 1.6;
      }
      if (p.blink > 0.02) {                              // eyelids close over eyes
        [-1, 1].forEach(function (s) {
          var ex = face.cx + s * face.eyeDX;
          var g = gauss(u - ex, v - face.eyeY, face.eyeDX * 0.55, face.eyeDX * 0.34);
          dy += (face.eyeY - v) * p.blink * 0.62 * g;
          dx += (ex - u) * p.blink * 0.18 * g;
        });
      }
      if (p.brow > 0) dy -= p.brow * 0.012 *
        gauss(u - face.cx, v - (face.eyeY - 0.055), 0.16, 0.035);
      if (p.mouth > 0.02) {                              // jaw drops, lips part
        var g2 = gauss(u - face.cx, v - face.mouthY, face.mouthW * 0.55, face.mouthW * 0.36);
        dy += (v >= face.mouthY ? p.mouth * face.mouthW * 0.20 : -p.mouth * face.mouthW * 0.05) * g2;
      }
      if (p.smile > 0) {                                 // mouth corners lift
        [-1, 1].forEach(function (s) {
          dy -= p.smile * 0.013 * gauss(u - (face.cx + s * face.mouthW / 2),
            v - face.mouthY, 0.045, 0.04);
        });
      }
      return [ (u + dx) * W, (v + dy) * H ];
    }

    function tri(p0, p1, p2, s0, s1, s2) {
      ctx.save(); ctx.beginPath();
      ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]); ctx.lineTo(p2[0], p2[1]);
      ctx.closePath(); ctx.clip();
      var den = (s1[0] - s0[0]) * (s2[1] - s0[1]) - (s2[0] - s0[0]) * (s1[1] - s0[1]);
      if (Math.abs(den) < 1e-6) { ctx.restore(); return; }
      var a = ((p1[0] - p0[0]) * (s2[1] - s0[1]) - (p2[0] - p0[0]) * (s1[1] - s0[1])) / den;
      var b = ((p2[0] - p0[0]) * (s1[0] - s0[0]) - (p1[0] - p0[0]) * (s2[0] - s0[0])) / den;
      var c = ((p1[1] - p0[1]) * (s2[1] - s0[1]) - (p2[1] - p0[1]) * (s1[1] - s0[1])) / den;
      var d = ((p2[1] - p0[1]) * (s1[0] - s0[0]) - (p1[1] - p0[1]) * (s2[0] - s0[0])) / den;
      ctx.transform(a, c, b, d, p0[0] - a * s0[0] - b * s0[1],
                    p0[1] - c * s0[0] - d * s0[1]);
      ctx.drawImage(img, 0, 0); ctx.restore();
    }

    function drawArm(side, hand, alpha) {
      if (!hand || alpha <= 0) return;
      var sx = (side < 0 ? 0.12 : 0.88) * W, sy = 0.80 * H;
      var hx = hand.x * W, hy = hand.y * H;
      var ex = sx + side * W * 0.13, ey = (sy + hy) / 2 + H * 0.04;
      ctx.save(); ctx.globalAlpha = alpha; ctx.lineCap = 'round';
      ctx.strokeStyle = sleeve; ctx.lineWidth = W * 0.068;
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.quadraticCurveTo(ex, ey, hx, hy); ctx.stroke();
      ctx.strokeStyle = skin; ctx.lineWidth = W * 0.042;
      var mx = ex + (hx - ex) * 0.45, my = ey + (hy - ey) * 0.45;
      ctx.beginPath(); ctx.moveTo(mx, my); ctx.lineTo(hx, hy); ctx.stroke();
      ctx.fillStyle = skin;
      ctx.beginPath(); ctx.arc(hx, hy, W * 0.038, 0, 7); ctx.fill();
      ctx.strokeStyle = skin; ctx.lineWidth = W * 0.016;
      var i, fx, fy;
      if (hand.hand === 'wave' || hand.hand === 'open') {
        for (i = -1; i <= 1; i++) {
          fx = hx + i * W * 0.03; fy = hy - H * 0.075;
          ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(fx, fy); ctx.stroke();
        }
      } else if (hand.hand === 'point') {
        ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(hx + W * 0.085, hy - H * 0.01); ctx.stroke();
      } else if (hand.hand === 'thumb') {
        ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(hx, hy - H * 0.085); ctx.stroke();
      }
      ctx.restore();
    }

    function renderAt(t, override) {
      if (!img || !crop) return;
      var p = pose(t);
      if (override) for (var k in override) p[k] = override[k];
      ctx.clearRect(0, 0, W, H);
      var pts = [], x, y;
      for (y = 0; y <= NY; y++) { pts.push([]);
        for (x = 0; x <= NX; x++) pts[y].push(warp(x / NX, y / NY, p, t)); }
      for (y = 0; y < NY; y++) for (x = 0; x < NX; x++) {
        var s = function (gx, gy) {
          return [crop.x + crop.w * gx / NX, crop.y + crop.h * gy / NY]; };
        tri(pts[y][x], pts[y][x + 1], pts[y + 1][x], s(x, y), s(x + 1, y), s(x, y + 1));
        tri(pts[y][x + 1], pts[y + 1][x + 1], pts[y + 1][x],
            s(x + 1, y), s(x + 1, y + 1), s(x, y + 1));
      }
      var headDx = p.sway * W * 0.8;
      if (live && p.mouth > 0.35) {                      // mouth cavity + tongue
        var mw = face.mouthW * W * 0.55, mh = 2 + p.mouth * face.mouthW * W * 0.26;
        ctx.save(); ctx.globalAlpha = 0.88; ctx.fillStyle = '#4a1d1a';
        ctx.beginPath();
        ctx.ellipse(face.cx * W + headDx, face.mouthY * H + mh * 0.35,
          mw / 2, mh / 2, 0, 0, 7); ctx.fill();
        ctx.fillStyle = '#a34a44';
        ctx.beginPath();
        ctx.ellipse(face.cx * W + headDx, face.mouthY * H + mh * 0.62,
          mw / 3.4, mh / 3.2, 0, 0, 7); ctx.fill(); ctx.restore();
      }
      if (live && p.blink > 0.55) {                      // closed eyelid lines
        ctx.save(); ctx.strokeStyle = 'rgba(40,25,18,.75)';
        ctx.lineWidth = Math.max(2, W * 0.006); ctx.lineCap = 'round';
        [-1, 1].forEach(function (s) {
          var ex = (face.cx + s * face.eyeDX) * W + headDx, ey = face.eyeY * H;
          ctx.beginPath(); ctx.moveTo(ex - W * 0.045, ey);
          ctx.quadraticCurveTo(ex, ey + H * 0.012, ex + W * 0.045, ey); ctx.stroke();
        }); ctx.restore();
      }
      drawArm(-1, p.armL, p.armAlpha);
      drawArm(1, p.armR, p.armAlpha);
      return p;
    }

    var last = 0;
    function loop(t) {
      if (!running) return;
      if (visible && !document.hidden && t - last > 33) { renderAt(t); last = t; }
      raf = requestAnimationFrame(loop);
    }
    function start() {
      if (running || !live) { if (img) renderAt(performance.now()); return; }
      running = true; raf = requestAnimationFrame(loop);
    }
    if (global.IntersectionObserver) {
      new IntersectionObserver(function (e) { visible = e[0].isIntersecting; })
        .observe(canvas);
    }

    return {
      setPhoto: function (src) {
        return new Promise(function (resolve, reject) {
          var i = new Image();
          i.onload = function () {
            img = i; coverCrop(); sampleSkin(); detectFace();
            renderAt(performance.now()); start(); resolve();
          };
          i.onerror = reject; i.src = src;
        });
      },
      setLive: function (v) {
        live = !!v;
        if (live) { nextBlink = performance.now() + 600; start(); }
        else { running = false; cancelAnimationFrame(raf); renderAt(performance.now()); }
      },
      isLive: function () { return live; },
      play: function (name) {
        if (!live) return false;
        mode = ({levelup:'celebrate',connecting:'greet',working:'thinking'})[name] || name;
        modeStart = performance.now();
        smileUntil = modeStart + 2600; start(); return true;
      },
      speak: function (text, voiceCfg) {
        if (!live) return false;
        var now = performance.now();
        speakStart = now;
        speakingUntil = now + Math.max(1400, text.length * 78);
        start();
        try {
          var u = new SpeechSynthesisUtterance(text), v = voiceCfg || {};
          var vs = speechSynthesis.getVoices();
          var pick = (v.prefer || ['en']).map(function (pref) {
            return vs.find(function (x) {
              return x.lang && x.lang.toLowerCase().indexOf(pref.toLowerCase()) === 0;
            });
          }).filter(Boolean)[0];
          if (pick) u.voice = pick;
          if (v.rate) u.rate = v.rate;
          if (v.pitch) u.pitch = v.pitch;
          u.onend = u.onerror = function () { speakingUntil = performance.now(); };
          speechSynthesis.cancel(); speechSynthesis.speak(u);
        } catch (e) {}
        return true;
      },
      calibrate: function (eyeY, mouthY, cx) {
        face.eyeY = clamp(eyeY, 0.1, 0.7);
        face.mouthY = clamp(mouthY, face.eyeY + 0.08, 0.85);
        if (cx) face.cx = clamp(cx, 0.25, 0.75);
        face.neckY = clamp(face.mouthY + 0.16, 0.5, 0.95);
        try { localStorage.setItem('tt-twin-face', JSON.stringify(face)); } catch (e) {}
        renderAt(performance.now());
      },
      face: function () { return face; },
      renderAt: renderAt,               // deterministic frame (tests/demo)
      poseAt: pose,
      destroy: function () { running = false; cancelAnimationFrame(raf); }
    };
  }
  global.TwinRig = { create: create };
})(typeof window !== 'undefined' ? window : this);

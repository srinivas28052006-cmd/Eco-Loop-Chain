/* EcoLoopChain visual effects. Purely decorative: every function is guarded so a failure here can
   never stop the page's own scripts (they live in app.js and the templates). */
(() => {
  const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const TOUCH = matchMedia("(hover: none)").matches;
  const safe = (fn) => { try { fn(); } catch (e) { console.warn("fx:", e); } };

  /* ---------------- tiny WebGL point renderer (shared by background + hero) ---------------- */
  const VS = `attribute vec3 p;attribute vec3 c;attribute float s;uniform mat4 m;uniform float dpr;uniform float k;varying vec3 vc;varying float vf;
    void main(){vec4 q=m*vec4(p,1.0);gl_Position=q;float d=max(q.w,0.1);gl_PointSize=min(s*dpr*(k/d),64.0);vc=c;vf=clamp(1.35-d/(k*1.3),0.28,1.0);}`;
  const FS = `precision mediump float;varying vec3 vc;varying float vf;
    void main(){vec2 u=gl_PointCoord-0.5;float r=length(u);if(r>0.5)discard;float a=smoothstep(0.5,0.22,r);gl_FragColor=vec4(vc*(0.82+0.3*smoothstep(0.5,0.0,r)),a*(0.25+0.75*vf));}`;
  function makeGL(canvas, k = 9) {
    const gl = canvas.getContext("webgl", {alpha: true, antialias: false, premultipliedAlpha: false});
    if (!gl) return null;
    const sh = (t, src) => { const x = gl.createShader(t); gl.shaderSource(x, src); gl.compileShader(x); return x; };
    const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) return null;
    gl.useProgram(pr);
    const buf = {}; for (const [k, n] of [["p", 3], ["c", 3], ["s", 1]]) {
      buf[k] = gl.createBuffer(); const loc = gl.getAttribLocation(pr, k);
      gl.bindBuffer(gl.ARRAY_BUFFER, buf[k]); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0);
    }
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.DEPTH_TEST);
    const um = gl.getUniformLocation(pr, "m"), ud = gl.getUniformLocation(pr, "dpr"); gl.uniform1f(gl.getUniformLocation(pr, "k"), k);
    return {
      gl, resize() {
        const d = Math.min(devicePixelRatio || 1, 2), w = canvas.clientWidth, h = canvas.clientHeight;
        if (canvas.width !== Math.round(w * d) || canvas.height !== Math.round(h * d)) { canvas.width = Math.round(w * d); canvas.height = Math.round(h * d); }
        gl.viewport(0, 0, canvas.width, canvas.height); gl.uniform1f(ud, d); return w / Math.max(h, 1);
      },
      draw(P, C, S, M, n) {
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.uniformMatrix4fv(um, false, M);
        gl.bindBuffer(gl.ARRAY_BUFFER, buf.p); gl.bufferData(gl.ARRAY_BUFFER, P, gl.DYNAMIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, buf.c); gl.bufferData(gl.ARRAY_BUFFER, C, gl.DYNAMIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, buf.s); gl.bufferData(gl.ARRAY_BUFFER, S, gl.DYNAMIC_DRAW);
        gl.drawArrays(gl.POINTS, 0, n);
      },
    };
  }
  // column-major 4x4 helpers
  const persp = (fov, a, n, f) => { const t = 1 / Math.tan(fov / 2); return [t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, (f + n) / (n - f), -1, 0, 0, 2 * f * n / (n - f), 0]; };
  const mul = (a, b) => { const o = new Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; };
  const rotY = (r) => [Math.cos(r), 0, -Math.sin(r), 0, 0, 1, 0, 0, Math.sin(r), 0, Math.cos(r), 0, 0, 0, 0, 1];
  const rotX = (r) => [1, 0, 0, 0, 0, Math.cos(r), Math.sin(r), 0, 0, -Math.sin(r), Math.cos(r), 0, 0, 0, 0, 1];
  const trans = (x, y, z) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];

  const mouse = {x: 0, y: 0, tx: 0, ty: 0};
  addEventListener("pointermove", (e) => { mouse.tx = e.clientX / innerWidth * 2 - 1; mouse.ty = e.clientY / innerHeight * 2 - 1; }, {passive: true});
  let visible = !document.hidden; document.addEventListener("visibilitychange", () => { visible = !document.hidden; });

  /* ---------------- THE WORLD: one 3D particle object behind every page that morphs as you scroll ----------------
     Shapes tell the story: a closed loop (circular economy), a globe (the network), a DNA helix (material passports),
     a city grid (the digital twin), a torus (processing), a galaxy (knowledge), atom rings (AI), a bale/cube (waste). */
  const W = window.fxWorld = {rx: 0, ry: 0, zoom: 0, drag: null};
  safe(() => {
    if (REDUCED || document.documentElement.dataset.noWorld) return;
    const cv = document.createElement("canvas"); cv.id = "fx-bg"; document.body.prepend(cv);
    const R = makeGL(cv, 30); if (!R) { cv.remove(); return; }
    const N = innerWidth < 700 ? 1500 : 3200, TAU = Math.PI * 2;
    const P = new Float32Array(N * 3), C = new Float32Array(N * 3), S = new Float32Array(N);
    const rnd = Array.from({length: N}, () => [Math.random(), Math.random(), Math.random(), Math.random()]);
    const knotAt = (u, o) => { const r = 2.1 + .75 * Math.cos(5 * u); o[0] = r * Math.cos(3 * u); o[1] = r * Math.sin(3 * u); o[2] = .9 * Math.sin(5 * u); };
    const SH = {
      loop(i, t, o) { const q = rnd[i]; knotAt(((q[0] + t * .016 * (.6 + q[3])) % 1) * TAU, o); o[0] += (q[1] - .5) * .34; o[1] += (q[2] - .5) * .34; o[2] += (q[3] - .5) * .34; },
      globe(i, t, o) { const y = 1 - 2 * (i + .5) / N, r = Math.sqrt(1 - y * y), th = i * 2.39996 + t * .05, R0 = 3.1 + (rnd[i][0] < .06 ? .35 : 0);
        o[0] = Math.cos(th) * r * R0; o[1] = y * R0; o[2] = Math.sin(th) * r * R0; },
      helix(i, t, o) { const q = rnd[i], k = i / N, a = k * TAU * 3.2 + t * .6, side = i % 3;
        if (side === 2) { const m = q[0] * 2 - 1; o[0] = Math.cos(a) * 1.6 * m; o[2] = Math.sin(a) * 1.6 * m; }
        else { const ph = side ? Math.PI : 0; o[0] = Math.cos(a + ph) * 1.6; o[2] = Math.sin(a + ph) * 1.6; }
        o[1] = (k - .5) * 8.5; o[0] += (q[1] - .5) * .15; o[2] += (q[2] - .5) * .15; },
      city(i, t, o) { const q = rnd[i], g = 11, cx = Math.floor(q[0] * g), cz = Math.floor(q[1] * g), h = (Math.sin(cx * 1.7) * Math.cos(cz * 1.3) + 1.2) * 1.3 + (cx * cz % 3) * .4;
        const lift = Math.max(0, Math.sin(t * 1.2 + cx * .7 + cz * .5)) * .25;
        o[0] = (cx - g / 2 + .5) * .62 + (q[2] - .5) * .3; o[2] = (cz - g / 2 + .5) * .62 + (q[3] - .5) * .3; o[1] = -1.8 + q[2] * (h + lift); },
      torus(i, t, o) { const q = rnd[i], u = q[0] * TAU + t * .25, v = q[1] * TAU; o[0] = (2.6 + .95 * Math.cos(v)) * Math.cos(u); o[2] = (2.6 + .95 * Math.cos(v)) * Math.sin(u); o[1] = .95 * Math.sin(v); },
      galaxy(i, t, o) { const q = rnd[i], arm = i % 4, d = Math.pow(q[0], .6) * 4.2, a = arm / 4 * TAU + d * 1.25 - t * .12 + (q[1] - .5) * .5 / (d + .3);
        o[0] = Math.cos(a) * d; o[2] = Math.sin(a) * d; o[1] = (q[2] - .5) * .5 * (1.4 - d / 4.2); },
      atom(i, t, o) { const q = rnd[i], ring = i % 4;
        if (ring === 3) { const y = q[0] * 2 - 1, r = Math.sqrt(1 - y * y) * .7, a = q[1] * TAU; o[0] = Math.cos(a) * r; o[1] = y * .7; o[2] = Math.sin(a) * r; return; }
        const a = q[0] * TAU + t * (.5 + ring * .2), x = Math.cos(a) * 3.2, y = Math.sin(a) * 1.15, tilt = ring * TAU / 3;
        o[0] = x * Math.cos(tilt) - y * Math.sin(tilt) * .3; o[1] = x * Math.sin(tilt) * .55 + y; o[2] = y * Math.cos(tilt) + (q[2] - .5) * .1; },
      bale(i, t, o) { const q = rnd[i], f = Math.floor(q[0] * 6), a = q[1] * 2 - 1, b = q[2] * 2 - 1, s = 2.1, j = Math.sin(t * 2 + i) * .03;
        const v = [[s, a * s, b * s], [-s, a * s, b * s], [a * s, s, b * s], [a * s, -s, b * s], [a * s, b * s, s], [a * s, b * s, -s]][f]; o[0] = v[0] + j; o[1] = v[1] * .8; o[2] = v[2]; },
    };
    // colour schemes: waste grey -> amber processing -> green resource
    const WASTE = [.42, .4, .37], AMBER = [.91, .53, .08], GREEN = [.09, .52, .29], MINT = [.18, .7, .44], WHITE = [.1, .36, .22];
    const mix = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
    const colorFor = (name, i, p, t) => {
      const q = rnd[i];
      if (name === "loop") { const u = Math.atan2(p[1], p[0]) / TAU + .5, k = (u * 3) % 1; return k < .33 ? mix(WASTE, AMBER, k / .33) : k < .6 ? mix(AMBER, GREEN, (k - .33) / .27) : GREEN; }
      if (name === "globe") return q[0] < .06 ? AMBER : mix(GREEN, MINT, q[1] * .6);
      if (name === "helix") return i % 3 === 2 ? MINT : i % 3 ? GREEN : AMBER;
      if (name === "city") return mix(GREEN, AMBER, Math.min(1, Math.max(0, (p[1] + 1.8) / 4)));
      if (name === "galaxy") return mix(WHITE, GREEN, Math.min(1, Math.hypot(p[0], p[2]) / 3));
      if (name === "atom") return i % 4 === 3 ? WHITE : [AMBER, GREEN, MINT][i % 4];
      if (name === "bale") return mix(WASTE, AMBER, q[3]);
      return mix(GREEN, MINT, q[2]);
    };
    // which shapes each page scrolls through
    const path = location.pathname;
    const SEQ = path === "/" ? ["loop", "bale", "atom", "globe", "helix", "loop", "city", "galaxy", "loop"]
      : path.startsWith("/generator") ? ["bale", "loop", "torus"]
      : path.startsWith("/manufacturer") ? ["torus", "atom", "loop"]
      : path.startsWith("/collector") ? ["torus", "globe"]
      : path.startsWith("/map") ? ["globe"]
      : path.startsWith("/twin") ? ["city", "loop", "globe", "city"]
      : path.startsWith("/copilot") ? ["galaxy", "atom"]
      : path.startsWith("/admin") ? ["atom", "city", "galaxy"]
      : path.startsWith("/approvals") ? ["helix", "loop"]
      : path.startsWith("/plans") || path.startsWith("/passport") ? ["helix", "globe"] : ["loop", "globe"];
    const a3 = [0, 0, 0], b3 = [0, 0, 0];
    let s = 0, t0 = performance.now(), last = t0, intro = 0;
    // drag to spin (on the landing hero, or anywhere with .fx-drag)
    addEventListener("pointerdown", (e) => { if (e.target.closest?.(".fx-drag") && !e.target.closest("a,button,input,select,textarea")) W.drag = [e.clientX, e.clientY]; });
    addEventListener("pointermove", (e) => { if (!W.drag) return; W.ry += (e.clientX - W.drag[0]) * .006; W.rx += (e.clientY - W.drag[1]) * .004; W.drag = [e.clientX, e.clientY]; });
    addEventListener("pointerup", () => { W.drag = null; });
    addEventListener("dblclick", (e) => { if (e.target.closest?.(".fx-drag")) W.zoom = W.zoom ? 0 : 1; });
    let zc = 0;
    const loop = (now) => {
      requestAnimationFrame(loop); if (!visible) return;
      const t = (now - t0) / 1000, dt = Math.min(.05, (now - last) / 1000); last = now;
      intro = Math.min(1, intro + dt * .7);
      mouse.x += (mouse.tx - mouse.x) * .05; mouse.y += (mouse.ty - mouse.y) * .05;
      const max = Math.max(1, document.documentElement.scrollHeight - innerHeight);
      const target = W.target != null ? Math.min(SEQ.length - 1, Math.max(0, W.target)) : SEQ.length > 1 ? Math.min(1, scrollY / max) * (SEQ.length - 1) : 0;
      s += (target - s) * Math.min(1, dt * 4);
      const ia = Math.min(SEQ.length - 1, Math.floor(s)), ib = Math.min(SEQ.length - 1, ia + 1), f = s - ia;
      const A = SH[SEQ[ia]], B = SH[SEQ[ib]];
      for (let i = 0; i < N; i++) {
        // each particle starts its trip at a slightly different moment, so the morph looks like a swarm, not a cross-fade
        const d = rnd[i][3] * .45, k = Math.min(1, Math.max(0, (f - d) / (1 - .45))), e = k * k * (3 - 2 * k);
        A(i, t, a3); if (e > 0) B(i, t, b3); else { b3[0] = a3[0]; b3[1] = a3[1]; b3[2] = a3[2]; }
        const swirl = Math.sin(e * Math.PI) * 1.4, ang = rnd[i][0] * TAU;
        const bi = Math.pow(1 - intro, 3) * 9; // big-bang on load: particles fly in from far away
        P[i * 3] = a3[0] + (b3[0] - a3[0]) * e + Math.cos(ang) * (swirl + bi);
        P[i * 3 + 1] = a3[1] + (b3[1] - a3[1]) * e + Math.sin(ang * 1.3) * (swirl * .6 + bi);
        P[i * 3 + 2] = a3[2] + (b3[2] - a3[2]) * e + Math.sin(ang) * (swirl + bi);
        const ca = colorFor(SEQ[ia], i, a3, t), cb = e > 0 ? colorFor(SEQ[ib], i, b3, t) : ca, c = mix(ca, cb, e);
        const tw = .75 + .25 * Math.sin(t * 3 + i);
        C[i * 3] = c[0] * tw; C[i * 3 + 1] = c[1] * tw; C[i * 3 + 2] = c[2] * tw;
        S[i] = (1.25 + rnd[i][2] * 1.5) * (1 + swirl * .25);
      }
      zc += (W.zoom - zc) * .06;
      if (!W.drag) { W.ry += dt * .12; W.rx += (0 - W.rx) * .02; }
      const a = R.resize(), wide = a > 1.2;
      // the object swings from side to side as you scroll, so it is never stuck behind the same text
      W.sideC = (W.sideC ?? 0) + (((W.side != null ? W.side : (wide ? Math.cos(s * Math.PI) : 0)) * (wide ? Math.min(3.2, (a - 1) * 4) : 0)) - (W.sideC ?? 0)) * Math.min(1, dt * 3); const side = W.sideC;
      const yoff = W.yoff != null ? W.yoff : wide ? 0 : (scrollY < innerHeight ? 2.2 : 0);
      W.nearC = (W.nearC ?? 0) + ((W.near || 0) - (W.nearC ?? 0)) * Math.min(1, dt * 3); const dist = (wide ? 11 : 14) - zc * 4 - Math.sin(f * Math.PI) * 1.5 - W.nearC;
      const M = mul(persp(.9, a, .1, 90), mul(trans(side, yoff, -dist), mul(rotX(.35 + W.rx + mouse.y * .12 + Math.sin(s * 1.7) * .25), rotY(W.ry + s * 1.1 + mouse.x * .2))));
      R.draw(P, C, S, M, N);
    };
    requestAnimationFrame(loop);
  });

  /* ---------------- scroll progress bar ---------------- */
  safe(() => {
    const b = document.createElement("div"); b.id = "fx-progress"; document.body.appendChild(b);
    const upd = () => { const max = Math.max(1, document.documentElement.scrollHeight - innerHeight); b.style.transform = `scaleX(${Math.min(1, scrollY / max)})`; };
    addEventListener("scroll", upd, {passive: true}); addEventListener("resize", upd); upd();
  });

  /* ---------------- scroll-scrubbed 3D: every panel flies in from depth and tips away as it leaves ---------------- */
  safe(() => {
    if (REDUCED) return;
    const SEL = "main .card, main .kpi, main .plan, main h1, main section>h2, main .kicker, main .lead, main .vs .mid, main .ring-stage, main .ring-ctrl, main #stepDetail, main .orbit, main > .row, main .alert.info";
    let els = [], born = performance.now();
    const collect = () => { els = [...document.querySelectorAll(SEL)].filter((el) => !el.closest(".no-fx,.final,.lp-hero") && (!el.closest(".drawer,.plan .plan,.card .card") || el.matches(".plan"))); els.forEach((el) => { el.__sticky = getComputedStyle(el).position === "sticky"; }); };
    collect(); let q; new MutationObserver(() => { clearTimeout(q); q = setTimeout(collect, 150); }).observe(document.querySelector("main") || document.body, {childList: true, subtree: true});
    const ease = (k) => 1 - Math.pow(1 - k, 3);
    const tick = (now) => {
      requestAnimationFrame(tick); if (!visible) return;
      // measure layout position (offsetTop chain), not the transformed box, or a card pushed down by its own
      // entrance transform would never count as "on screen"
      const vh = innerHeight, sy = scrollY, rects = els.map((el) => {
        let y = 0, n = el; while (n) { y += n.offsetTop; n = n.offsetParent; }
        if (el.__sticky) { const r = el.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, height: r.height}; }
        let x = 0; n = el; while (n) { x += n.offsetLeft; n = n.offsetParent; } return {top: y - sy, bottom: y - sy + el.offsetHeight, height: el.offsetHeight, cx: x + el.offsetWidth / 2};
      });
      els.forEach((el, i) => {
        if (el.classList.contains("tilting")) return;
        const r = rects[i]; if (!r.height) return;
        // load-in: things already on screen still fly in, one after another
        const order = Math.max(0, Math.min(12, Math.floor(r.top / 90)));
        const load = ease(Math.min(1, Math.max(0, (now - born - 120 - order * 70) / 750)));
        const enter = ease(Math.min(1, Math.max(0, (vh - r.top) / (vh * .55))));
        const leave = ease(Math.min(1, Math.max(0, (r.bottom - 62) / (vh * .3))));
        const p = Math.min(enter, load), L = leave;
        let tf = "", op = "";
        if (p < .999) { const k = 1 - p, dir = (r.cx ?? 0) < innerWidth / 2 - 40 ? -1 : (r.cx ?? 0) > innerWidth / 2 + 40 ? 1 : (i % 2 ? 1 : -1); tf = `perspective(1000px) translate3d(${dir * k * 120}px,${k * 160}px,${-k * 420}px) rotateX(${k * 50}deg) rotateY(${dir * k * 22}deg) scale(${1 - k * .12})`; op = Math.max(0, p * 1.15 - .1).toFixed(3); }
        else if (L < .999) { const k = 1 - L; tf = `perspective(1000px) translate3d(0,${-k * 60}px,${-k * 300}px) rotateX(${-k * 38}deg) scale(${1 - k * .1})`; op = (.1 + .9 * L).toFixed(3); }
        if (el.__tf !== tf) { el.style.transform = tf; el.__tf = tf; }
        if (el.__op !== op) { el.style.opacity = op; el.__op = op; }
      });
    };
    requestAnimationFrame(tick);
  });

  /* ---------------- cursor light ---------------- */
  safe(() => {
    if (TOUCH || REDUCED) return;
    const d = document.createElement("div"); d.id = "fx-cursor"; document.body.appendChild(d);
    let x = innerWidth / 2, y = innerHeight / 2, cx = x, cy = y;
    addEventListener("pointermove", (e) => { x = e.clientX; y = e.clientY; }, {passive: true});
    const step = () => { cx += (x - cx) * .14; cy += (y - cy) * .14; d.style.transform = `translate(${cx}px,${cy}px)`; requestAnimationFrame(step); };
    step();
  });

  /* ---------------- glass panels: light follows the pointer ---------------- */
  safe(() => {
    document.addEventListener("pointermove", (e) => {
      const el = e.target.closest?.(".card,.kpi,.plan"); if (!el) return;
      const r = el.getBoundingClientRect(); el.style.setProperty("--mx", (e.clientX - r.left) + "px"); el.style.setProperty("--my", (e.clientY - r.top) + "px");
    }, {passive: true});
  });

  /* ---------------- 3D tilt ---------------- */
  window.fxTilt = (root = document) => safe(() => {
    if (TOUCH || REDUCED) return;
    root.querySelectorAll(".tilt,.kpi,.role-card").forEach((el) => {
      if (el.dataset.tilt) return; el.dataset.tilt = 1; const max = +(el.dataset.tiltMax || 10);
      el.addEventListener("pointermove", (e) => {
        const r = el.getBoundingClientRect(), px = (e.clientX - r.left) / r.width - .5, py = (e.clientY - r.top) / r.height - .5;
        el.classList.add("tilting"); el.style.transform = `perspective(900px) rotateX(${-py * max}deg) rotateY(${px * max}deg) translateZ(6px)`;
      });
      el.addEventListener("pointerleave", () => { el.classList.remove("tilting"); el.style.transform = ""; });
    });
  });

  /* ---------------- magnetic buttons ---------------- */
  safe(() => {
    if (TOUCH || REDUCED) return;
    document.addEventListener("pointermove", (e) => {
      const b = e.target.closest?.(".btn.magnet"); if (!b) return;
      const r = b.getBoundingClientRect(); b.style.transform = `translate(${(e.clientX - r.left - r.width / 2) * .18}px,${(e.clientY - r.top - r.height / 2) * .25}px)`;
    });
    document.addEventListener("pointerout", (e) => { const b = e.target.closest?.(".btn.magnet"); if (b && !b.contains(e.relatedTarget)) b.style.transform = ""; });
  });

  window.fxReveal = () => {};

  /* ---------------- number count-up ---------------- */
  window.fxCount = (el, to, fmt = (v) => Math.round(v).toLocaleString("en-IN"), ms = 1600) => {
    if (!el) return; if (REDUCED || !isFinite(to)) { el.textContent = fmt(to); return; }
    const t0 = performance.now(); const tick = (now) => { const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 4); el.textContent = fmt(to * e); if (k < 1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  };

  /* ---------------- page transitions ---------------- */
  safe(() => {
    if (REDUCED) return;
    document.addEventListener("click", (e) => {
      const a = e.target.closest?.("a[href]"); if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const u = new URL(a.href, location.href);
      if (a.target || a.hasAttribute("download") || u.origin !== location.origin || u.pathname.startsWith("/api/") || (u.pathname === location.pathname && u.hash)) return;
      e.preventDefault(); document.documentElement.classList.add("leaving"); setTimeout(() => { location.href = u.href; }, 200);
    });
    addEventListener("pageshow", () => document.documentElement.classList.remove("leaving"));
  });

  /* ---------------- charts & maps follow the dark theme ---------------- */
  safe(() => {
    const dark = () => window.Chart && !Chart.__fx && (Chart.__fx = 1, Chart.defaults.color = "#4a5852", Chart.defaults.borderColor = "rgba(31,74,50,.1)");
    document.addEventListener("DOMContentLoaded", dark); addEventListener("load", dark);
    if (window.Chart) { Chart.defaults.color = "#4a5852"; Chart.defaults.borderColor = "rgba(31,74,50,.1)"; Chart.defaults.font.family = getComputedStyle(document.body).fontFamily; }
  });

  /* ---------------- 3D "waste → resource" loop for the landing hero ---------------- */
  window.fxHeroLoop = (canvas) => safe(() => {
    const R = makeGL(canvas, 30); if (!R) { canvas.classList.add("no-gl"); return; }
    // A (3,5) torus knot: one closed loop, like material circulating between factories.
    const knot = (u, out) => { const p = 3, q = 5, r = 2.1 + .75 * Math.cos(q * u); out[0] = r * Math.cos(p * u); out[1] = r * Math.sin(p * u); out[2] = .9 * Math.sin(q * u); return out; };
    const FLOW = innerWidth < 700 ? 1400 : 2600, DUST = 500, NODES = 9, N = FLOW + DUST + NODES;
    const P = new Float32Array(N * 3), C = new Float32Array(N * 3), S = new Float32Array(N), off = [], tmp = [0, 0, 0];
    for (let i = 0; i < FLOW; i++) off.push([Math.random(), (Math.random() - .5) * .34, (Math.random() - .5) * .34, (Math.random() - .5) * .34, .6 + Math.random() * .8]);
    for (let i = 0; i < DUST; i++) { const th = Math.random() * 6.283, ph = Math.acos(2 * Math.random() - 1), rr = 4 + Math.random() * 3.5;
      P.set([rr * Math.sin(ph) * Math.cos(th), rr * Math.sin(ph) * Math.sin(th), rr * Math.cos(ph)], (FLOW + i) * 3); C.set([.25, .6, .42], (FLOW + i) * 3); S[FLOW + i] = .8 + Math.random(); }
    let rx = .5, ry = 0, vx = 0, vy = .0035, drag = null, t0 = performance.now(), zoom = 0;
    canvas.addEventListener("pointerdown", (e) => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); canvas.style.cursor = "grabbing"; });
    canvas.addEventListener("pointermove", (e) => { if (!drag) return; vy = (e.clientX - drag[0]) * .0009; vx = (e.clientY - drag[1]) * .0009; ry += vy * 4; rx += vx * 4; drag = [e.clientX, e.clientY]; });
    const up = () => { drag = null; canvas.style.cursor = "grab"; }; canvas.addEventListener("pointerup", up); canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("dblclick", () => { zoom = zoom ? 0 : 1; });
    canvas.style.cursor = "grab";
    const mix = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
    const WASTE = [.55, .5, .45], AMBER = [1, .62, .2], GREEN = [.3, 1, .6], WHITE = [.85, 1, .92];
    let zcur = 0, onScreen = true;
    new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; }).observe(canvas);
    const loop = (now) => {
      requestAnimationFrame(loop); if (!visible || !onScreen) return;
      const t = (now - t0) / 1000;
      if (!drag) { ry += REDUCED ? 0 : vy; rx += vx; vy += (.0035 - vy) * .02; vx *= .95; rx += (.5 - rx) * .01; }
      for (let i = 0; i < FLOW; i++) {
        const o = off[i], u = ((o[0] + t * .018 * o[4]) % 1) * 6.2832; knot(u, tmp);
        const w = Math.sin(t * 1.3 + i) * .03;
        P[i * 3] = tmp[0] + o[1] + w; P[i * 3 + 1] = tmp[1] + o[2]; P[i * 3 + 2] = tmp[2] + o[3];
        // colour along the loop: grey waste → amber (sorted/processed) → green resource → white-hot "delivered" pulse
        const k = (u / 6.2832 * 3) % 1, pulse = Math.max(0, Math.sin(u * 3 - t * 2.2)) ** 18;
        const base = k < .33 ? mix(WASTE, AMBER, k / .33) : k < .6 ? mix(AMBER, GREEN, (k - .33) / .27) : GREEN;
        const c = mix(base, WHITE, pulse * .75); C[i * 3] = c[0]; C[i * 3 + 1] = c[1]; C[i * 3 + 2] = c[2];
        S[i] = (1.2 + o[4] * 1.2) * (1 + pulse * .7);
      }
      for (let j = 0; j < NODES; j++) { // factories sitting on the loop, breathing
        knot(j / NODES * 6.2832, tmp); const i = FLOW + DUST + j; P.set(tmp, i * 3);
        C.set(j % 3 === 0 ? AMBER : GREEN, i * 3); S[i] = 9 + Math.sin(t * 2 + j) * 2.2;
      }
      zcur += (zoom - zcur) * .06;
      const a = R.resize(); const dist = (a < 1 ? 13.5 : 10.5) - zcur * 4;
      const M = mul(persp(.9, a, .1, 80), mul(trans(a > 1.2 ? Math.min(3.4, (a - 1) * 4.2) : 0, a > 1.2 ? .1 : 2.4, -dist), mul(rotX(rx + mouse.y * .15), rotY(ry + mouse.x * .2))));
      R.draw(P, C, S, M, N);
    };
    requestAnimationFrame(loop);
  });

  const boot = () => { fxReveal(); fxTilt(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
  // Content drawn later by page scripts (plans, tables, cards) gets the same treatment.
  safe(() => { let q; new MutationObserver(() => { clearTimeout(q); q = setTimeout(() => { fxTilt(); }, 120); }).observe(document.querySelector("main") || document.body, {childList: true, subtree: true}); });
})();

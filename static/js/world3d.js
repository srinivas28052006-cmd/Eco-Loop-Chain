/* EcoLoopChain miniature world: a hand-built low-poly 3D island (no libraries) that the camera flies through
   as the visitor scrolls. Stations follow the real workflow around a ring road:
   waste generator → AI check gate + lab → sorting & container yard → processing plant → manufacturer, with
   the control tower (HQ) in the middle. Trucks drive the loop; their trailers change colour with the cargo
   (grey waste → amber sorted → green resource → white empty). Used only by the landing page (#fly section). */
(() => {
  "use strict";
  const fly = document.getElementById("fly"), cv = document.getElementById("w3d");
  if (!fly || !cv) return;
  const gl = cv.getContext("webgl", {antialias: true, alpha: false, powerPreference: "high-performance"});
  if (!gl) { document.documentElement.classList.add("no3d"); return; }
  const TAU = Math.PI * 2, PHONE = innerWidth < 760;
  const hex = (h) => [parseInt(h.slice(1, 3), 16) / 255, parseInt(h.slice(3, 5), 16) / 255, parseInt(h.slice(5, 7), 16) / 255];
  const C = {grass: hex("#78a857"), grass2: hex("#86b35f"), hill: hex("#7fae5a"), sand: hex("#e0d2a8"), dirt: hex("#a68a60"), water: hex("#4f9fcf"),
    road: hex("#7d848b"), mark: hex("#f2f2f2"), pad: hex("#d9dcdf"), white: hex("#eceef0"), roof: hex("#c9ced3"), glass: hex("#6f9fbd"),
    green: hex("#2f8a55"), green2: hex("#3a9a60"), dgreen: hex("#236b42"), amber: hex("#d08a2e"), grey: hex("#8a9096"), dark: hex("#2a2f33"),
    brown: hex("#9a7650"), blue: hex("#3f6fa8"), solar: hex("#27406a"), leaf: [hex("#3f7a3a"), hex("#4a8740"), hex("#56914a"), hex("#35693a")], trunk: hex("#6e4f36"),
    rock: hex("#a9a396"), cloud: hex("#ffffff"), red: hex("#b5473f"), win: hex("#4b6a82")};
  let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, rr = (a, b) => a + rnd() * (b - a), pick = (a) => a[Math.floor(rnd() * a.length)];

  /* ---------- geometry builders (flat-shaded triangles: x,y,z, nx,ny,nz, r,g,b) ---------- */
  function tri(M, a, b, c, col, ctr) {
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
    if (ctr) { const mx = (a[0] + b[0] + c[0]) / 3 - ctr[0], my = (a[1] + b[1] + c[1]) / 3 - ctr[1], mz = (a[2] + b[2] + c[2]) / 3 - ctr[2]; if (nx * mx + ny * my + nz * mz < 0) { nx = -nx; ny = -ny; nz = -nz; } }
    else if (ny < 0) { nx = -nx; ny = -ny; nz = -nz; }
    for (const v of [a, b, c]) M.push(v[0], v[1], v[2], nx, ny, nz, col[0], col[1], col[2]);
  }
  function triN(M, a, b, c, na, nb, nc, col) { M.push(a[0], a[1], a[2], na[0], na[1], na[2], col[0], col[1], col[2], b[0], b[1], b[2], nb[0], nb[1], nb[2], col[0], col[1], col[2], c[0], c[1], c[2], nc[0], nc[1], nc[2], col[0], col[1], col[2]); }
  const nrm = (v) => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
  const quad = (M, a, b, c, d, col, ctr) => { tri(M, a, b, c, col, ctr); tri(M, a, c, d, col, ctr); };
  function box(M, x, y, z, w, h, d, col, top, ry = 0) {
    const cs = Math.cos(ry), sn = Math.sin(ry), W = w / 2, D = d / 2, P = (dx, dy, dz) => [x + dx * cs - dz * sn, y + dy, z + dx * sn + dz * cs];
    const v = [P(-W, 0, -D), P(W, 0, -D), P(W, 0, D), P(-W, 0, D), P(-W, h, -D), P(W, h, -D), P(W, h, D), P(-W, h, D)], c = [x, y + h / 2, z];
    quad(M, v[4], v[5], v[6], v[7], top || col, c); quad(M, v[0], v[1], v[5], v[4], col, c); quad(M, v[1], v[2], v[6], v[5], col, c);
    quad(M, v[2], v[3], v[7], v[6], col, c); quad(M, v[3], v[0], v[4], v[7], col, c);
  }
  function cyl(M, x, y, z, r, h, seg, col, top) {
    const c = [x, y + h / 2, z];
    for (let i = 0; i < seg; i++) {
      const a0 = i / seg * TAU, a1 = (i + 1) / seg * TAU, p0 = [x + Math.cos(a0) * r, y, z + Math.sin(a0) * r], p1 = [x + Math.cos(a1) * r, y, z + Math.sin(a1) * r];
      const n0 = [Math.cos(a0), 0, Math.sin(a0)], n1 = [Math.cos(a1), 0, Math.sin(a1)], q0 = [p0[0], y + h, p0[2]], q1 = [p1[0], y + h, p1[2]];
      triN(M, p0, p1, q1, n0, n1, n1, col); triN(M, p0, q1, q0, n0, n1, n0, col); tri(M, [p0[0], y + h, p0[2]], [p1[0], y + h, p1[2]], [x, y + h, z], top || col, [x, y, z]);
    }
  }
  function cone(M, x, y, z, r, h, seg, col) {
    const c = [x, y + h * .3, z];
    for (let i = 0; i < seg; i++) { const a0 = i / seg * TAU, a1 = (i + 1) / seg * TAU, am = (a0 + a1) / 2, N = (a) => nrm([Math.cos(a) * h, r, Math.sin(a) * h]);
      triN(M, [x + Math.cos(a0) * r, y, z + Math.sin(a0) * r], [x + Math.cos(a1) * r, y, z + Math.sin(a1) * r], [x, y + h, z], N(a0), N(a1), N(am), col); }
  }
  function blob(M, x, y, z, rx, ry, rz, col, seg = 7, rings = 5, jit = .12) {
    const V = [];
    for (let j = 0; j <= rings; j++) { const row = [], ph = j / rings * Math.PI;
      for (let i = 0; i < seg; i++) { const th = i / seg * TAU, k = j === 0 || j === rings ? 1 : 1 + rr(-jit, jit);
        row.push([x + Math.sin(ph) * Math.cos(th) * rx * k, y + Math.cos(ph) * ry * k, z + Math.sin(ph) * Math.sin(th) * rz * k]); }
      V.push(row); }
    const n = (v) => nrm([(v[0] - x) / (rx * rx), (v[1] - y) / (ry * ry), (v[2] - z) / (rz * rz)]), T = (a, b, c2) => triN(M, a, b, c2, n(a), n(b), n(c2), col);
    for (let j = 0; j < rings; j++) for (let i = 0; i < seg; i++) { const i2 = (i + 1) % seg;
      if (j === 0) T(V[0][i], V[1][i], V[1][i2]); else if (j === rings - 1) T(V[j][i], V[j][i2], V[rings][i]);
      else { T(V[j][i], V[j][i2], V[j + 1][i2]); T(V[j][i], V[j + 1][i2], V[j + 1][i]); } }
  }
  function disk(M, x, y, z, r, seg, col) { for (let i = 0; i < seg; i++) { const a0 = i / seg * TAU, a1 = (i + 1) / seg * TAU; tri(M, [x, y, z], [x + Math.cos(a0) * r, y, z + Math.sin(a0) * r], [x + Math.cos(a1) * r, y, z + Math.sin(a1) * r], col); } }
  const flat = (M, x, z, w, d, y, col) => quad(M, [x - w / 2, y, z - d / 2], [x + w / 2, y, z - d / 2], [x + w / 2, y, z + d / 2], [x - w / 2, y, z + d / 2], col);
  // real-building details: roof parapet, wall pilasters every few metres, dark plinth
  function bldg(M, x, y, z, w, h, d, col, roof) { box(M, x, y, z, w, h, d, col, roof); box(M, x, y, z, w + .1, .5, d + .1, mul3(col, .78));
    for (const [sx, sz, L, ax] of [[0, d / 2, w, 0], [0, -d / 2, w, 0], [w / 2, 0, d, 1], [-w / 2, 0, d, 1]]) {
      box(M, x + sx, y + h, z + sz, ax ? .3 : L + .3, .45, ax ? L + .3 : .3, mul3(col, .95));
      const n = Math.floor(L / 3.2); for (let i = 1; i < n; i++) { const o = -L / 2 + i * L / n; box(M, x + sx + (ax ? 0 : o), y, z + sz + (ax ? o : 0), ax ? .18 : .22, h, ax ? .22 : .18, mul3(col, .9)); } } }
  const mul3 = (c, k) => [c[0] * k, c[1] * k, c[2] * k];

  /* ---------- the ring road ---------- */
  const HX = 42, HZ = 34, RAD = 12, LOOP = [];
  (() => { // rounded rectangle, starting top-left, heading east along the north edge
    const corner = (cx, cz, a0) => { for (let i = 0; i <= 8; i++) { const a = a0 + i / 8 * Math.PI / 2; LOOP.push([cx + Math.cos(a) * RAD, cz + Math.sin(a) * RAD]); } };
    const line = (x0, z0, x1, z1) => { const n = Math.ceil(Math.hypot(x1 - x0, z1 - z0) / 3); for (let i = 1; i < n; i++) LOOP.push([x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n]); };
    line(-HX + RAD, -HZ, HX - RAD, -HZ); corner(HX - RAD, -HZ + RAD, -Math.PI / 2); line(HX, -HZ + RAD, HX, HZ - RAD); corner(HX - RAD, HZ - RAD, 0);
    line(HX - RAD, HZ, -HX + RAD, HZ); corner(-HX + RAD, HZ - RAD, Math.PI / 2); line(-HX, HZ - RAD, -HX, -HZ + RAD); corner(-HX + RAD, -HZ + RAD, Math.PI);
  })();
  const SEGL = [], CUM = [0];
  for (let i = 0; i < LOOP.length; i++) { const a = LOOP[i], b = LOOP[(i + 1) % LOOP.length]; SEGL.push(Math.hypot(b[0] - a[0], b[1] - a[1])); CUM.push(CUM[i] + SEGL[i]); }
  const LEN = CUM[LOOP.length];
  function along(s) { s = ((s % LEN) + LEN) % LEN; let i = 0; while (CUM[i + 1] < s) i++; const a = LOOP[i], b = LOOP[(i + 1) % LOOP.length], f = (s - CUM[i]) / SEGL[i];
    const dx = b[0] - a[0], dz = b[1] - a[1], l = Math.hypot(dx, dz); return {x: a[0] + dx * f, z: a[1] + dz * f, dx: dx / l, dz: dz / l}; }
  const nearestS = (x, z) => { let best = 0, bd = 1e9; for (let s = 0; s < LEN; s += .5) { const p = along(s), d = (p.x - x) ** 2 + (p.z - z) ** 2; if (d < bd) { bd = d; best = s; } } return best; };
  const sdLoop = (x, z) => { const qx = Math.abs(x) - (HX - RAD), qz = Math.abs(z) - (HZ - RAD); return Math.hypot(Math.max(qx, 0), Math.max(qz, 0)) + Math.min(Math.max(qx, qz), 0) - RAD; };

  /* ---------- stations ---------- */
  const PADS = [ // x, z, w, d
    [-24, -49, 30, 24], [10, -48, 22, 22], [60, -6, 30, 40], [22, 49, 28, 24], [-22, 50, 34, 26], [0, 0, 30, 24], [-28, 6, 14, 20]];
  const ST = {gen: [-24, -49], ai: [10, -46], yard: [60, -6], proc: [22, 49], man: [-24, 50], hq: [0, 0]};

  const S = []; // static scene
  // sea, beach, island
  disk(S, 0, -.9, 0, 700, 48, C.water); disk(S, 0, -.05, 0, 100, 72, C.sand); disk(S, 0, 0, 0, 95, 72, C.grass);
  for (let i = 0; i < 72; i++) { const a0 = i / 72 * TAU, a1 = (i + 1) / 72 * TAU, R = 100; quad(S, [Math.cos(a0) * R, -.9, Math.sin(a0) * R], [Math.cos(a1) * R, -.9, Math.sin(a1) * R], [Math.cos(a1) * R, -.05, Math.sin(a1) * R], [Math.cos(a0) * R, -.05, Math.sin(a0) * R], C.dirt, [0, -10, 0]); }
  // grass variation patches
  for (let i = 0; i < 26; i++) { const a = rnd() * TAU, r = rr(10, 85); disk(S, Math.cos(a) * r, .01, Math.sin(a) * r, rr(5, 12), 9, C.grass2); }
  // road + lane marks
  for (let i = 0; i < LOOP.length; i++) {
    const a = along(CUM[i]), b = along(CUM[i + 1] - .001), w = 2.7, y = .07;
    const na = [-a.dz * w, a.dx * w], nb = [-b.dz * w, b.dx * w], A = LOOP[i], B = LOOP[(i + 1) % LOOP.length];
    quad(S, [A[0] + na[0], y, A[1] + na[1]], [B[0] + nb[0], y, B[1] + nb[1]], [B[0] - nb[0], y, B[1] - nb[1]], [A[0] - na[0], y, A[1] - na[1]], C.road);
    for (const e of [2.35, -2.35]) { const ea = [-a.dz * e, a.dx * e], eb = [-b.dz * e, b.dx * e], ta = [-a.dz * .09, a.dx * .09], tb = [-b.dz * .09, b.dx * .09];
      quad(S, [A[0] + ea[0] + ta[0], y + .02, A[1] + ea[1] + ta[1]], [B[0] + eb[0] + tb[0], y + .02, B[1] + eb[1] + tb[1]], [B[0] + eb[0] - tb[0], y + .02, B[1] + eb[1] - tb[1]], [A[0] + ea[0] - ta[0], y + .02, A[1] + ea[1] - ta[1]], C.mark); }
    if (i % 2 === 0) { const m = .12, nm = [-a.dz * m, a.dx * m]; quad(S, [A[0] + nm[0], y + .02, A[1] + nm[1]], [(A[0] + B[0]) / 2 + nm[0], y + .02, (A[1] + B[1]) / 2 + nm[1]], [(A[0] + B[0]) / 2 - nm[0], y + .02, (A[1] + B[1]) / 2 - nm[1]], [A[0] - nm[0], y + .02, A[1] - nm[1]], C.mark); }
  }
  PADS.forEach(([x, z, w, d]) => box(S, x, 0, z, w, .12, d, C.pad));
  const shadow = () => {}; // real shadow mapping now
  const P = .12; // pad top

  // 1) WASTE GENERATOR: sawtooth-roof shed, chimney, scrap piles, drums, cardboard bales
  (() => { const [x, z] = ST.gen;
    shadow(x - 4, z - 4, 20, 12); bldg(S, x - 4, P, z - 4, 18, 6, 11, C.white, C.roof);
    for (let i = 0; i < 6; i++) { const sx = x - 12.5 + i * 3; tri(S, [sx, P + 6, z - 9.5], [sx + 3, P + 6, z - 9.5], [sx + 3, P + 8, z - 9.5], C.roof, [sx + 1.5, P + 6, z - 4]); tri(S, [sx, P + 6, z + 1.5], [sx + 3, P + 6, z + 1.5], [sx + 3, P + 8, z + 1.5], C.roof, [sx + 1.5, P + 6, z - 4]);
      quad(S, [sx, P + 6, z - 9.5], [sx + 3, P + 8, z - 9.5], [sx + 3, P + 8, z + 1.5], [sx, P + 6, z + 1.5], C.roof, [sx + 3, P, z - 4]); quad(S, [sx + 3, P + 6, z - 9.5], [sx + 3, P + 8, z - 9.5], [sx + 3, P + 8, z + 1.5], [sx + 3, P + 6, z + 1.5], C.glass, [sx, P + 7, z - 4]); }
    box(S, x - 4, P + 5.2, z - 4, 18.2, .5, 11.2, C.grey); for (let i = 0; i < 3; i++) box(S, x - 9 + i * 5, P, z + 1.45, 3, 3.6, .2, C.dark);
    for (let i = 0; i < 5; i++) box(S, x + 5.06, P + 3.4, z - 8 + i * 2.2, .12, 1.2, 1.4, C.win);
    cyl(S, x - 11, P, z - 8, 1, 15, 14, C.white, C.dark); cyl(S, x - 11, P + 13, z - 8, 1.05, 1, 10, C.green);
    for (let k = 0; k < 4; k++) { const px = x + 6 + (k % 2) * 4.5, pz = z + 4 + Math.floor(k / 2) * 4.5; for (let j = 0; j < 9; j++) box(S, px + rr(-1.6, 1.6), P, pz + rr(-1.6, 1.6), rr(.6, 1.6), rr(.4, 1.6), rr(.6, 1.6), pick([C.grey, mul3(C.grey, .8), C.rock, C.brown]), null, rnd() * 3); }
    for (let i = 0; i < 5; i++) for (let j = 0; j < 2; j++) cyl(S, x - 12 + i * 1.3, P, z + 5 + j * 1.3, .55, 1.3, 8, i % 2 ? C.blue : C.amber, mul3(i % 2 ? C.blue : C.amber, .8));
    for (let i = 0; i < 3; i++) for (let h = 0; h < 2; h++) box(S, x - .5 + i * 1.7, P + h * .9, z + 4.4, 1.35, .85, 1.7, C.brown, mul3(C.brown, 1.12));
  })();
  // 2) AI CHECK: glass lab with a rooftop sensor dish + a scanner gate over the road (beam drawn live)
  (() => { const [x, z] = ST.ai;
    shadow(x, z - 3, 13, 11); box(S, x, P, z - 3, 12, 9, 10, C.glass, C.white);
    for (let f = 0; f <= 3; f++) box(S, x, P + f * 3 - .15, z - 3, 12.3, .3, 10.3, C.white);
    for (let i = 0; i < 5; i++) box(S, x - 6.1 + i * 3.05, P, z + 2.05, .3, 9, .25, C.white);
    cyl(S, x + 3, P + 9, z - 5, .35, 2, 6, C.white); blob(S, x + 3, P + 11.6, z - 5, 1.8, .7, 1.8, C.white, 10, 4, 0);
    box(S, x - 3, P + 9, z - 2, 3, .5, 3, C.green); // rooftop garden
    for (let i = 0; i < 3; i++) box(S, x + 1 + i * 1.6, P + 9, z - 7, 1.2, .9, 1.2, C.roof);
    for (const sz of [-29.4, -38.6]) box(S, x, 0, sz, .8, 7, .8, C.white);
    box(S, x, 7, -34, 1, .9, 10, C.white); box(S, x, 6.4, -34, .55, .6, 9.2, C.green);
  })();
  // 3) SORTING & CONTAINER YARD: stacked containers + gantry crane rails (trolley drawn live)
  (() => { const [x, z] = ST.yard, cols = [C.green, C.amber, C.white, C.green2, C.grey, C.white, C.dgreen];
    for (let r = 0; r < 5; r++) for (let c = 0; c < 3; c++) { const cx = x - 6 + c * 7.2, cz = z - 14 + r * 3.2, n = 1 + Math.floor(rnd() * 3); for (let h = 0; h < n; h++) { const col = pick(cols); box(S, cx, P + h * 2.6, cz, 6.6, 2.5, 2.8, col, mul3(col, 1.06)); } shadow(cx, cz, 6.6, 2.8); }
    for (const gx of [x - 11, x + 13]) for (const gz of [z - 17, z + 1]) box(S, gx, P, gz, .7, 9, .7, C.white);
    for (const gx of [x - 11, x + 13]) box(S, gx, P + 9, z - 8, .9, .9, 19, C.white);
    box(S, x + 1, P + 9.6, z - 17, 24.8, .8, .9, C.white); box(S, x + 1, P + 9.6, z + 1, 24.8, .8, .9, C.white);
    bldg(S, x + 6, P, z + 10, 12, 5, 7, C.white, C.roof); box(S, x + 6, P + 4.2, z + 10, 12.2, .5, 7.2, C.green); shadow(x + 6, z + 10, 12, 7);
  })();
  // 4) PROCESSING PLANT: silos, shredder hall with amber band, bale stacks (amber = sorted, green = finished)
  (() => { const [x, z] = ST.proc;
    for (let i = 0; i < 3; i++) { const sx = x + 3 + i * 4.8, sz = z + 4; shadow(sx, sz, 5, 5); cyl(S, sx, P, sz, 2.3, 10, 14, C.white, C.roof); cone(S, sx, P + 10, sz, 2.4, 1.6, 14, C.roof); cyl(S, sx, P + 7, sz, 2.36, .6, 14, C.amber); }
    shadow(x - 6, z + 2, 12, 9); bldg(S, x - 6, P, z + 2, 11, 6.5, 9, C.white, C.roof); box(S, x - 6, P + 4.8, z + 2, 11.2, .7, 9.2, C.amber);
    for (let i = 0; i < 2; i++) box(S, x - 9 + i * 5, P, z - 2.55, 3, 3.6, .2, C.dark);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 2; j++) for (let h = 0; h < 3 - j; h++) box(S, x - 11 + i * 1.7 + j * .85, P + h * 1.45, z - 6 - j * 1.7, 1.5, 1.4, 1.5, h + j < 2 ? C.amber : mul3(C.amber, 1.1));
    for (let i = 0; i < 3; i++) for (let h = 0; h < 2; h++) box(S, x + 3 + i * 1.7, P + h * 1.45, z - 6, 1.5, 1.4, 1.5, C.green2);
    // inclined conveyor (as a stepped belt)
    for (let i = 0; i < 9; i++) box(S, x + .5 + i * .6, P + 1 + i * .75, z + 4, .7, .3, 1.2, C.grey);
  })();
  // 5) MANUFACTURER: long factory with green band, solar roof, loading docks facing the road
  (() => { const [x, z] = ST.man;
    shadow(x, z + 3, 28, 14); bldg(S, x, P, z + 3, 27, 8, 13, C.white, C.roof); box(S, x, P + 6.4, z + 3, 27.2, 1, 13.2, C.green);
    for (let i = 0; i < 6; i++) for (let j = 0; j < 3; j++) box(S, x - 11 + i * 4.4, P + 8, z - .5 + j * 3.5, 3.8, .25, 2.8, C.solar, mul3(C.solar, 1.25));
    for (let i = 0; i < 5; i++) { box(S, x - 10 + i * 5, P, z - 3.55, 3.2, 4, .2, C.dark); box(S, x - 10 + i * 5, P + 4.3, z - 3.6, 1, .4, .2, C.amber); }
    box(S, x + 16, P, z - 7, 3, 2.6, 3, C.white, C.green); // gate house
    for (let i = 0; i < 11; i++) box(S, x - 12.5 + i * 2.5, P + 4.9, z - 3.56, 1.6, 1, .12, C.win);
    for (let i = 0; i < 4; i++) box(S, x + 11.5, P + 1.4, z - 1 + i * 2, .12, 1.2, 1.3, C.win);
  })();
  // 6) HQ control tower in the middle, with a parking lot and a little park
  (() => { const [x, z] = ST.hq;
    shadow(x + 1, z - 1, 11, 11); box(S, x, P, z, 10, 26, 10, C.glass, C.white);
    for (let f = 0; f <= 8; f++) box(S, x, P + f * 3.2 - .12, z, 10.3, .25, 10.3, C.white);
    for (const s of [-1, 1]) { box(S, x + s * 5.15, P, z, .3, 26, 10.3, C.white); box(S, x + s * 2.6, P, z + 5.15, .35, 26, .25, C.green); box(S, x + s * 2.6, P, z - 5.15, .35, 26, .25, C.green); }
    box(S, x, P + 26, z, 6, 1.2, 6, C.green, C.green2); cyl(S, x, P + 27.2, z, .2, 4, 6, C.white);
    for (let i = 0; i < 3; i++) for (let j = 0; j < 6; j++) { if (rnd() < .2) continue; box(S, x + 8 + i * 2.6, P, z - 7 + j * 2.3, 1.9, 1, 1.2, pick([C.white, C.blue, C.red, C.grey, C.dark, C.amber]), null, Math.PI / 2); }
    for (let i = 0; i < 8; i++) { const a = rnd() * TAU, r = rr(8, 13); tree(x + Math.cos(a) * r * .9 - 4, z + Math.sin(a) * r * .7, .8); }
  })();
  // west field: solar farm on the small pad
  (() => { const [x, z] = [-28, 6]; for (let i = 0; i < 3; i++) for (let j = 0; j < 5; j++) { box(S, x - 4 + i * 4, P, z - 8 + j * 4, .2, 1, .2, C.grey); box(S, x - 4 + i * 4, P + 1, z - 8 + j * 4, 3.5, .2, 2.6, C.solar, mul3(C.solar, 1.3)); } })();

  function tree(x, z, k = 1) {
    const leaf = pick(C.leaf);
    if (rnd() < .3) { cyl(S, x, 0, z, .25 * k, 1.4 * k, 6, C.trunk); cone(S, x, .9 * k, z, 1.9 * k, 3.2 * k, 10, leaf); cone(S, x, 2.4 * k, z, 1.5 * k, 2.8 * k, 10, mul3(leaf, 1.06)); cone(S, x, 3.8 * k, z, 1 * k, 2.2 * k, 10, mul3(leaf, 1.12)); }
    else { cyl(S, x, 0, z, .28 * k, 1.8 * k, 6, C.trunk); blob(S, x, 3.1 * k, z, 1.9 * k, 1.7 * k, 1.9 * k, leaf, 10, 6, .07); blob(S, x + rr(-.7, .7) * k, 4.1 * k, z + rr(-.7, .7) * k, 1.3 * k, 1.2 * k, 1.3 * k, mul3(leaf, 1.08), 9, 6, .07); }
  }
  const free = (x, z, m) => Math.hypot(x, z) < 90 && Math.abs(sdLoop(x, z)) > 4 + m && !PADS.some(([px, pz, w, d]) => Math.abs(x - px) < w / 2 + m && Math.abs(z - pz) < d / 2 + m);
  // hills around the edge, with wind turbines on a few
  const TURB = [];
  for (let i = 0, n = 0; i < 400 && n < 16; i++) { const a = rnd() * TAU, r = rr(70, 92), x = Math.cos(a) * r, z = Math.sin(a) * r;
    if (!free(x, z, 9)) continue; n++; const rx = rr(9, 15), ry = rr(4, 8); blob(S, x, -1, z, rx, ry, rr(9, 15), C.hill, 16, 9, .03); if (n % 3 === 0) TURB.push([x, ry - 1.6, z]); }
  TURB.forEach(([x, y, z]) => { cyl(S, x, y, z, .45, 15, 8, C.white); box(S, x, y + 15, z, 1, 1, 2.4, C.white); });
  // rocks and forest
  for (let i = 0; i < 30; i++) { const a = rnd() * TAU, r = rr(84, 97); blob(S, Math.cos(a) * r, -.4, Math.sin(a) * r, rr(1, 2.6), rr(.8, 1.8), rr(1, 2.4), C.rock, 8, 5, .15); }
  for (let i = 0, n = 0; i < 4000 && n < (PHONE ? 220 : 420); i++) { const x = rr(-92, 92), z = rr(-92, 92); if (!free(x, z, 1.5)) continue; n++; tree(x, z, rr(.75, 1.25)); }
  // clouds the camera dives through at the start (own mesh, drawn bright)
  const CL = [];
  for (let i = 0; i < 16; i++) { const a = i / 16 * TAU + rr(-.2, .2), r = rr(15, 80), x = Math.cos(a) * r, z = Math.sin(a) * r, y = rr(40, 52);
    for (let j = 0; j < 5; j++) blob(CL, x + rr(-7, 7), y + rr(-1, 2), z + rr(-4, 4), rr(4, 8), rr(3, 5), rr(4, 7), C.cloud, 14, 9, .03); }

  /* ---------- live (moving) meshes, built in local space ---------- */
  const TRUCK = [], TRAILER = [], BLADES = [], BEAM = [], TROLLEY = [], RING = [];
  const CB = [], CP = [], CW = [], CRATE = [], FORK = [], GL2 = hex("#2c3f4d"), HUB = hex("#5a6168");
  function wheel(M, x, y, z, r, w, seg = 14) { for (let i = 0; i < seg; i++) { const a0 = i / seg * TAU, a1 = (i + 1) / seg * TAU, P2 = (a, zz) => [x + Math.cos(a) * r, y + Math.sin(a) * r, zz];
    triN(M, P2(a0, z - w / 2), P2(a1, z - w / 2), P2(a1, z + w / 2), [Math.cos(a0), Math.sin(a0), 0], [Math.cos(a1), Math.sin(a1), 0], [Math.cos(a1), Math.sin(a1), 0], C.dark);
    triN(M, P2(a0, z - w / 2), P2(a1, z + w / 2), P2(a0, z + w / 2), [Math.cos(a0), Math.sin(a0), 0], [Math.cos(a1), Math.sin(a1), 0], [Math.cos(a0), Math.sin(a0), 0], C.dark);
    for (const sz of [-1, 1]) triN(M, [x, y, z + sz * w / 2], P2(a0, z + sz * w / 2), P2(a1, z + sz * w / 2), [0, 0, sz], [0, 0, sz], [0, 0, sz], Math.hypot(Math.cos(a0), 1) && r > .3 ? HUB : C.dark); } }
  // tractor unit: chassis, two-part cab, glass, grille, bumper, lights, mirrors, round wheels
  box(TRUCK, -.4, .45, 0, 7.4, .3, 1.3, C.dark);
  box(TRUCK, 2.95, .6, 0, 1.5, 1.35, 2.3, C.green); box(TRUCK, 2.85, 1.95, 0, 1.3, 1.15, 2.2, C.green, mul3(C.green, 1.1));
  box(TRUCK, 3.52, 2.05, 0, .06, .85, 1.95, GL2); for (const sz of [-1, 1]) { box(TRUCK, 2.95, 2.1, sz * 1.11, .8, .7, .04, GL2); box(TRUCK, 3.45, 2.2, sz * 1.27, .1, .45, .08, C.dark); box(TRUCK, 3.73, .85, sz * .82, .04, .2, .38, [1, .98, .88]); }
  box(TRUCK, 3.72, .7, 0, .04, .75, 1.5, C.dark); box(TRUCK, 3.74, .35, 0, .14, .3, 2.3, C.grey);
  for (const wx of [3.0, -1.6, -2.7]) for (const wz of [-.98, .98]) wheel(TRUCK, wx, .5, wz, .5, .42);
  // open trailer: floor, low sides, headboard (cargo drawn separately so you can see what it carries)
  box(TRAILER, -.85, .95, 0, 5.4, .22, 2.4, C.grey); for (const sz of [-1, 1]) box(TRAILER, -.85, 1.17, sz * 1.15, 5.4, .7, .1, [.93, .94, .95]);
  box(TRAILER, 1.8, 1.17, 0, .12, 1.7, 2.4, [.93, .94, .95]); box(TRAILER, -3.5, 1.17, 0, .1, .7, 2.4, [.93, .94, .95]);
  // cargo by stage: mixed scrap + drums (waste), strapped bales (sorted), wrapped pallets (finished raw material)
  for (let i = 0; i < 9; i++) box(CW, rr(-3.1, .9), 1.17, rr(-.6, .6), rr(.6, 1), rr(.45, .95), rr(.55, .85), pick([C.grey, C.brown, C.rock, mul3(C.grey, .75)]), null, rr(0, .7));
  for (let i = 0; i < 3; i++) cyl(CW, 1.25, 1.17, -.7 + i * .7, .3, .85, 10, i % 2 ? C.blue : C.amber);
  for (let i = 0; i < 3; i++) for (let j = 0; j < 2; j++) for (let h = 0; h < 2; h++) { const bx = -2.85 + i * 1.55, bz = -.55 + j * 1.1, by = 1.17 + h * .95;
    box(CB, bx, by, bz, 1.45, .9, 1.05, mul3(C.amber, h ? 1.04 : .96)); box(CB, bx, by - .01, bz, .08, .92, 1.07, C.dark); }
  for (let i = 0; i < 3; i++) { box(CP, -2.6 + i * 1.65, 1.17, 0, 1.45, .14, 2, C.brown); box(CP, -2.6 + i * 1.65, 1.31, 0, 1.35, 1.25, 1.9, mul3(C.green2, .95), mul3(C.green2, 1.1)); }
  box(CRATE, 0, 0, 0, 1.35, .85, 1.7, C.brown, mul3(C.brown, 1.12));
  // forklift that loads crates at the waste factory
  box(FORK, 0, .35, 0, 1.6, .85, 1.1, C.amber); box(FORK, -.25, 1.2, 0, .9, .08, 1.05, C.dark); for (const sz of [-.5, .5]) { box(FORK, .2, 1.2, sz, .06, 1, .06, C.dark); box(FORK, -.65, 1.2, sz, .06, 1, .06, C.dark); }
  box(FORK, .9, .2, 0, .12, 2.4, .9, C.grey); for (const sz of [-.3, .3]) box(FORK, 1.45, .25, sz, 1, .06, .14, C.dark);
  for (const wx of [.55, -.55]) for (const wz of [-.58, .58]) wheel(FORK, wx, .3, wz, .3, .22, 10);
  for (let i = 0; i < 3; i++) { const a = i / 3 * TAU; tri(BLADES, [0, 0, 0], [0, Math.cos(a - .08) * 7, Math.sin(a - .08) * 7], [0, Math.cos(a + .1) * 7, Math.sin(a + .1) * 7], C.white, [-1, 0, 0]); tri(BLADES, [0, 0, 0], [0, Math.cos(a + .1) * 7, Math.sin(a + .1) * 7], [0, Math.cos(a - .08) * 7, Math.sin(a - .08) * 7], C.white, [1, 0, 0]); }
  box(BEAM, 0, 0, 0, .12, 5.6, .12, hex("#3ddc84"));
  box(TROLLEY, 0, 0, 0, 2.2, 1, 2.2, C.amber); box(TROLLEY, 0, -4, 0, .15, 4, .15, C.dark); box(TROLLEY, 0, -4.4, 0, 6, .4, 2.4, C.amber);
  box(RING, 0, 0, 0, .7, .7, .7, [1, 1, 1]);

  /* ---------- GL plumbing: sun shadow map + main pass ---------- */
  const HI = "#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n";
  const VS = `attribute vec3 p;attribute vec3 n;attribute vec3 c;uniform mat4 vp;uniform mat4 m;uniform mat4 lvp;varying vec3 vc;varying vec3 vn;varying vec3 wp;varying vec4 ls;
    void main(){vec4 w=m*vec4(p,1.0);wp=w.xyz;vn=mat3(m)*n;vc=c;ls=lvp*w;gl_Position=vp*w;}`;
  const FS = HI + `varying vec3 vc;varying vec3 vn;varying vec3 wp;varying vec4 ls;uniform vec3 L;uniform vec3 sky;uniform vec3 eye;uniform vec3 tint;uniform float emit;uniform vec2 fog;
    uniform sampler2D smap;uniform float smSize;uniform float useSh;
    float unpack(vec4 v){return dot(v,vec4(1.0,1.0/255.0,1.0/65025.0,1.0/16581375.0));}
    float hash(vec2 q){return fract(sin(dot(q,vec2(127.1,311.7)))*43758.5453);}
    float noise(vec2 q){vec2 i=floor(q),f=fract(q);f=f*f*(3.0-2.0*f);return mix(mix(hash(i),hash(i+vec2(1.0,0.0)),f.x),mix(hash(i+vec2(0.0,1.0)),hash(i+vec2(1.0,1.0)),f.x),f.y);}
    float shade(float nl){vec3 q=ls.xyz/ls.w*0.5+0.5;if(useSh<0.5||q.x<0.0||q.x>1.0||q.y<0.0||q.y>1.0||q.z>1.0)return 1.0;
      float b=0.0008+0.0025*(1.0-nl),s=0.0;for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++){s+=(q.z-b>unpack(texture2D(smap,q.xy+vec2(float(x),float(y))*1.25/smSize)))?0.0:1.0;}return s/9.0;}
    void main(){vec3 N=normalize(vn);float nl=dot(N,L);float d=max(nl,0.0);vec3 base=vc*tint;
      float up=step(0.7,N.y);float nz=noise(wp.xz*0.35)*0.6+noise(wp.xz*1.6)*0.4;base*=mix(1.0,0.9+0.16*nz,up);
      float ao=mix(mix(0.66,1.0,smoothstep(0.0,2.6,wp.y)),1.0,up);
      float sh=d>0.0?shade(d):0.0;
      vec3 amb=mix(vec3(0.40,0.40,0.40),vec3(0.58,0.63,0.70),N.y*0.5+0.5);
      vec3 col=base*(amb*ao+vec3(1.0,0.95,0.86)*0.62*d*sh);
      vec3 H=normalize(L+normalize(eye-wp));col+=vec3(0.18)*pow(max(dot(N,H),0.0),40.0)*sh*(1.0-up);
      col=mix(col,base*1.05,emit);
      float f=smoothstep(fog.x,fog.y,distance(wp,eye));gl_FragColor=vec4(mix(col,sky,f),1.0);}`;
  const DVS = `attribute vec3 p;uniform mat4 lvp;uniform mat4 m;void main(){gl_Position=lvp*m*vec4(p,1.0);}`;
  const DFS = HI + `void main(){vec4 e=fract(gl_FragCoord.z*vec4(1.0,255.0,65025.0,16581375.0));e-=e.yzww*vec4(1.0/255.0,1.0/255.0,1.0/255.0,0.0);gl_FragColor=e;}`;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
  const mk = (v, f) => { const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, v)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, f));
    gl.bindAttribLocation(pr, 0, "p"); gl.bindAttribLocation(pr, 1, "n"); gl.bindAttribLocation(pr, 2, "c"); gl.linkProgram(pr); return gl.getProgramParameter(pr, gl.LINK_STATUS) ? pr : null; };
  const prog = mk(VS, FS), dprog = mk(DVS, DFS);
  if (!prog) { document.documentElement.classList.add("no3d"); return; }
  const U = {}, DU = {};
  ["vp", "m", "lvp", "L", "sky", "eye", "tint", "emit", "fog", "smap", "smSize", "useSh"].forEach((k) => U[k] = gl.getUniformLocation(prog, k));
  if (dprog) ["m", "lvp"].forEach((k) => DU[k] = gl.getUniformLocation(dprog, k));
  const upload = (arr) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.STATIC_DRAW); return {b, n: arr.length / 9}; };
  const MS = upload(S), MT = upload(TRUCK), MR = upload(TRAILER), MB = upload(BLADES), MBe = upload(BEAM), MTr = upload(TROLLEY), MRi = upload(RING), MCl = upload(CL), MCW = upload(CW), MCB = upload(CB), MCP = upload(CP), MCr = upload(CRATE), MFk = upload(FORK);
  S.length = 0;
  for (let k = 0; k < 3; k++) gl.enableVertexAttribArray(k);
  gl.enable(gl.DEPTH_TEST);
  // shadow map target
  const SM = PHONE ? 1024 : 2048; let fb = null, smTex = null;
  if (dprog) { smTex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, smTex); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, SM, SM, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    const rb = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, rb); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, SM, SM);
    fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, smTex, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, rb);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) fb = null; gl.bindFramebuffer(gl.FRAMEBUFFER, null); }
  const SKY = hex("#dde9f1"); const Lv = [-.5, 1, .38], Ll = Math.hypot(...Lv), LN = Lv.map((v) => v / Ll);
  gl.useProgram(prog); gl.uniform3fv(U.sky, SKY); gl.uniform3fv(U.L, LN); gl.uniform1i(U.smap, 0); gl.uniform1f(U.smSize, SM); gl.uniform1f(U.useSh, fb ? 1 : 0);
  const ID = new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  let CU = U; // uniforms of the program in use
  function draw(M, model, tint, emit) {
    gl.bindBuffer(gl.ARRAY_BUFFER, M.b);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 36, 0); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 36, 12); gl.vertexAttribPointer(2, 3, gl.FLOAT, false, 36, 24);
    gl.uniformMatrix4fv(CU.m, false, model || ID); if (CU === U) { gl.uniform3fv(U.tint, tint || [1, 1, 1]); gl.uniform1f(U.emit, emit || 0); } gl.drawArrays(gl.TRIANGLES, 0, M.n);
  }
  // matrices (column-major)
  const mat = (x, y, z, ry = 0, rx = 0, s = 1) => { const cy = Math.cos(ry), sy = Math.sin(ry), cx = Math.cos(rx), sx = Math.sin(rx);
    // R = Ry * Rx, then scale, then translate
    return new Float32Array([cy * s, 0, -sy * s, 0, sy * sx * s, cx * s, cy * sx * s, 0, sy * cx * s, -sx * s, cy * cx * s, 0, x, y, z, 1]); };
  function persp(fov, a, n, f) { const t = 1 / Math.tan(fov / 2); return new Float32Array([t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, (f + n) / (n - f), -1, 0, 0, 2 * f * n / (n - f), 0]); }
  function lookAt(e, c) { let zx = e[0] - c[0], zy = e[1] - c[1], zz = e[2] - c[2], l = Math.hypot(zx, zy, zz); zx /= l; zy /= l; zz /= l;
    let xx = zz, xy = 0, xz = -zx; l = Math.hypot(xx, xz) || 1; xx /= l; xz /= l; const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
    return new Float32Array([xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0, -(xx * e[0] + xy * e[1] + xz * e[2]), -(yx * e[0] + yy * e[1] + yz * e[2]), -(zx * e[0] + zy * e[1] + zz * e[2]), 1]); }
  const ortho = (l, r, b, t, n, f) => new Float32Array([2 / (r - l), 0, 0, 0, 0, 2 / (t - b), 0, 0, 0, 0, -2 / (f - n), 0, -(r + l) / (r - l), -(t + b) / (t - b), -(f + n) / (f - n), 1]);
  function mul(a, b) { const o = new Float32Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; }

  /* ---------- camera flight: one keyframe per chapter ---------- */
  const KF = [ // p, eye, target
    [0, [0, 125, 95], [0, 0, 0]],
    [1 / 14, [72, 58, 88], [0, 0, 2]],
    [3 / 14, [-4, 17, -22], [-24, 2, -48]],
    [5 / 14, [27, 12, -20], [9, 3, -40]],
    [7 / 14, [34, 19, 20], [60, 1, -6]],
    [9 / 14, [44, 15, 27], [22, 2, 48]],
    [11 / 14, [-1, 15, 27], [-24, 2, 50]],
    [13 / 14, [36, 36, 44], [0, 9, 0]],
    [1, [44, 42, 54], [0, 9, 0]]];
  const ease = (u) => u < .5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
  const cr = (a, b, c, d, t) => a.map((_, i) => .5 * ((2 * b[i]) + (-a[i] + c[i]) * t + (2 * a[i] - 5 * b[i] + 4 * c[i] - d[i]) * t * t + (-a[i] + 3 * b[i] - 3 * c[i] + d[i]) * t * t * t));
  function camAt(p) {
    let k = 0; while (k < KF.length - 2 && p > KF[k + 1][0]) k++;
    const u = ease(Math.min(1, Math.max(0, (p - KF[k][0]) / (KF[k + 1][0] - KF[k][0])))), g = (i) => KF[Math.max(0, Math.min(KF.length - 1, i))];
    return [cr(g(k - 1)[1], g(k)[1], g(k + 1)[1], g(k + 2)[1], u), cr(g(k - 1)[2], g(k)[2], g(k + 1)[2], g(k + 2)[2], u)];
  }

  /* ---------- trucks ---------- */
  const sOf = {gen: nearestS(ST.gen[0], -34), ai: nearestS(10, -34), proc: nearestS(ST.proc[0], 34), man: nearestS(ST.man[0], 34)};
  const inRange = (s, a, b) => a <= b ? s >= a && s < b : s >= a || s < b;
  const stageOf = (s) => inRange(s, sOf.gen, sOf.ai) ? 0 : inRange(s, sOf.ai, sOf.proc) ? 1 : inRange(s, sOf.proc, sOf.man) ? 2 : 3;
  const RT = [], sY = nearestS(42, -6); for (let q = sY; ; q += .8) { const s2 = q % LEN; if (!inRange(s2, sY, sOf.man)) break; const A2 = along(s2), B2 = along(s2 + .8);
    quad(RT, [A2.x - A2.dz * .45, .13, A2.z + A2.dx * .45], [B2.x - B2.dz * .45, .13, B2.z + B2.dx * .45], [B2.x + B2.dz * .45, .13, B2.z - B2.dx * .45], [A2.x + A2.dz * .45, .13, A2.z - A2.dx * .45], hex("#2fd27a")); if (q - sY > LEN) break; }
  const MRt = upload(RT);
  const LOADS = [() => MCW, () => MCB, () => MCP, () => null];
  const NT = PHONE ? 8 : 12, TR = Array.from({length: NT}, (_, i) => ({s: i / NT * LEN, v: 6.5}));
  const PARKED = [[-34, 43, Math.PI / 2, 2], [-19, 43, Math.PI / 2, 3], [-14, 43, Math.PI / 2, 2], [52, 9.5, 0, 1], [52, 12.5, 0, 1]];

  /* ---------- page wiring: scroll progress, chapter cards, live counter ---------- */
  const cards = [...document.querySelectorAll(".ccard")], km = document.getElementById("liveKm"), stage = document.getElementById("liveStage"), bar = document.getElementById("flyBar");
  const BL = [...document.querySelectorAll(".blabel")].map((el) => ({el, w: el.dataset.at.split(",").map(Number), ch: +(el.dataset.ch || 0)})); const intro = document.getElementById("intro"), hint = document.getElementById("flyHint");
  const STAGES = [["Overview", "#94a3b8"], ["Waste", "#8f969c"], ["AI check", "#22a565"], ["Matched", "#3b7fd9"], ["Processing", "#e8901a"], ["Delivered", "#1f9d55"], ["Recovered", "#1f9d55"]];
  let VPM = null, chT = 0, FR = 0, LVP = null, active = true, ps = 0, last = performance.now(), cur = -1, mx = 0, my = 0, tmx = 0, tmy = 0;
  new IntersectionObserver(([e]) => { active = e.isIntersecting; }).observe(fly);
  addEventListener("pointermove", (e) => { tmx = e.clientX / innerWidth - .5; tmy = e.clientY / innerHeight - .5; }, {passive: true});
  const absTop = (el) => { let y = 0; while (el) { y += el.offsetTop; el = el.offsetParent; } return y; };
  function resize() { const d = Math.min(PHONE ? 1.5 : 1.75, devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
    if (cv.width !== Math.round(w * d) || cv.height !== Math.round(h * d)) { cv.width = Math.round(w * d); cv.height = Math.round(h * d); } gl.viewport(0, 0, cv.width, cv.height); }
  window.EcoWorld = {progress: 0};
  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min(.05, (now - last) / 1000); last = now; if (!active || document.hidden) return;
    const p = Math.min(1, Math.max(0, (scrollY - absTop(fly)) / Math.max(1, fly.offsetHeight - innerHeight)));
    ps += (p - ps) * Math.min(1, dt * 5); window.EcoWorld.progress = ps;
    mx += (tmx - mx) * dt * 2; my += (tmy - my) * dt * 2;
    const t = now / 1000, [e0, tg] = camAt(ps), eye = [e0[0] + Math.sin(t * .3) * .6 + mx * 3, e0[1] + Math.sin(t * .4) * .4 - my * 2, e0[2] + Math.cos(t * .3) * .6];
    const asp = cv.width / cv.height, fov = asp < .8 ? 1.05 : .78;
    for (const tr of TR) tr.s = (tr.s + tr.v * dt) % LEN;
    const scene = () => {
    draw(MS); { const k = Math.min(1, ps / .065), sc = 1 + k * k * 2.2;  }
    // trucks
    for (const tr of TR) { const q = along(tr.s), a = Math.atan2(-q.dz, q.dx), ox = -q.dz * 1.25, oz = q.dx * 1.25;
      const M = mat(q.x + ox, .08, q.z + oz, a), L2 = LOADS[stageOf(tr.s)](); draw(MT, M); draw(MR, M); if (L2) draw(L2, M); }
    for (const [x, z, a, c] of PARKED) { const M = mat(x, .14, z, a), L2 = LOADS[c](); draw(MT, M); draw(MR, M); if (L2) draw(L2, M); }
    // loading bay at the waste factory: forklift shuttles crates from the stack onto the truck, one per trip
    { const TM = mat(-32.5, .14, -39.3, 0); draw(MT, TM); draw(MR, TM); const cyc = t / 5, n = Math.floor(cyc) % 8, ph = cyc % 1, loaded = Math.min(6, n);
      for (let i = 0; i < loaded; i++) draw(MCr, mul(TM, mat(-2.75 + (i % 3) * 1.6, 1.17 + Math.floor(i / 3) * .87, 0)));
      // forklift: face the stack, lift, turn, drive along the bay, turn to the truck, set the crate down, reverse back
      const go = ph < .5 ? ph / .5 : 1 - (ph - .5) / .5, sm = (a, b, v) => Math.min(1, Math.max(0, (v - a) / (b - a))), mv = sm(.22, .78, go), e = mv * mv * (3 - 2 * mv);
      const hd = go < .22 ? Math.PI / 2 + sm(0, .22, go) * Math.PI / 2 : go < .78 ? Math.PI : Math.PI + sm(.78, 1, go) * Math.PI / 2;
      const FM = mat(-22.8 + (-29.6 + 22.8) * e, P, -42.6, hd), carry = ph < .5 && n < 6, lift = go > .9 ? .3 : 1.1;
      draw(MFk, FM); if (carry) draw(MCr, mul(FM, mat(1.5, lift, 0, 0, 0, .7))); }
    if (cur === 3) draw(MRt, null, [1, 1, 1], .55 + .45 * Math.sin(t * 3));
    TURB.forEach(([x, y, z], i) => draw(MB, mat(x + .9, y + 15.5, z, 0, t * 1.6 + i)));
    const pulse = .5 + .5 * Math.sin(t * 4); for (const sz of [-29.85, -38.15]) draw(MBe, mat(10, .6, sz, 0), [1, 1, 1], .5 + pulse * .5);
    draw(MTr, mat(ST.yard[0] + 1 + Math.sin(t * .5) * 9, P + 9.2, ST.yard[1] - 8 + Math.sin(t * .23) * 6));
    draw(MRi, mat(0, P + 31.3, 0, 0, 0, .5), [1, .25, .2], Math.sin(t * 3) > .3 ? 1 : 0); // aircraft warning light
    };
    // pass 1: depth from the sun into the shadow map
    if (!LVP) LVP = mul(ortho(-112, 112, -112, 112, 20, 420), lookAt([LN[0] * 220, LN[1] * 220, LN[2] * 220], [0, 0, 0]));
    if (fb && (++FR % 2 === 1 || FR < 3)) { gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.viewport(0, 0, SM, SM); gl.clearColor(1, 1, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(dprog); CU = DU; gl.uniformMatrix4fv(DU.lvp, false, LVP); scene(); gl.bindFramebuffer(gl.FRAMEBUFFER, null); }
    // pass 2: the picture
    resize(); gl.clearColor(SKY[0], SKY[1], SKY[2], 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(prog); CU = U; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, smTex);
    VPM = mul(persp(fov, asp, 1, 900), lookAt(eye, tg)); gl.uniformMatrix4fv(U.vp, false, VPM); gl.uniformMatrix4fv(U.lvp, false, LVP); gl.uniform3fv(U.eye, eye); gl.uniform2fv(U.fog, [110, 360]);
    scene();
    // overlay
    const ch = Math.min(6, Math.floor(ps * 7));
    if (ch !== cur) { cur = ch; chT = t; window.EcoWorld.onChapter?.(ch); cards.forEach((c, i) => c.classList.toggle("on", i === ch)); if (stage) { stage.textContent = STAGES[ch][0]; stage.style.setProperty("--dot", STAGES[ch][1]); } }
    // live tags: pinned to stations in 3D, lines tick through the step while you read
    for (const tg2 of document.querySelectorAll(".tag3d")) { const on = +tg2.dataset.ch === cur, w = tg2.dataset.at.split(",").map(Number);
      const c2 = [0, 1, 2, 3].map((r) => VPM[r] * w[0] + VPM[4 + r] * w[1] + VPM[8 + r] * w[2] + VPM[12 + r]);
      tg2.classList.toggle("on", on && c2[3] > 0); if (!on || c2[3] <= 0) continue;
      const tw = tg2.offsetWidth, th = tg2.offsetHeight, px = Math.min(cv.clientWidth - tw / 2 - 12, Math.max(tw / 2 + 12, (c2[0] / c2[3] * .5 + .5) * cv.clientWidth)), py = Math.min(cv.clientHeight - 20, Math.max(th + 90, (.5 - c2[1] / c2[3] * .5) * cv.clientHeight));
      tg2.style.transform = `translate(${px}px,${py}px) translate(-50%,-100%)`;
      tg2.querySelectorAll("li").forEach((li, i) => li.classList.toggle("done", t - chT > .7 + i * .9)); }
    // building labels pinned to each site
    { const W2 = cv.clientWidth, H2 = cv.clientHeight, show = ps > .05; for (const bl of BL) { const c2 = [0, 1, 2, 3].map((r) => VPM[r] * bl.w[0] + VPM[4 + r] * bl.w[1] + VPM[8 + r] * bl.w[2] + VPM[12 + r]);
      const x = (c2[0] / c2[3] * .5 + .5) * W2, y = (.5 - c2[1] / c2[3] * .5) * H2, vis = show && c2[3] > 0 && x > 40 && x < W2 - 40 && y > 70 && y < H2 - 10 && bl.ch !== cur;
      if (bl.on !== vis) { bl.on = vis; bl.el.classList.toggle("on", vis); } if (vis) bl.el.style.transform = `translate(${x}px,${y}px) translate(-50%,-100%)`; } }
    if (km) km.textContent = String(Math.round(ps * 342)).padStart(3, "0");
    if (bar) bar.style.transform = `scaleX(${ps})`;
    if (intro && window.introFrame) window.introFrame(Math.min(1, ps / .1));
    if (hint) hint.style.opacity = ps > .97 ? 0 : 1;
  }
  requestAnimationFrame(frame);
})();

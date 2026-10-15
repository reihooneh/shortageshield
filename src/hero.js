/* Overview hero: a 3D blister pack. Each row is one medicine, each pocket a brand.
   A pill leaves its pocket (a shortage); brands of the same medicine then wobble and may follow (the domino). */
(function () {
  const host = document.getElementById("hero3d");
  if (!host || !window.THREE) { if (host) host.classList.add("no3d"); return; }
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch (e) { host.classList.add("no3d"); return; }
  const T = THREE;
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.outputEncoding = T.sRGBEncoding;
  renderer.domElement.className = "three";
  host.appendChild(renderer.domElement);
  const scene = new T.Scene();
  const cam = new T.PerspectiveCamera(32, 1, 0.1, 100);
  cam.position.set(0, 7.6, 10.4); cam.lookAt(0, -0.2, 0);

  const COLS = 5, ROWS = 4, GAP = 1.25;
  const W = COLS * GAP + 0.6, D = ROWS * GAP + 0.6;
  const group = new T.Group(); scene.add(group);
  group.rotation.set(-0.08, -0.32, 0.05);

  const foilMat = new T.MeshStandardMaterial({ color: 0xc9d3e3, metalness: 0.85, roughness: 0.32 });
  const tray = new T.Mesh(new T.BoxGeometry(W, 0.12, D), foilMat);
  group.add(tray);
  // embossed print lines on the foil
  const lineMat = new T.MeshStandardMaterial({ color: 0x9aa6bb, metalness: 0.9, roughness: 0.5 });
  for (let r = 0; r <= ROWS; r++) {
    const l = new T.Mesh(new T.BoxGeometry(W - 0.2, 0.02, 0.025), lineMat);
    l.position.set(0, 0.07, -D / 2 + 0.3 + r * GAP - GAP / 2 + (r === 0 ? GAP / 2 - 0.15 : 0));
    if (r > 0 && r < ROWS) group.add(l);
  }
  const domeMat = new T.MeshPhysicalMaterial({ color: 0xffffff, metalness: 0, roughness: 0.08, transmission: 0.9, transparent: true, opacity: 0.35, clearcoat: 1 });
  const glowGeo = new T.CircleGeometry(0.5, 40);
  const domeGeo = new T.SphereGeometry(0.5, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2);
  const ROWCOL = [0x9db1ff, 0xf0b04a, 0x46c39b, 0xe9a5ff];
  const cells = [];
  function pillMesh(color) {
    const g = new T.Group();
    const half = new T.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.05 });
    const white = new T.MeshStandardMaterial({ color: 0xf4f6fb, roughness: 0.4 });
    const c1 = new T.Mesh(new T.CylinderGeometry(0.17, 0.17, 0.32, 24), half); c1.position.x = -0.16; c1.rotation.z = Math.PI / 2;
    const c2 = new T.Mesh(new T.CylinderGeometry(0.17, 0.17, 0.32, 24), white); c2.position.x = 0.16; c2.rotation.z = Math.PI / 2;
    const e1 = new T.Mesh(new T.SphereGeometry(0.17, 24, 12), half); e1.position.x = -0.32;
    const e2 = new T.Mesh(new T.SphereGeometry(0.17, 24, 12), white); e2.position.x = 0.32;
    g.add(c1, c2, e1, e2);
    return g;
  }
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const x = -W / 2 + 0.3 + GAP / 2 + c * GAP, z = -D / 2 + 0.3 + GAP / 2 + r * GAP;
      const glow = new T.Mesh(glowGeo, new T.MeshBasicMaterial({ color: 0xff6b5e, transparent: true, opacity: 0 }));
      glow.rotation.x = -Math.PI / 2; glow.position.set(x, 0.065, z); group.add(glow);
      const dome = new T.Mesh(domeGeo, domeMat); dome.position.set(x, 0.06, z); dome.scale.set(1, 0.62, 1); group.add(dome);
      const p = pillMesh(ROWCOL[r]); p.position.set(x, 0.24, z); p.rotation.y = (r % 2 ? 0.5 : -0.4) + c * 0.07; group.add(p);
      cells.push({ r, c, x, z, pill: p, glow, home: p.position.clone(), state: "in", t: 0, wob: 0 });
    }
  }
  scene.add(new T.HemisphereLight(0xdfe7ff, 0x1a2030, 0.75));
  const key = new T.DirectionalLight(0xffffff, 1.1); key.position.set(4, 9, 6); scene.add(key);
  const rim = new T.PointLight(0x9db1ff, 1.4, 30); rim.position.set(-6, 3, -4); scene.add(rim);
  const warm = new T.PointLight(0xff6b5e, 0, 8); warm.position.set(0, 2, 0); group.add(warm);

  function size() {
    const w = host.clientWidth, h = host.clientHeight;
    renderer.setSize(w, h, false); cam.aspect = w / h;
    cam.position.z = w < 520 ? 12.5 : 10.4; cam.updateProjectionMatrix();
  }
  size(); new ResizeObserver(size).observe(host);

  let mx = 0, my = 0;
  host.addEventListener("pointermove", (e) => { const b = host.getBoundingClientRect(); mx = (e.clientX - b.left) / b.width - 0.5; my = (e.clientY - b.top) / b.height - 0.5; });

  // Domino sequence: one brand runs short, other brands of that medicine wobble and some follow.
  const rnd = SS.rng(26);
  let phase = 0, clock = 0, row = 0;
  const caption = document.getElementById("heroCaption");
  function startCascade() {
    row = Math.floor(rnd() * ROWS);
    const rowCells = cells.filter((k) => k.r === row);
    const first = rowCells[Math.floor(rnd() * COLS)];
    first.state = "out"; first.t = 0;
    let delay = 0.9;
    rowCells.filter((k) => k !== first).forEach((k) => { k.wob = 1.4; if (rnd() < 0.45) { k.state = "queued"; k.t = -delay; delay += 0.55 + rnd() * 0.5; } });
    // the occasional jump to another medicine shows the weaker cross-medicine link
    if (rnd() < 0.25) { const o = cells.filter((k) => k.r !== row); const k = o[Math.floor(rnd() * o.length)]; k.state = "queued"; k.t = -delay - 0.6; }
    if (caption) caption.textContent = "One brand runs short. Its sister brands feel the pull.";
  }
  function refill() { cells.forEach((k) => { if (k.state !== "in") { k.state = "back"; k.t = 0; } }); if (caption) caption.textContent = "Stock returns. The next shortage is already forming."; }

  if (SS.reduced) { // a still frame: one row mid-domino
    [cells[5], cells[7]].forEach((k) => { k.pill.position.y = 1.6; k.pill.visible = false; k.glow.material.opacity = 0.55; });
    renderer.render(scene, cam);
    return;
  }
  let last = performance.now();
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now; clock += dt;
    if (phase === 0 && clock > 1.2) { startCascade(); phase = 1; clock = 0; }
    else if (phase === 1 && clock > 5.2) { refill(); phase = 2; clock = 0; }
    else if (phase === 2 && clock > 2.2) { phase = 0; clock = 0; }
    let hot = 0;
    cells.forEach((k) => {
      k.t += dt;
      if (k.state === "queued" && k.t >= 0) { k.state = "out"; k.t = 0; }
      if (k.state === "out") {
        const u = Math.min(1, k.t / 0.9);
        k.pill.position.y = k.home.y + u * u * 2.6; k.pill.rotation.z = u * 2.4;
        k.pill.scale.setScalar(1 - u * 0.85);
        k.glow.material.opacity = Math.min(0.6, k.t * 1.2); hot += 1;
      } else if (k.state === "back") {
        const u = Math.min(1, k.t / 0.7);
        k.pill.position.y = k.home.y + (1 - u) * 2.2; k.pill.rotation.z = (1 - u) * 1.5; k.pill.scale.setScalar(0.15 + 0.85 * u);
        k.glow.material.opacity = Math.max(0, 0.6 - k.t); if (u >= 1) k.state = "in";
      } else {
        if (k.wob > 0) { k.wob = Math.max(0, k.wob - dt); k.pill.rotation.x = Math.sin(k.wob * 22) * 0.18 * k.wob; }
      }
    });
    warm.intensity += ((hot ? 1.2 : 0) - warm.intensity) * 0.05;
    group.rotation.y += ((-0.32 + mx * 0.35) - group.rotation.y) * 0.04;
    group.rotation.x += ((-0.08 + my * 0.15) - group.rotation.x) * 0.04;
    renderer.render(scene, cam);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();

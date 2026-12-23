/* Kestrel landing hero.
   Uses three.js (loaded from CDN in landing.html) for a rotating 3D node
   network. If three.js is unavailable (offline), falls back to a
   self-contained 2D canvas particle network — so the hero never goes blank. */

function startHero(canvas) {
  if (typeof THREE !== 'undefined') {
    try { return heroThree(canvas); } catch (e) { /* fall through */ }
  }
  return heroCanvas2D(canvas);
}

/* ---- three.js: 3D node constellation ---- */
function heroThree(canvas) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(60, canvas.clientWidth / canvas.clientHeight, 0.1, 1000);
  camera.position.z = 46;
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);

  const N = 90, R = 26;
  const pts = [];
  for (let i = 0; i < N; i++) {
    // distribute on a sphere
    const phi = Math.acos(2 * Math.random() - 1), th = 2 * Math.PI * Math.random();
    pts.push(new THREE.Vector3(
      R * Math.sin(phi) * Math.cos(th),
      R * Math.sin(phi) * Math.sin(th),
      R * Math.cos(phi)));
  }
  const group = new THREE.Group();

  // nodes
  const dotGeo = new THREE.SphereGeometry(0.42, 10, 10);
  const amber = new THREE.MeshBasicMaterial({ color: 0xF4A827 });
  const indigo = new THREE.MeshBasicMaterial({ color: 0x4F46E5 });
  pts.forEach((p, i) => {
    const m = new THREE.Mesh(dotGeo, i % 4 === 0 ? amber : indigo);
    m.position.copy(p); group.add(m);
  });

  // edges between near points
  const lineMat = new THREE.LineBasicMaterial({ color: 0x9FB0CC, transparent: true, opacity: 0.28 });
  const linePos = [];
  for (let i = 0; i < N; i++)
    for (let j = i + 1; j < N; j++)
      if (pts[i].distanceTo(pts[j]) < 12) {
        linePos.push(pts[i].x, pts[i].y, pts[i].z, pts[j].x, pts[j].y, pts[j].z);
      }
  const lg = new THREE.BufferGeometry();
  lg.setAttribute('position', new THREE.Float32BufferAttribute(linePos, 3));
  group.add(new THREE.LineSegments(lg, lineMat));
  scene.add(group);

  let raf;
  function loop() {
    group.rotation.y += 0.0024;
    group.rotation.x += 0.0009;
    renderer.render(scene, camera);
    raf = requestAnimationFrame(loop);
  }
  loop();
  window.addEventListener('resize', () => {
    renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
    camera.aspect = canvas.clientWidth / canvas.clientHeight; camera.updateProjectionMatrix();
  });
  return () => cancelAnimationFrame(raf);
}

/* ---- fallback: 2D canvas particle network (no dependency) ---- */
function heroCanvas2D(canvas) {
  const ctx = canvas.getContext('2d');
  let W, H, DPR = Math.min(window.devicePixelRatio, 2);
  function size() {
    W = canvas.clientWidth; H = canvas.clientHeight;
    canvas.width = W * DPR; canvas.height = H * DPR; ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  }
  size(); window.addEventListener('resize', size);

  const N = 70, nodes = [];
  for (let i = 0; i < N; i++) nodes.push({
    x: Math.random() * W, y: Math.random() * H,
    vx: (Math.random() - 0.5) * 0.35, vy: (Math.random() - 0.5) * 0.35,
    amber: i % 4 === 0,
  });

  let raf;
  function frame() {
    ctx.clearRect(0, 0, W, H);
    for (const n of nodes) {
      n.x += n.vx; n.y += n.vy;
      if (n.x < 0 || n.x > W) n.vx *= -1;
      if (n.y < 0 || n.y > H) n.vy *= -1;
    }
    // edges
    for (let i = 0; i < N; i++) for (let j = i + 1; j < N; j++) {
      const a = nodes[i], b = nodes[j], d = Math.hypot(a.x - b.x, a.y - b.y);
      if (d < 130) {
        ctx.strokeStyle = `rgba(120,140,180,${0.22 * (1 - d / 130)})`;
        ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      }
    }
    // nodes
    for (const n of nodes) {
      ctx.fillStyle = n.amber ? '#F4A827' : '#4F46E5';
      ctx.beginPath(); ctx.arc(n.x, n.y, n.amber ? 3 : 2.2, 0, 7); ctx.fill();
    }
    raf = requestAnimationFrame(frame);
  }
  frame();
  return () => cancelAnimationFrame(raf);
}

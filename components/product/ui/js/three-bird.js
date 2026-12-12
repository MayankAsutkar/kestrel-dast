import * as THREE from 'three';

function releaseScene(scene, renderer) {
  const geometries = new Set(), materials = new Set();
  scene.traverse(object => {
    if (object.geometry) geometries.add(object.geometry);
    if (object.material) (Array.isArray(object.material) ? object.material : [object.material]).forEach(material => materials.add(material));
  });
  geometries.forEach(geometry => geometry.dispose());
  materials.forEach(material => {
    for (const value of Object.values(material)) if (value?.isTexture) value.dispose();
    material.dispose();
  });
  renderer.dispose();
  renderer.forceContextLoss();
  renderer.domElement.remove();
}

// Original low-poly promotional model. It is never coupled to operational data.
export function mountBird(host) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.6));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.35;
  renderer.setSize(host.clientWidth, host.clientHeight, false);
  renderer.domElement.setAttribute('aria-hidden', 'true');
  renderer.domElement.className = 'birdCanvas';
  host.append(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-5.25, 5.25, 3.7, -3.7, .1, 100);
  camera.position.set(0, .12, 11);
  camera.lookAt(0, 0, 0);
  scene.add(new THREE.AmbientLight(0xb6c2ad, 1.8));
  const key = new THREE.DirectionalLight(0xe8fff0, 3.3);
  key.position.set(-3, 5, 8);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xccff00, 3.7);
  rim.position.set(4, -1, -4);
  scene.add(rim);

  const dark = new THREE.MeshStandardMaterial({ color: 0x151c1b, metalness: .78, roughness: .34, side: THREE.DoubleSide });
  const titanium = new THREE.MeshStandardMaterial({ color: 0x3f4b48, metalness: .85, roughness: .28, side: THREE.DoubleSide });
  const carbon = new THREE.MeshStandardMaterial({ color: 0x0b1010, metalness: .6, roughness: .55, side: THREE.DoubleSide });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x263e30, metalness: .24, roughness: .15, transparent: true, opacity: .55, depthWrite: false, side: THREE.DoubleSide });
  const lime = new THREE.MeshStandardMaterial({ color: 0xccff00, emissive: 0x6d9200, emissiveIntensity: 1.5, metalness: .25, roughness: .3, side: THREE.DoubleSide });
  const root = new THREE.Group();
  scene.add(root);

  function plate(points, depth, material, parent = root, z = 0) {
    const shape = new THREE.Shape();
    points.forEach(([x, y], index) => index ? shape.lineTo(x, y) : shape.moveTo(x, y));
    shape.closePath();
    const geometry = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: true, bevelThickness: .025, bevelSize: .025, bevelSegments: 1, steps: 1 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.z = z;
    parent.add(mesh);
    return mesh;
  }
  function rail(points, radius, material, parent = root) {
    const curve = new THREE.CatmullRomCurve3(points.map(([x, y, z]) => new THREE.Vector3(x, y, z)));
    const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, 24, radius, 5, false), material);
    parent.add(mesh);
    return mesh;
  }

  const wings = [];
  for (const side of [-1, 1]) {
    const wing = new THREE.Group();
    wing.position.x = side * .54;
    root.add(wing);
    wings.push(wing);
    plate([[0,.7],[side*1.9,1.36],[side*4.45,1.18],[side*3.4,.72],[side*1.1,.18],[0,.22]], .12, titanium, wing, -.15);
    plate([[0,.58],[side*2.2,1.02],[side*4.1,1.15],[side*3.28,.76],[side*.7,.17]], .06, glass, wing, .05);
    for (let i = 0; i < 6; i++) {
      const x = .78 + i * .51;
      const y = .56 + i * .12;
      plate([[side*x,y],[side*(x+.46),y+.11],[side*(x+.85),y-.35-i*.055],[side*(x+.25),y-.18]], .08, i % 2 ? carbon : dark, wing, .12 + i*.008);
      rail([[side*x,y+.02,.27],[side*(x+.5),y+.07,.27],[side*(x+.74),y-.25-i*.055,.27]], .012, lime, wing);
    }
    rail([[0,.7,.16],[side*1.85,1.28,.15],[side*4.28,1.17,.08]], .025, lime, wing);
    rail([[side*.15,.25,.24],[side*1.6,.55,.23],[side*3.25,.75,.19]], .012, titanium, wing);
  }
  plate([[-.55,.7],[0,1.05],[.55,.7],[.67,-.42],[.27,-1.4],[-.27,-1.4],[-.67,-.42]], .35, dark, root, .25);
  plate([[-.38,.52],[0,.81],[.38,.52],[.46,-.2],[0,-.75],[-.46,-.2]], .09, titanium, root, .62);
  plate([[-.29,-1.2],[0,-2.35],[.29,-1.2],[.16,-1.77],[0,-2.62],[-.16,-1.77]], .13, dark, root, -.15);
  plate([[-.39,.65],[0,1.16],[.39,.65],[.31,.25],[0,.03],[-.31,.25]], .25, titanium, root, .71);
  plate([[-.24,.63],[0,.51],[.24,.63],[0,.38]], .025, lime, root, 1);
  plate([[-.19,.24],[0,.18],[.19,.24],[0,-.06]], .06, carbon, root, .98);
  rail([[-.42,-.18,.77],[0,-.42,.85],[.42,-.18,.77]], .024, lime);
  rail([[-.39,-.68,.64],[0,-.88,.79],[.39,-.68,.64]], .015, titanium);
  const eye = new THREE.Mesh(new THREE.SphereGeometry(.06, 8, 8), lime);
  eye.position.set(.23,.76,1.01);
  root.add(eye);

  let active = true;
  let visible = true;
  let targetX = 0, targetY = 0;
  let frame = 0;
  const start = performance.now();
  const resize = () => {
    const width = host.clientWidth, height = host.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    const aspect = width / height;
    camera.left = -3.7 * aspect;
    camera.right = 3.7 * aspect;
    camera.updateProjectionMatrix();
  };
  const observer = new IntersectionObserver(entries => { visible = entries[0].isIntersecting; if (visible && !frame) frame = requestAnimationFrame(draw); });
  observer.observe(host);
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(host);
  const pointer = event => {
    const rect = host.getBoundingClientRect();
    targetY = ((event.clientX - rect.left) / rect.width - .5) * .16;
    targetX = -((event.clientY - rect.top) / rect.height - .5) * .13;
  };
  host.addEventListener('pointermove', pointer);
  const resetPointer = () => { targetX = 0; targetY = 0; };
  host.addEventListener('pointerleave', resetPointer);
  function draw(now) {
    frame = 0;
    if (!active || !visible) return;
    const t = (now - start) / 1000;
    const opening = Math.min(1, t / 1.3);
    const ease = 1 - (1-opening) ** 3;
    wings.forEach((wing, index) => {
      wing.rotation.z = (index ? -1 : 1) * (1-ease) * .42;
      wing.rotation.y = (index ? 1 : -1) * (1-ease) * .32;
    });
    root.rotation.x += (targetX - root.rotation.x) * .045;
    root.rotation.y += (targetY - root.rotation.y) * .045;
    root.position.y = Math.sin(t * 1.03) * .055;
    renderer.render(scene, camera);
    frame = requestAnimationFrame(draw);
  }
  resize();
  frame = requestAnimationFrame(draw);
  host.classList.add('webglReady');
  return () => {
    active = false;
    cancelAnimationFrame(frame);
    observer.disconnect();
    resizeObserver.disconnect();
    host.removeEventListener('pointermove', pointer);
    host.removeEventListener('pointerleave', resetPointer);
    releaseScene(scene, renderer);
  };
}

export function mountWarden(host) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setSize(host.clientWidth, host.clientHeight, false);
  renderer.domElement.className = 'wardenCanvas';
  renderer.domElement.setAttribute('aria-hidden', 'true');
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(38, 1, .1, 100);
  camera.position.set(0, 0, 7);
  scene.add(new THREE.AmbientLight(0xdde8c9, 2));
  const light = new THREE.PointLight(0xccff00, 42);
  light.position.set(2, 3, 4);
  scene.add(light);
  const group = new THREE.Group();
  scene.add(group);
  const metal = new THREE.MeshStandardMaterial({ color: 0x1a221c, metalness: .82, roughness: .25, side: THREE.DoubleSide });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x93c49b, metalness: .15, roughness: .08, transparent: true, opacity: .3, depthWrite: false, side: THREE.DoubleSide });
  const glow = new THREE.MeshStandardMaterial({ color: 0xccff00, emissive: 0x729600, emissiveIntensity: 1.2, metalness: .25, roughness: .3 });
  const amber = new THREE.MeshStandardMaterial({ color: 0xeab308, emissive: 0x755600, emissiveIntensity: 1.1 });
  const blocked = new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x7b1515, emissiveIntensity: 1.1 });
  const core = new THREE.Mesh(new THREE.IcosahedronGeometry(.7, 1), metal);
  group.add(core);
  const shield = new THREE.Mesh(new THREE.IcosahedronGeometry(.96, 1), glass);
  group.add(shield);
  const rings = [
    new THREE.Mesh(new THREE.TorusGeometry(1.22, .018, 6, 64), glow),
    new THREE.Mesh(new THREE.TorusGeometry(1.46, .013, 6, 64), glow),
    new THREE.Mesh(new THREE.TorusGeometry(1.73, .01, 6, 64), glow),
  ];
  rings[1].rotation.x = .85;
  rings[2].rotation.y = .9;
  rings.forEach(ring => group.add(ring));
  const axis = new THREE.Mesh(new THREE.CylinderGeometry(.04, .04, 2.2, 8), glow);
  axis.rotation.z = Math.PI / 2;
  group.add(axis);
  const nodes = Array.from({ length: 7 }, (_, index) => {
    const angle = index * Math.PI * 2 / 7;
    const node = new THREE.Mesh(new THREE.OctahedronGeometry(.075), glow);
    node.position.set(Math.cos(angle) * 1.73, Math.sin(angle) * 1.73, 0);
    group.add(node);
    return node;
  });
  let active = true, visible = true, frame = 0, selected = 0;
  let state = 'authorized', rotationTarget = 0;
  const resize = () => {
    const width = host.clientWidth, height = host.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(host);
  const observer = new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (visible && !frame) frame = requestAnimationFrame(draw);
  });
  observer.observe(host);
  const onPolicy = event => {
    selected = event.detail;
    rotationTarget = (selected - 3) * .09;
    nodes.forEach((node, index) => { node.scale.setScalar(index === selected ? 1.8 : 1); });
  };
  const onState = event => {
    state = event.detail;
    const material = state === 'blocked' ? blocked : state === 'awaiting' ? amber : glow;
    rings.forEach(ring => { ring.material = material; });
    axis.material = material;
  };
  window.addEventListener('warden-policy', onPolicy);
  window.addEventListener('warden-demo-state', onState);
  function draw(now) {
    frame = 0;
    if (!active || !visible) return;
    const t = now * .001;
    group.rotation.y += (rotationTarget - group.rotation.y) * .05;
    group.rotation.x = Math.sin(t * .4) * .07;
    rings[0].rotation.z = t * .12;
    rings[1].rotation.y = t * -.1;
    rings[2].rotation.x = t * .09;
    core.rotation.y = t * .1;
    axis.scale.x = state === 'blocked' ? .35 : state === 'awaiting' ? .7 : 1;
    renderer.render(scene, camera);
    frame = requestAnimationFrame(draw);
  }
  resize();
  frame = requestAnimationFrame(draw);
  host.classList.add('webglReady');
  return () => {
    active = false;
    cancelAnimationFrame(frame);
    resizeObserver.disconnect();
    observer.disconnect();
    window.removeEventListener('warden-policy', onPolicy);
    window.removeEventListener('warden-demo-state', onState);
    releaseScene(scene, renderer);
  };
}

export function mountKnowledgeGraph(host, onSelect) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.setSize(host.clientWidth, host.clientHeight, false);
  renderer.domElement.setAttribute('aria-label', 'Drag to rotate synthetic graph; select a node to inspect it');
  renderer.domElement.setAttribute('role', 'img');
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, .1, 100);
  camera.position.z = 10;
  scene.add(new THREE.AmbientLight(0xffffff, 2));
  const light = new THREE.PointLight(0xccff00, 24);
  light.position.set(2, 3, 5);
  scene.add(light);
  const root = new THREE.Group();
  scene.add(root);
  const definitions = [
    ['Application', 'application', [-3, 0, 0], 0xccff00],
    ['Revision R2', 'revision', [-1.3, 1.6, -1], 0x94a3b8],
    ['Agency role', 'role', [-1.3, -1.7, .45], 0xaab7a1],
    ['Booking endpoint', 'endpoint', [1.25, 1.45, .4], 0xccff00],
    ['Booking resource', 'resource', [1.25, -1.5, -.7], 0x10b981],
    ['Workflow', 'workflow', [3, 0, 0], 0x9cab86]
  ];
  const links = [[0,1],[0,2],[1,3],[2,4],[3,5],[4,5],[1,2],[3,4]];
  const meshByName = new Map();
  const meshes = [];
  const labels = [];
  function labelSprite(text) {
    const canvas = document.createElement('canvas');
    canvas.width = 256; canvas.height = 64;
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, 256, 64);
    ctx.fillStyle = '#e4e9df';
    ctx.font = '24px monospace';
    ctx.textAlign = 'center';
    ctx.fillText(text.toUpperCase(), 128, 42);
    const texture = new THREE.CanvasTexture(canvas);
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false }));
    sprite.scale.set(1.9, .48, 1);
    return sprite;
  }
  definitions.forEach(([name, kind, position, color]) => {
    const geometry = kind === 'endpoint' ? new THREE.BoxGeometry(.55,.55,.55)
      : kind === 'resource' ? new THREE.OctahedronGeometry(.42)
      : kind === 'role' ? new THREE.CylinderGeometry(.4,.4,.12,6)
      : kind === 'revision' ? new THREE.TorusGeometry(.4,.11,8,32)
      : new THREE.IcosahedronGeometry(.43,1);
    const material = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: .16, metalness: .6, roughness: .3 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(...position);
    mesh.userData.name = name;
    root.add(mesh);
    meshes.push(mesh);
    meshByName.set(name, mesh);
    const label = labelSprite(name);
    label.position.set(position[0], position[1] - .73, position[2]);
    root.add(label);
    labels.push(label);
  });
  const lines = links.map(([a,b]) => {
    const start = new THREE.Vector3(...definitions[a][2]);
    const end = new THREE.Vector3(...definitions[b][2]);
    const geometry = new THREE.BufferGeometry().setFromPoints([start,end]);
    const line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: 0x68765a, transparent: true, opacity: .7 }));
    root.add(line);
    return line;
  });
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let active = true, visible = true, frame = 0, dragging = false, moved = false;
  let previousX = 0, previousY = 0, selected = null;
  const resize = () => {
    const width = host.clientWidth, height = host.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width,height,false);
    camera.aspect = width/height;
    camera.updateProjectionMatrix();
  };
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(host);
  const observer = new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (visible && !frame) frame = requestAnimationFrame(draw);
  });
  observer.observe(host);
  const select = name => {
    selected = name;
    const index = definitions.findIndex(item => item[0] === name);
    const neighbors = new Set([index]);
    links.forEach(([a,b]) => { if (a === index) neighbors.add(b); if (b === index) neighbors.add(a); });
    meshes.forEach((mesh, i) => {
      mesh.material.opacity = neighbors.has(i) ? 1 : .23;
      mesh.material.transparent = !neighbors.has(i);
      mesh.scale.setScalar(i === index ? 1.22 : 1);
    });
    lines.forEach((line, i) => {
      line.material.color.setHex(links[i].includes(index) ? 0xccff00 : 0x4d5848);
      line.material.opacity = links[i].includes(index) ? 1 : .25;
    });
    onSelect(name);
  };
  renderer.domElement.addEventListener('pointerdown', event => {
    dragging = true; moved = false; previousX = event.clientX; previousY = event.clientY;
    renderer.domElement.setPointerCapture(event.pointerId);
  });
  renderer.domElement.addEventListener('pointermove', event => {
    if (!dragging) return;
    const dx = event.clientX - previousX, dy = event.clientY - previousY;
    if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
    root.rotation.y += dx * .006;
    root.rotation.x = Math.max(-.55, Math.min(.55, root.rotation.x + dy * .005));
    previousX = event.clientX; previousY = event.clientY;
  });
  renderer.domElement.addEventListener('pointerup', event => {
    dragging = false;
    if (moved) return;
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer,camera);
    const hit = raycaster.intersectObjects(meshes)[0];
    if (hit) select(hit.object.userData.name);
  });
  const wheel = event => { event.preventDefault(); camera.position.z = Math.max(6, Math.min(15, camera.position.z + Math.sign(event.deltaY) * .5)); };
  renderer.domElement.addEventListener('wheel', wheel, { passive: false });
  function draw() {
    frame = 0;
    if (!active || !visible) return;
    renderer.render(scene,camera);
    frame = requestAnimationFrame(draw);
  }
  resize();
  frame = requestAnimationFrame(draw);
  return {
    select,
    zoom(delta) { camera.position.z = Math.max(6, Math.min(15, camera.position.z + delta)); },
    reset() { root.rotation.set(0,0,0); camera.position.z = 10; select('Application'); },
    dispose() {
      active = false; cancelAnimationFrame(frame); observer.disconnect(); resizeObserver.disconnect();
      labels.forEach(label => { label.material.map.dispose(); label.material.dispose(); });
      lines.forEach(line => { line.geometry.dispose(); line.material.dispose(); });
      meshes.forEach(mesh => { mesh.geometry.dispose(); mesh.material.dispose(); });
      renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove();
    }
  };
}

export function mountLifecycle(host) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.4));
  renderer.setSize(host.clientWidth, host.clientHeight, false);
  renderer.domElement.className = 'orbitCanvas';
  renderer.domElement.setAttribute('aria-hidden', 'true');
  host.prepend(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1, .1, 100);
  camera.position.set(0, 0, 9);
  scene.add(new THREE.AmbientLight(0xffffff, 1.5));
  const light = new THREE.PointLight(0xccff00, 34);
  light.position.set(2, 4, 5);
  scene.add(light);
  const root = new THREE.Group();
  scene.add(root);
  const dark = new THREE.MeshStandardMaterial({ color: 0x1c2419, metalness: .78, roughness: .3 });
  const lime = new THREE.MeshStandardMaterial({ color: 0xccff00, emissive: 0x739800, emissiveIntensity: 1.1, metalness: .25, roughness: .32 });
  const muted = new THREE.MeshStandardMaterial({ color: 0x77856c, metalness: .45, roughness: .45 });
  const ring = new THREE.Mesh(new THREE.TorusGeometry(2.55,.012,5,100), muted);
  ring.rotation.x = .43;
  root.add(ring);
  const inner = new THREE.Mesh(new THREE.TorusGeometry(1.5,.015,5,80), muted);
  inner.rotation.y = .35;
  root.add(inner);
  const core = new THREE.Mesh(new THREE.IcosahedronGeometry(.72,1), dark);
  root.add(core);
  const coreWire = new THREE.LineSegments(new THREE.EdgesGeometry(core.geometry), new THREE.LineBasicMaterial({ color: 0xccff00, transparent: true, opacity: .65 }));
  core.add(coreWire);
  const modules = Array.from({ length: 8 }, (_, index) => {
    const angle = Math.PI/2 - index * Math.PI/4;
    const geometry = index % 2 ? new THREE.OctahedronGeometry(.2) : new THREE.BoxGeometry(.32,.32,.2);
    const mesh = new THREE.Mesh(geometry, index === 0 ? lime : muted);
    mesh.position.set(Math.cos(angle) * 2.55, Math.sin(angle) * 2.55, .05);
    mesh.userData.baseZ = .05;
    root.add(mesh);
    return mesh;
  });
  const lines = modules.map((module, index) => {
    const next = modules[(index+1)%8];
    const points = [module.position.clone(), next.position.clone()];
    const edge = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: 0x89966d, transparent: true, opacity: .28 }));
    root.add(edge);
    return edge;
  });
  let active = true, visible = true, selected = 0, frame = 0;
  const onStage = event => {
    selected = event.detail;
    modules.forEach((module,index) => { module.material = index === selected ? lime : muted; });
    lines.forEach((line,index) => { line.material.color.setHex(index === selected || (index+1)%8 === selected ? 0xccff00 : 0x89966d); });
  };
  window.addEventListener('kestrel-stage', onStage);
  const resize = () => {
    const width = host.clientWidth, height = host.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width,height,false);
    camera.aspect = width/height;
    camera.updateProjectionMatrix();
  };
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(host);
  const observer = new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (visible && !frame) frame = requestAnimationFrame(draw);
  });
  observer.observe(host);
  function draw(now) {
    frame = 0;
    if (!active || !visible) return;
    const t = now * .001;
    root.rotation.y = Math.sin(t * .21) * .08;
    ring.rotation.z = t * .025;
    inner.rotation.z = -t * .035;
    core.rotation.y = t * .16;
    modules.forEach((module,index) => {
      const target = index === selected ? .55 : .05;
      module.position.z += (target - module.position.z) * .05;
    });
    renderer.render(scene,camera);
    frame = requestAnimationFrame(draw);
  }
  resize();
  frame = requestAnimationFrame(draw);
  return () => {
    active = false; cancelAnimationFrame(frame); resizeObserver.disconnect(); observer.disconnect();
    window.removeEventListener('kestrel-stage', onStage);
    releaseScene(scene, renderer);
  };
}

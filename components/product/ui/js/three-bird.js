import * as THREE from 'three';

// Original low-poly promotional model. It is never coupled to operational data.
export function mountBird(host) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.6));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.35;
  renderer.setSize(host.clientWidth, host.clientHeight);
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
  host.addEventListener('pointerleave', () => { targetX = 0; targetY = 0; });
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
    renderer.dispose();
    renderer.domElement.remove();
  };
}

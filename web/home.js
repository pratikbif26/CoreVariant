// The home page's one pinned scene. It reads the scroll position and follows it, smoothly;
// it never moves the page. With reduced motion or no WebGL the page stays still and static.
const $ = (selector) => document.querySelector(selector);
const pinned = $("#pinned"), stage = $("#scene"), canvas = $("#gl"), intro = $("#intro");
const tagline = $("#tagline"), line = $("#line"), backdrop = $("#backdrop");
const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
const narrow = window.matchMedia("(max-width: 50rem)");

const DARK = [10, 9, 8], LIGHT = [243, 238, 230];
const mix = (a, b, t) => a + (b - a) * t;
const smooth = (value, from, to) => {
  const t = Math.min(1, Math.max(0, (value - from) / (to - from)));
  return t * t * (3 - 2 * t);
};

/** One half of the name, drawn onto a plane so the molecule can pass in front of it. */
function word(THREE, text) {
  const size = 400, pad = 60;
  const sheet = document.createElement("canvas");
  const paint = sheet.getContext("2d");
  const font = `400 ${size}px Gloock, serif`;
  paint.font = font;
  const advance = paint.measureText(text).width;
  Object.assign(sheet, { width: Math.ceil(advance) + pad * 2, height: size * 1.4 });
  Object.assign(paint, { font, fillStyle: "#f3eee6", shadowColor: "rgba(0,0,0,.6)", shadowBlur: 45 });
  paint.fillText(text, pad, size * 1.05);
  const map = new THREE.CanvasTexture(sheet);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial(
    { map, transparent: true, depthWrite: false, toneMapped: false, fog: false }));
  return { mesh, advance: advance / size, wide: sheet.width / size, high: sheet.height / size };
}

async function start() {
  if (reduce.matches) return;
  let view;
  try {
    const { createScene } = await import("./nucleosome.js");
    const small = narrow.matches;
    view = await createScene(canvas, {
      url: small ? "nucleosome-lite.glb" : "nucleosome.glb", pixelRatio: small ? 1.25 : 1.5, shadows: !small,
    });
    await document.fonts.load("400 100px Gloock");
  } catch (error) {
    console.warn("The 3D scene could not start, so the still picture stays.", error);
    return;
  }

  const { THREE, renderer, scene, camera, halo, target, render } = view;
  const words = [word(THREE, "Core"), word(THREE, "Variant")];
  words.forEach((w) => camera.add(w.mesh));
  scene.add(camera);

  const origin = new THREE.Vector3(0, -0.05, 0);
  const position = new THREE.Vector3(), look = new THREE.Vector3(), other = new THREE.Vector3();
  // Where the camera stops: just outside the variant, on the side its base pair faces.
  const side = new THREE.Vector3(0.6, -0.15, 1).normalize();
  const close = new THREE.Vector3();
  const orbit = (out, yaw, pitch, distance) => out.set(
    Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)).multiplyScalar(distance);

  let progress = null, last = 0, frame = 0, visible = true;
  const pointer = { x: 0, y: 0, sx: 0, sy: 0 };

  const wanted = () => {
    const travel = pinned.offsetHeight - window.innerHeight;
    return travel > 0 ? Math.min(1, Math.max(0, (window.scrollY - pinned.offsetTop) / travel)) : 0;
  };

  function draw(now) {
    frame = requestAnimationFrame(draw);
    const dt = Math.min(0.05, (now - last) / 1000 || 0);
    last = now;
    const goal = wanted();
    progress = progress === null ? goal : progress + (goal - progress) * (1 - Math.exp(-dt * 7));
    const p = progress, wide = canvas.clientWidth, high = canvas.clientHeight;
    const apart = smooth(p, 0.1, 0.5), approach = smooth(p, 0.46, 0.7), aside = smooth(p, 0.8, 0.95);
    pointer.sx += (pointer.x - pointer.sx) * Math.min(1, dt * 4);
    pointer.sy += (pointer.y - pointer.sy) * Math.min(1, dt * 4);

    // Far enough back that the whole molecule fits, whatever the window's shape.
    const far = Math.max(7.1, 1.3 / (Math.tan(THREE.MathUtils.degToRad(14)) * camera.aspect));
    const idle = Math.sin(now / 9000) * 0.32 * (1 - approach);
    const yaw = 0.42 + idle + apart * 0.18 + pointer.sx * 0.09 * (1 - approach * 0.6);
    const pitch = 0.22 + pointer.sy * 0.06 * (1 - approach * 0.6);
    const distance = mix(far, far * 0.68, apart);
    orbit(position, yaw, pitch, distance);
    look.copy(origin);
    close.copy(side).multiplyScalar(1.45 * Math.max(1, 1.05 / camera.aspect)).add(target); // further off when tall
    position.lerp(other.copy(close).add({ x: pointer.sx * 0.05, y: pointer.sy * 0.04, z: 0 }), approach);
    look.lerp(target, approach);
    // Last act: draw back, and slide the molecule to the right edge (off the page on narrow screens).
    position.lerp(orbit(other, 0.42 + Math.sin(now / 9000) * 0.3, 0.22, far * 1.95), aside);
    look.lerp(origin, aside);
    camera.position.copy(position);
    camera.lookAt(look);
    if (aside > 0) camera.setViewOffset(wide, high, -wide * 0.4 * aside, 0, wide, high);
    else camera.clearViewOffset();

    // The name: in front of the molecule at first, then parting, sinking and passing into it.
    const reach = camera.position.length();
    const depth = mix(reach - 2, reach - (wide < 800 ? 1.25 : 0.45), smooth(p, 0.13, 0.3));
    const unit = (2 * depth * Math.tan(THREE.MathUtils.degToRad(14))) / high;
    const stacked = wide < 800;
    const total = words[0].advance + words[1].advance;
    const size = (stacked ? wide * 0.27 : Math.min((wide * 0.76) / total, high * 0.25)) * (1 - apart * 0.2);
    const fade = 1 - smooth(p, 0.32, 0.46);
    words.forEach((w, i) => {
      const side = i ? 1 : -1;
      let x = stacked ? 0 : (i ? words[0].advance / 2 : -words[1].advance / 2) * size;
      let y = stacked ? side * size * 0.52 : 0;
      x += side * smooth(p, 0.08, 0.4) * wide * (stacked ? 0.12 : 0.13);
      y += smooth(p, 0.1, 0.48) * high * 0.26;
      w.mesh.position.set(x * unit, -y * unit, -depth);
      w.mesh.scale.set(w.wide * size * unit, w.high * size * unit, 1);
      w.mesh.material.opacity = fade;
      w.mesh.visible = fade > 0.001;
    });

    // Low light while the name is in front, so ivory letters do not sit on an ivory protein.
    renderer.toneMappingExposure = mix(mix(narrow.matches ? 0.17 : 0.36, 1.05, smooth(p, narrow.matches ? 0.26 : 0.1, 0.45)), 1.15, aside);
    const ground = DARK.map((v, i) => Math.round(mix(v, LIGHT[i], smooth(p, 0.8, 0.92))));
    stage.style.backgroundColor = `rgb(${ground})`;
    scene.fog.color.setRGB(ground[0] / 255, ground[1] / 255, ground[2] / 255, THREE.SRGBColorSpace);
    backdrop.style.opacity = 1 - smooth(p, 0.78, 0.9);
    halo.material.opacity = 1 - aside;
    canvas.style.opacity = narrow.matches ? 1 - smooth(p, 0.8, 0.9) : 1;

    tagline.style.opacity = 1 - smooth(p, 0.04, 0.16);
    line.style.opacity = smooth(p, 0.62, 0.7) * (1 - smooth(p, 0.79, 0.84));
    line.style.transform = `translateY(${(1 - smooth(p, 0.62, 0.72)) * 24}px)`;
    const arrive = smooth(p, 0.87, 0.97);
    intro.style.opacity = arrive;
    intro.style.transform = `translateY(${(1 - arrive) * 32}px)`;
    intro.style.pointerEvents = arrive > 0.6 ? "auto" : "none";

    render(reach);
    stage.classList.add("ready"); // the still picture makes way for the live one
  }

  // Runs only while the scene is on screen, the tab is open and motion is wanted.
  function running() {
    const should = visible && !document.hidden && !reduce.matches;
    if (should && !frame) frame = requestAnimationFrame(draw);
    if (!should && frame) {
      cancelAnimationFrame(frame);
      frame = 0;
      progress = null;
    }
  }

  const live = () => {
    document.documentElement.classList.toggle("live", !reduce.matches);
    if (reduce.matches) {
      [tagline, line, intro, stage].forEach((node) => node.removeAttribute("style"));
      stage.classList.remove("ready");
    } else view.resize();
    running();
  };

  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; running(); }).observe(pinned);
  document.addEventListener("visibilitychange", running);
  reduce.addEventListener("change", live);
  window.addEventListener("resize", view.resize);
  window.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return;
    pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
    pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
  }, { passive: true });
  // Someone tabbing to the buttons is taken to where they can see them.
  intro.addEventListener("focusin", () => {
    if (!reduce.matches && wanted() < 0.95) window.scrollTo(0, pinned.offsetTop + pinned.offsetHeight - window.innerHeight);
  });
  live();
}

start();

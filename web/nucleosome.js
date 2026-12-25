// The nucleosome: PDB 1KX5, built by scripts/build_nucleosome.py. Lighting and materials only;
// whoever creates the scene decides where the camera goes.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js";

export const VARIANT_COLOUR = 0x2fe6ff; // used for the variant and nothing else

const LOOK = {
  protein: { color: 0xe6dcc6, roughness: 0.78, metalness: 0 },
  backbone: { color: 0xb4632f, roughness: 0.42, metalness: 0.35 },
  bases: { color: 0xd08a52, roughness: 0.55, metalness: 0.2 },
  variant: { color: 0x0a6f80, roughness: 0.3, metalness: 0, emissive: VARIANT_COLOUR, emissiveIntensity: 0.95, toneMapped: false, fog: false },
};

function glow() {
  const canvas = Object.assign(document.createElement("canvas"), { width: 128, height: 128 });
  const paint = canvas.getContext("2d");
  const fade = paint.createRadialGradient(64, 64, 0, 64, 64, 64);
  fade.addColorStop(0, "rgba(47,230,255,.75)");
  fade.addColorStop(0.25, "rgba(47,230,255,.22)");
  fade.addColorStop(1, "rgba(47,230,255,0)");
  paint.fillStyle = fade;
  paint.fillRect(0, 0, 128, 128);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return new THREE.Sprite(new THREE.SpriteMaterial({ map, blending: THREE.AdditiveBlending, depthWrite: false }));
}

export async function createScene(canvas, { url = "nucleosome.glb", pixelRatio = 2, shadows = true } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, pixelRatio));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = shadows;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  // The model and the lights never move (the camera does), so shadows are worked out once.
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;

  const scene = new THREE.Scene();
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.22;
  // Depth: the far side of the molecule falls back into the dark.
  scene.fog = new THREE.Fog(0x0a0908, 5, 9);
  const camera = new THREE.PerspectiveCamera(28, 1, 0.05, 40);

  // Studio: a warm key from the upper left, a cool rim from behind, a soft fill from below.
  const light = (colour, strength, x, y, z) => {
    const lamp = new THREE.DirectionalLight(colour, strength);
    lamp.position.set(x, y, z);
    scene.add(lamp);
    return lamp;
  };
  const key = light(0xffefd8, 3.4, -3, 3.2, 2.6);
  key.castShadow = shadows;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.radius = 5;
  key.shadow.bias = -0.0005;
  key.shadow.normalBias = 0.02;
  Object.assign(key.shadow.camera, { left: -2, right: 2, top: 2, bottom: -2, near: 1, far: 10 });
  light(0xa9c2ff, 3, 3, 1.2, -2.6);
  light(0xffd9b8, 0.35, 1, -3, 1);

  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const model = (await loader.loadAsync(url)).scene;
  let variant;
  model.traverse((node) => {
    if (!node.isMesh) return;
    const name = node.name in LOOK ? node.name : node.parent.name;
    // The baked occlusion arrives as grey vertex colours and darkens the material colour.
    node.material = new THREE.MeshStandardMaterial({ ...LOOK[name], vertexColors: true });
    node.castShadow = node.receiveShadow = name !== "variant" && shadows;
    if (name === "variant") variant = node;
  });
  scene.add(model);

  model.updateMatrixWorld(true);
  const target = new THREE.Box3().setFromObject(variant).getCenter(new THREE.Vector3());
  const halo = glow();
  halo.position.copy(target);
  halo.scale.setScalar(0.55);
  const spill = new THREE.PointLight(VARIANT_COLOUR, 0.12, 0.6, 2);
  spill.position.copy(target).multiplyScalar(1.12);
  scene.add(halo, spill);

  // The fog follows the camera, so the near side stays clear at any distance.
  const render = (distance = camera.position.length()) => {
    scene.fog.near = distance - 0.4;
    scene.fog.far = distance + 3.2;
    renderer.render(scene, camera);
  };

  const resize = () => {
    const { clientWidth: width, clientHeight: height } = canvas;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };
  resize();
  return { THREE, renderer, scene, camera, model, halo, target, resize, render };
}

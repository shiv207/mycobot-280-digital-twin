import * as THREE from "/vendor/three.module.min.js";
import { GLTFLoader } from "/vendor/gltf-loader.min.js";

const Z = new THREE.Vector3(0, 0, 1);
const V = (x, y, z) => new THREE.Vector3(x, y, z);
const LOOK_AT = V(0, 0, 0.194);
const HOME_VIEW = { azimuth: -1.14, elevation: 0.38, zoom: 1 };
const FLOOR = -0.032;
const LINKS = [
  "joint2_visual", "joint3_visual", "joint4_visual",
  "joint5_visual", "joint6_visual", "joint6_flange_visual",
];

const paint = (color, metalness = 0, roughness = 0.48) =>
  new THREE.MeshStandardMaterial({ color, metalness, roughness });

function wireMaterial(surface, grid, silhouette) {
  return new THREE.ShaderMaterial({
    uniforms: {
      surfaceColor: { value: new THREE.Color(surface) },
      gridColor: { value: new THREE.Color(grid) },
      silhouetteColor: { value: new THREE.Color(silhouette) },
    },
    vertexShader: `
      varying vec3 surfacePosition;
      varying vec3 surfaceNormal;
      varying vec3 viewNormal;

      void main() {
        surfacePosition = position;
        surfaceNormal = normal;
        viewNormal = normalMatrix * normal;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 surfaceColor;
      uniform vec3 gridColor;
      uniform vec3 silhouetteColor;
      varying vec3 surfacePosition;
      varying vec3 surfaceNormal;
      varying vec3 viewNormal;

      // Space the lines in metres on each link. Fade them as their
      // projected spacing approaches a pixel to keep motion stable.
      float gridAt(vec2 position) {
        vec2 cell = position / 0.008;
        vec2 footprint = max(fwidth(cell), vec2(0.0001));
        vec2 distanceToLine = abs(fract(cell + 0.5) - 0.5);
        vec2 line = 1.0 - smoothstep(0.10 * footprint, 0.94 * footprint, distanceToLine);
        line *= 1.0 - smoothstep(vec2(0.38), vec2(0.85), footprint);
        return max(line.x, line.y);
      }

      void main() {
        vec3 weights = pow(abs(normalize(surfaceNormal)), vec3(6.0));
        weights /= weights.x + weights.y + weights.z;
        float wire = dot(weights, vec3(
          gridAt(surfacePosition.yz), gridAt(surfacePosition.xz), gridAt(surfacePosition.xy)
        ));
        float facing = abs(normalize(viewNormal).z);
        float rim = 1.0 - smoothstep(0.005, 0.21, facing);
        vec3 color = mix(surfaceColor * (0.75 + 0.25 * facing), gridColor, wire * 0.88);
        gl_FragColor = vec4(mix(color, silhouetteColor, rim * 0.93), 1.0);
        #include <colorspace_fragment>
      }
    `,
  });
}

async function loadArm(scene) {
  const { scene: assembly } = await new GLTFLoader().loadAsync("/models/mycobot-280-jn.glb");
  // The asset is glTF Y-up. Rotate it back into the viewer's ROS Z-up world.
  assembly.rotation.x = Math.PI / 2;
  const axes = LINKS.map((_, index) => assembly.getObjectByName(`J${index + 1}`));
  if (axes.some(axis => !axis) || LINKS.some(name => !assembly.getObjectByName(name))) {
    throw new Error("The CAD assembly is missing a joint or link.");
  }
  const solid = paint(0xddd6d5, 0.19, 0.35);
  const enclosure = paint(0x867d81, 0.26, 0.45);
  const mount = paint(0x424047, 0.27, 0.52);
  // Project a regular surface grid onto the CAD to avoid exposing its uneven
  // export triangulation. The opaque surface keeps hidden lines out of view.
  const wireBody = wireMaterial(0x271317, 0xec7f8b, 0xffafb8);
  const wireFocus = wireMaterial(0x492317, 0xffb478, 0xffd4ad);
  const selectedBody = paint(0xff876e, 0.15, 0.38);
  selectedBody.emissive.setHex(0x4d0809);
  const surfaces = [];
  assembly.traverse(part => {
    if (!part.isMesh) return;
    const material = part.name === "g_base_visual" ? mount : part.name === "joint1_visual" ? enclosure : solid;
    part.material = material;
    part.castShadow = true;
    surfaces.push({ part, material, index: LINKS.indexOf(part.name) });
  });
  scene.add(assembly);

  function display(wireframe, focus) {
    for (const { part, material, index } of surfaces) {
      const selected = index !== -1 && index === focus;
      if (wireframe) {
        part.material = selected ? wireFocus : wireBody;
      } else {
        part.material = selected ? selectedBody : material;
      }
    }
  }
  return { axes, display };
}

function makeStage(scene) {
  const positions = [];
  const colors = [];
  const point = new THREE.Color(0xfe3648);
  for (let x = -36; x <= 36; x++) {
    for (let y = -36; y <= 36; y++) {
      const distance = Math.hypot(x, y) / 36;
      if (distance > 1) continue;
      positions.push(x * 0.017, y * 0.017, FLOOR + 0.001);
      const brightness = 0.13 + 0.30 * (1 - distance);
      colors.push(point.r * brightness, point.g * brightness, point.b * brightness);
    }
  }
  const field = new THREE.BufferGeometry();
  field.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  field.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  const points = new THREE.PointsMaterial({
    vertexColors: true, size: 2, sizeAttenuation: false, toneMapped: false,
    transparent: true, depthWrite: false,
  });
  scene.add(new THREE.Points(field, points));

  const ringStyle = new THREE.LineBasicMaterial({ color: 0xe04552, opacity: 0.42, transparent: true });
  const ring = Array.from({ length: 128 }, (_, index) => {
    const angle = index / 128 * Math.PI * 2;
    return V(Math.cos(angle) * 0.28, Math.sin(angle) * 0.28, FLOOR + 0.0015);
  });
  scene.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(ring), ringStyle));

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(1.3, 1.3),
    new THREE.ShadowMaterial({ color: 0x080506, opacity: 0.65 }));
  floor.position.z = FLOOR;
  floor.receiveShadow = true;
  scene.add(floor);
  return function setStageWireframe(enabled) {
    points.opacity = enabled ? 0.23 : 1;
    ringStyle.opacity = enabled ? 0.22 : 0.42;
    floor.material.opacity = enabled ? 0.35 : 0.65;
  };
}

export async function createArmView(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.18;

  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 4);
  camera.up.copy(Z);
  const keyLight = new THREE.DirectionalLight(0xffeeec, 3.5);
  keyLight.position.set(0.32, -0.48, 0.69);
  keyLight.castShadow = true;
  Object.assign(keyLight.shadow.camera, { left: -0.44, right: 0.44, top: 0.44, bottom: -0.44, near: 0.05, far: 1.8 });
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.normalBias = 0.0025;
  const fillLight = new THREE.DirectionalLight(0xff414e, 2.5);
  fillLight.position.set(-0.4, 0.30, 0.46);
  scene.add(keyLight, fillLight, new THREE.HemisphereLight(0xe0e9ff, 0x4a2830, 1.6));

  const setStageWireframe = makeStage(scene);
  const { axes, display } = await loadArm(scene);
  let wireframe = false;
  let focus = -1;
  let view = { ...HOME_VIEW };

  function draw() {
    if (renderer.getContext().isContextLost()) return;
    const { clientWidth: width, clientHeight: height } = canvas;
    if (!width || !height) return;
    const { azimuth, elevation, zoom } = view;
    const aspect = width / height;
    const halfHeight = Math.max(0.285, 0.213 / aspect) / zoom;
    Object.assign(camera, { left: -halfHeight * aspect, right: halfHeight * aspect, top: halfHeight, bottom: -halfHeight });
    camera.position.copy(LOOK_AT).add(V(
      Math.cos(azimuth) * Math.cos(elevation),
      Math.sin(azimuth) * Math.cos(elevation),
      Math.sin(elevation)
    ));
    camera.lookAt(LOOK_AT);
    camera.updateProjectionMatrix();
    renderer.render(scene, camera);
  }

  function turn(horizontal, vertical) {
    view.azimuth += horizontal;
    view.elevation = THREE.MathUtils.clamp(view.elevation + vertical, 0.10, 1.3);
    draw();
  }
  function zoomBy(factor) {
    view.zoom = THREE.MathUtils.clamp(view.zoom * factor, 0.65, 1.85);
    draw();
  }
  function size() {
    if (!canvas.clientWidth || !canvas.clientHeight) return;
    renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
    draw();
  }

  let drag;
  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0 || drag) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", event => {
    if (!drag || drag.id !== event.pointerId) return;
    turn((drag.x - event.clientX) * 0.009, (event.clientY - drag.y) * 0.008);
    drag = { id: drag.id, x: event.clientX, y: event.clientY };
  });
  canvas.addEventListener("lostpointercapture", () => { drag = null; });
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    zoomBy(Math.exp(-event.deltaY * (event.deltaMode === 1 ? 0.018 : 0.001)));
  }, { passive: false });
  new ResizeObserver(size).observe(canvas);
  size();

  return {
    setPose(angles) {
      axes.forEach((axis, index) => { axis.rotation.z = THREE.MathUtils.degToRad(angles[index]); });
      draw();
    },
    setWireframe(enabled) {
      wireframe = enabled;
      setStageWireframe(enabled);
      display(wireframe, focus);
      draw();
    },
    selectJoint(index) {
      focus = index;
      display(wireframe, focus);
      draw();
    },
    turn,
    zoomBy,
    reset() {
      view = { ...HOME_VIEW };
      draw();
    },
  };
}

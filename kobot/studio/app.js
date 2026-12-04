const byId = id => document.getElementById(id);
const canvas = byId("arm");
const seek = byId("seek");
const play = byId("play");
const loop = byId("loop");
const restart = byId("restart");
const speed = byId("speed");
const status = byId("status");
const controls = [seek, play, loop, restart, speed];

let score;
let arm;
let contextLost = false;
let hardware = false;
let playing = false;
let looping = false;
let elapsed = 0;
let previousTick = 0;
let animation = 0;
let jointRows = [];
let movementButtons = [];
let movementIndex = -1;
let focusedJoint = -1;
let lastAngles = null;

async function read(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw new Error(`Request failed (${response.status}).`);
  return response.json();
}

function timecode(time) {
  const tenths = Math.round(time * 10);
  const minutes = String(Math.floor(tenths / 600)).padStart(2, "0");
  const seconds = String(Math.floor(tenths / 10) % 60).padStart(2, "0");
  return `${minutes}:${seconds}.${tenths % 10}`;
}

function sample(time) {
  const segment = score.segments.findLast(item => time >= item.start);
  const u = Math.min((time - segment.start) / segment.duration, 1);
  return segment.coefficients.map(([a, b, c, d]) => ((d * u + c) * u + b) * u + a);
}

function selectJoint(index) {
  focusedJoint = focusedJoint === index ? -1 : index;
  jointRows.forEach((row, i) => row.button.setAttribute("aria-pressed", String(i === focusedJoint)));
  const label = byId("focus-label");
  label.hidden = focusedJoint < 0;
  if (focusedJoint >= 0) {
    label.textContent = `J${focusedJoint + 1} / ${score.joints[focusedJoint].name}`;
  }
  arm?.selectJoint(focusedJoint);
}

function makeJointRows() {
  const list = byId("joints");
  list.replaceChildren();
  return score.joints.map((joint, index) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "joint-button";
    button.disabled = true;
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => selectJoint(index));
    const row = document.createElement("span");
    row.className = "joint-row";
    const number = document.createElement("span");
    number.className = "joint-id";
    number.textContent = `J${index + 1}`;
    const name = document.createElement("span");
    name.textContent = joint.name;
    const value = document.createElement("span");
    value.className = "joint-value";
    value.textContent = "—";
    row.append(number, name, value);
    const meter = document.createElement("span");
    meter.className = "joint-meter";
    meter.setAttribute("aria-hidden", "true");
    const fill = document.createElement("span");
    fill.className = "joint-fill";
    const center = document.createElement("span");
    center.className = "joint-center";
    meter.append(fill, center);
    button.append(row, meter);
    item.append(button);
    list.append(item);
    return { value, fill, button, limit: joint.limit };
  });
}

function makeTimeline() {
  const wrapper = byId("movements");
  for (const time of score.keyframes.slice(1, -1)) {
    const mark = document.createElement("span");
    mark.className = "timeline-marker";
    mark.style.left = `${time / score.duration * 100}%`;
    byId("timeline-markers").append(mark);
  }
  return score.movements.map(movement => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "movement";
    button.title = movement.description;
    button.disabled = hardware;
    const title = document.createElement("span");
    title.textContent = movement.name;
    const time = document.createElement("span");
    time.className = "movement-time";
    time.textContent = timecode(movement.start).slice(0, -2);
    button.append(title, time);
    button.addEventListener("click", () => seekTo(movement.start));
    wrapper.append(button);
    return button;
  });
}

function render(time, angles) {
  elapsed = time;
  lastAngles = angles;
  const label = timecode(time);
  if (byId("elapsed").textContent !== label) {
    byId("elapsed").textContent = label;
  }
  seek.setAttribute("aria-valuetext", `${label} of ${timecode(score.duration)}`);
  seek.value = time;
  byId("timeline-progress").style.transform = `scaleX(${time / score.duration})`;
  const index = score.movements.findLastIndex(item => time >= item.start);
  if (index !== movementIndex) {
    movementIndex = index;
    movementButtons.forEach((button, current) => button.setAttribute("aria-current", String(current === index)));
  }

  for (const [index, row] of jointRows.entries()) {
    const angle = angles?.[index];
    const label = angle === undefined ? "—" : `${(Math.abs(angle) < 0.05 ? 0 : angle).toFixed(1)}°`;
    if (row.value.textContent !== label) row.value.textContent = label;
    row.fill.dataset.direction = angle > 0 ? "positive" : "negative";
    row.fill.style.transform = `scaleX(${Math.min(Math.abs(angle ?? 0) / row.limit, 1)})`;
  }
  if (angles) arm?.setPose(angles);
  if (hardware && arm && !contextLost) canvas.hidden = !angles;
}

function setTime(time) {
  render(time, sample(time));
}

function seekTo(time) {
  setTime(time);
  if (!playing) {
    setPlaying(false);
    status.textContent = time === score.duration ? "End of score" : "Paused";
  }
}

function setPlaying(active) {
  playing = active;
  play.querySelector(".play-symbol").hidden = active;
  play.querySelector(".pause-symbol").hidden = !active;
  byId("play-text").textContent = active ? "Pause" : elapsed >= score.duration ? "Replay dance" : "Play dance";
  if (active) {
    previousTick = performance.now();
    animation = requestAnimationFrame(tick);
  } else {
    cancelAnimationFrame(animation);
  }
}

function tick(now) {
  const time = elapsed + Math.max(0, now - previousTick) / 1000 * Number(speed.value);
  previousTick = now;
  if (time >= score.duration && !looping) {
    setTime(score.duration);
    setPlaying(false);
    status.textContent = "Performance complete";
    return;
  }
  setTime(time >= score.duration ? time % score.duration : time);
  animation = requestAnimationFrame(tick);
}

function wirePreview() {
  controls.forEach(control => { control.disabled = false; });
  setTime(0);
  status.textContent = "Ready to play";
  play.addEventListener("click", () => {
    if (playing) {
      setPlaying(false);
      status.textContent = "Paused";
    } else {
      if (elapsed >= score.duration) setTime(0);
      setPlaying(true);
      status.textContent = "Playing simulation";
    }
  });
  seek.addEventListener("input", () => seekTo(Number(seek.value)));
  restart.addEventListener("click", () => {
    setTime(0);
    setPlaying(false);
    status.textContent = "Ready to play";
  });
  loop.addEventListener("click", () => {
    looping = !looping;
    loop.setAttribute("aria-pressed", String(looping));
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && playing) {
      setPlaying(false);
      status.textContent = "Paused";
    }
  });
}

function renderTelemetry(data) {
  const angles = Array.isArray(data.angles) && data.angles.length === score.joints.length &&
    data.angles.every(Number.isFinite) ? data.angles : null;
  render(Math.max(0, Math.min(data.time, score.duration)), angles);
  status.textContent = data.status;
  byId("pose-source").textContent = angles ? "Measured pose" : "Waiting for measured pose";
}

async function pollTelemetry() {
  try {
    renderTelemetry(await read("/api/state"));
  } catch {
    byId("pose-source").textContent = "Measured pose unavailable";
    status.textContent = "Telemetry connection lost";
    render(elapsed, null);
  }
  setTimeout(pollTelemetry, 250);
}

function toggleModelControls(enabled) {
  byId("camera-controls").hidden = !enabled;
  for (const id of ["solid-view", "edge-view", "reset-view"]) byId(id).disabled = !enabled;
  jointRows.forEach(({ button }) => { button.disabled = !enabled; });
  byId("focus-label").hidden = !enabled || focusedJoint < 0;
  byId("joint-legend").textContent = enabled ?
    "Select a joint to highlight its moving link." : "Bars show the choreography limits.";
}

async function loadModel() {
  toggleModelControls(false);
  const poster = document.querySelector(".stage-poster");
  const label = byId("viewport-label");
  try {
    const { createArmView } = await import("/arm.js");
    arm = await createArmView(canvas);
    canvas.hidden = hardware && !lastAngles;
    poster.hidden = true;
    label.textContent = "Manufacturer CAD";
    toggleModelControls(true);
    const wireframe = enabled => {
      byId("solid-view").setAttribute("aria-pressed", String(!enabled));
      byId("edge-view").setAttribute("aria-pressed", String(enabled));
      arm.setWireframe(enabled);
    };
    byId("solid-view").addEventListener("click", () => wireframe(false));
    byId("edge-view").addEventListener("click", () => wireframe(true));
    byId("reset-view").addEventListener("click", arm.reset);
    byId("orbit-left").addEventListener("click", () => arm.turn(-0.18, 0));
    byId("orbit-right").addEventListener("click", () => arm.turn(0.18, 0));
    byId("zoom-in").addEventListener("click", () => arm.zoomBy(1.15));
    byId("zoom-out").addEventListener("click", () => arm.zoomBy(1 / 1.15));
    if (lastAngles) arm.setPose(lastAngles);

    canvas.addEventListener("webglcontextlost", event => {
      event.preventDefault();
      contextLost = true;
      canvas.hidden = true;
      poster.hidden = hardware;
      label.textContent = "3D context lost";
      toggleModelControls(false);
    });
    canvas.addEventListener("webglcontextrestored", () => {
      contextLost = false;
      canvas.hidden = hardware && !lastAngles;
      poster.hidden = true;
      label.textContent = "Manufacturer CAD";
      toggleModelControls(true);
      if (lastAngles) arm.setPose(lastAngles);
    });
  } catch (error) {
    canvas.hidden = true;
    poster.hidden = hardware;
    label.textContent = hardware ? "3D unavailable" : "Still preview";
    console.warn("Could not display the CAD assembly.", error);
  }
}

async function init() {
  const [loadedScore, state] = await Promise.all([read("/api/score"), read("/api/state")]);
  score = loadedScore;
  hardware = state.mode === "hardware";
  byId("score-detail").textContent = `${score.movements.length} movements`;
  byId("duration").textContent = timecode(score.duration);
  seek.max = score.duration;
  jointRows = makeJointRows();
  movementButtons = makeTimeline();

  if (hardware) {
    byId("mode-text").textContent = "Hardware monitor";
    byId("mode").title = "Read-only encoder telemetry";
    byId("score-detail").textContent = "Read-only telemetry";
    document.querySelector(".timeline").hidden = true;
    document.querySelector(".play-controls").hidden = true;
    document.querySelector(".speed-label").hidden = true;
    document.querySelector(".stage-poster").hidden = true;
    renderTelemetry(state);
    setTimeout(pollTelemetry, 250);
  } else {
    wirePreview();
  }
  await loadModel();
}

init().catch(error => {
  status.textContent = "Could not load the score. Reload the studio to retry.";
  console.error(error);
});

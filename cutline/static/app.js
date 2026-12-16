"use strict";

const $ = id => document.getElementById(id);
const video = document.querySelector("video");
const paths = {
  undo: "M9 5 3 11l6 6 M3 11h11a6 6 0 0 1 6 6v2",
  export: "M12 16V3m-5 5 5-5 5 5 M4 14v6h16v-6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6",
  edit: "M14 6l4 4M4 20l5-1L21 7l-4-4L5 15Z",
  follow: "M5 5h14M5 19h14M3 12h18m-4-4 4 4-4 4",
  prev: "M5 5v14m14 0L8 12l11-7Z",
  next: "M19 5v14M5 19l11-7L5 5Z",
  play: "M6 4v16l13-8Z", pause: "M6 4h4v16H6Zm8 0h4v16h-4Z",
  sound: "M3 9h4l5-4v14l-5-4H3Zm13 0q3 3 0 6m3-9q6 6 0 12",
  mute: "M3 9h4l5-4v14l-5-4H3Zm13 1 5 5m0-5-5 5",
  full: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  trim: "M8 4H4v16h4m8 0h4V4h-4M12 3v18",
  remove: "M3 6h18M9 6V3h6v3m-9 0 1 15h10l1-15M10 10v7m4-7v7",
  plus: "M4 12h16M12 4v16", minus: "M4 12h16", close: "M6 6l12 12M18 6 6 18",
  fit: "M3 4v16M21 4v16M6 12h12m-9-3-3 3 3 3m6-6 3 3-3 3",
  lock: "M5 10h14v11H5Zm3 0V7a4 4 0 1 1 8 0v3m-4 4v3",
  unlock: "M5 10h14v11H5Zm3 0V7a4 4 0 1 1 8 0m-4 7v3",
  picture: "M3 5h18v14H3Zm7 4 5 3-5 3Z",
  dialogue: "M8 6a4 4 0 0 1 8 0v5a4 4 0 0 1-8 0Zm-3 5a7 7 0 0 0 14 0M12 18v3m-3 0h6",
  music: "M9 17V5l11-2v12M9 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0Zm11-2a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
  ambience: "M3 9h12a3 3 0 1 0-3-3M3 13h16a2 2 0 1 1-2 2M3 17h7a2 2 0 1 1-2 2",
  graphics: "M3 4h12v12H3Zm16 4h2v13H8v-2",
  captions: "M2 5h20v14H2Zm4 6h4m3 0h5M6 15h9",
  mix: "M3 10v4m4-8v12m5-16v20m5-14v8m4-6v4"
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[name]);
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.6");
  path.setAttribute("stroke-linejoin", "round");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("fill", ["play", "pause"].includes(name) ? "currentColor" : "none");
  svg.append(path);
  return svg;
}
document.querySelectorAll("[data-icon]").forEach(b => b.prepend(icon(b.dataset.icon)));

function element(tag, cls = "", text = "") {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}

function notice(message, sticky = false) {
  $("notice").firstElementChild.textContent = message;
  $("notice").hidden = false;
  clearTimeout(notice.timer);
  if (!sticky) notice.timer = setTimeout(() => $("notice").hidden = true, 5600);
}
$("notice").lastElementChild.onclick = () => $("notice").hidden = true;

async function api(path, data) {
  const response = await fetch("/api/" + path, data && {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (result.error || !response.ok) throw Error(result.error || response.statusText);
  return result;
}

const tracks = ["graphics", "picture", "dialogue", "ambience", "music", "captions"];
const end = c => c.start + c.length;
const duration = p => p.clips.reduce((n, c) => Math.max(n, end(c)), 0);
const label = s => s[0].toUpperCase() + s.slice(1);
const pad = n => String(n).padStart(2, "0");
const at = (c, f) => c.start <= f && f < end(c);
const lane = name => project.clips.filter(c => c.track === name).sort((a, b) => a.start - b.start);
const byId = id => project.clips.find(c => c.id === id);
const links = c => project.clips.filter(k => k.group === c.group);
const linked = (c, track) => c.track === track ? c : links(c).find(k => k.track === track && at(k, frame))
  || links(c).find(k => k.track === track);
const ratio = n => n * 100 / total + "%";
const bound = f => Math.max(0, Math.min(total - 1, Math.floor(f)));

let project, total, fps, frame = 0, selected, lastCue;
let captions, pending, busy = false, follow = true;
let sampler, peaks, posters = [];
const cueRows = new Map(), blocks = new Map();

// Nominal, non-drop SMPTE labels. Media time itself uses the rational project rate.
function tc(f, short = false) {
  const rate = Math.round(fps);
  const sec = Math.floor(f / rate);
  const parts = [Math.floor(sec / 3600), Math.floor(sec / 60) % 60, sec % 60, f % rate];
  if (short && !parts[0]) parts.shift();
  return parts.map(pad).join(":");
}

function sync(f, reveal = true) {
  frame = bound(f);
  $("time").textContent = tc(frame);
  $("position").value = frame;
  $("needle").style.left = ratio(frame);
  const active = captions.find(c => at(c, frame));
  if (active !== lastCue) {
    cueRows.get(lastCue)?.classList.remove("current");
    const row = cueRows.get(active);
    row?.classList.add("current");
    if (row && !row.hidden && follow) {
      const box = row.getBoundingClientRect(), view = $("lines").getBoundingClientRect();
      if (box.top < view.top || box.bottom > view.bottom) {
        $("lines").scrollTop += box.top - view.top - 16;
      }
    }
    lastCue = active;
  }
  if (reveal && $("lanes").scrollWidth > $("lanes").clientWidth) {
    const x = $("board").clientWidth * frame / total - $("lanes").scrollLeft;
    const width = $("lanes").clientWidth - $("labels").clientWidth;
    if (x < 0 || x > width - 8) $("lanes").scrollLeft += x - width / 4;
  }
}

function seek(f, reveal = true) {
  if (!project) return;
  video.pause();
  sync(f, reveal);
  if (video.readyState) video.currentTime = (frame + 0.1) / fps;
}

let playbackGeneration = 0;
function playback(generation = ++playbackGeneration) {
  if (video.paused) return;
  const tick = (_, info) => {
    if (video.paused || video.seeking || generation !== playbackGeneration) return;
    sync((info.mediaTime * fps) + 0.001);
    playback(generation);
  };
  if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(tick);
  else requestAnimationFrame(t => tick(t, {mediaTime: video.currentTime}));
}
video.onplaying = () => playback();
video.onended = () => sync(total - 1);
video.onloadedmetadata = () => seek(frame);
video.onloadeddata = () => {
  $("loading").hidden = true;
  $("play").disabled = false;
  sampleProxy();
};
video.onerror = () => {
  $("play").disabled = true;
  $("loading").hidden = false;
  $("loading").textContent = "Proxy unavailable. Check source files and reload.";
};
function transport() {
  const name = video.paused ? "play" : "pause";
  $("play").replaceChildren(icon(name));
  $("play").title = label(name) + " (Space)";
  $("play").setAttribute("aria-label", label(name));
}
video.onplay = video.onpause = transport;
video.onclick = $("play").onclick = () => {
  if ($("play").disabled) return;
  if (video.paused) video.play().catch(err => notice(err.message));
  else video.pause();
};
$("prev").onclick = () => seek(frame - 1);
$("next").onclick = () => seek(frame + 1);
$("position").oninput = () => seek(+$("position").value);
$("position").onchange = () => selectAtPlayhead();
$("mute").onclick = () => {
  video.muted = !video.muted;
  $("mute").replaceChildren(icon(video.muted ? "mute" : "sound"));
  $("mute").title = video.muted ? "Unmute" : "Mute";
  $("mute").setAttribute("aria-label", $("mute").title);
};
$("full").onclick = () => {
  if (video.requestFullscreen) video.requestFullscreen().catch(err => notice(err.message));
  else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
  else notice("Full screen is unavailable in this browser");
};

function transcript() {
  $("lines").replaceChildren();
  cueRows.clear();
  lastCue = undefined;
  captions.forEach(c => {
    const button = element("button", "cue");
    const stamp = element("span", "mono", tc(c.start, true));
    if (c.locks.length) stamp.append(icon("lock"));
    button.append(stamp, element("span", "", c.text));
    button.onclick = () => choose(c);
    cueRows.set(c, button);
    $("lines").append(button);
  });
  $("lines").append(element("p", "", captions.length ? "No matching captions" : "No captions in this cut"));
  filterLines();
}
function filterLines() {
  const query = $("search").value.trim().toLowerCase();
  let count = 0;
  for (const [c, row] of cueRows) {
    row.hidden = !c.text.toLowerCase().includes(query);
    if (!row.hidden) count++;
  }
  $("count").textContent = query ? count + " / " + captions.length : count;
  $("lines").lastElementChild.hidden = count > 0;
}
$("search").oninput = filterLines;
$("find").onclick = () => {
  $("search").hidden = !$("search").hidden;
  if ($("search").hidden) {
    $("search").value = "";
    filterLines();
  } else $("search").focus();
};
$("follow").onclick = () => {
  follow = !follow;
  $("follow").setAttribute("aria-pressed", follow);
  if (follow && lastCue) {
    cueRows.get(lastCue).classList.remove("current");
    lastCue = undefined;
    sync(frame);
  }
};

function selectAtPlayhead() {
  const pick = captions.find(c => at(c, frame)) || lane("picture").find(c => at(c, frame));
  if (pick) choose(pick, frame);
}

function choose(c, f = c.start) {
  seek(f);
  selected = c;
  const picture = linked(c, "picture"), caption = linked(c, "captions");
  const group = links(c);
  const groupLocks = [...new Set(group.flatMap(k => k.locks))];
  const start = Math.min(...group.map(k => k.start)), stop = Math.max(...group.map(end));
  for (const [item, row] of cueRows) row.setAttribute("aria-pressed", item === caption);
  for (const [item, block] of blocks) {
    block.setAttribute("aria-pressed", item === c);
    block.classList.toggle("linked", item.group === c.group);
  }
  $("controls").hidden = false;
  $("correct").disabled = !caption;
  $("kind").textContent = label(c.track);
  $("name").textContent = c.group;
  $("name").title = c.id;
  $("span").textContent = tc(c.start, true) + " → " + tc(end(c), true);
  $("locks").textContent = groupLocks.join(", ") || "Editable";
  $("locks").classList.toggle("protected", groupLocks.length > 0);
  $("lock").replaceChildren(icon(groupLocks.length ? "unlock" : "lock"), groupLocks.length ? "Unlock" : "Lock");
  $("lock").onclick = () => preview({op: groupLocks.length ? "unlock" : "lock", id: c.id});
  $("trim").reset();
  $("trim").hidden = !picture;
  $("length").textContent = (stop - start) + " frames";
  $("grade").hidden = !picture;
  $("brightness").value = picture?.grade || 0;
  $("value").textContent = (+$("brightness").value).toFixed(2);
  $("grade").querySelector("button").disabled = true;
  const media = c.source ? c : picture;
  const source = project.sources[media?.source];
  $("identity").hidden = !source;
  if (source) {
    $("source").textContent = source.path;
    $("mapping").textContent = media.track === "picture" ? "Frame " + media.in :
      "Sample " + media.in + " · " + project.sample_rate + " Hz";
    $("hash").textContent = source.sha256;
    const decision = project.decisions?.[c.group];
    $("evidence").hidden = !decision?.evidence?.length;
    $("metrics").replaceChildren();
    if (!$("evidence").hidden) {
      if (decision.cut) $("metrics").append(element("p", "", decision.cut + " cut · " + decision.cover.source));
      for (const {take, metrics} of decision.evidence) {
        const chosen = take.source === decision.selected.source && take.in === decision.selected.in;
        $("metrics").append(
          element("p", "", (chosen ? "Chosen · " : "") + take.source + " @ " + take.in),
          element("p", "mono", "Score " + metrics.score.toFixed(3) + " · RMS " + metrics.rms.toFixed(3)
            + " · Detail " + metrics.detail.toFixed(3) + " · Motion " + metrics.motion.toFixed(3))
        );
      }
    }
  }
  $("correct").onclick = caption ? () => {
    video.pause();
    $("correction").querySelector("textarea").value = caption.text;
    $("cueStart").value = caption.start;
    $("cueLength").value = caption.length;
    $("correction").showModal();
    $("correction").querySelector("form").onsubmit = event => {
      event.preventDefault();
      const text = $("correction").querySelector("textarea").value.trim();
      if (!text) return;
      $("correction").close();
      const start = +$("cueStart").value, length = +$("cueLength").value;
      if (text !== caption.text || start !== caption.start || length !== caption.length) {
        preview({op: "correct", id: caption.id, text, start, length});
      }
    };
  } : null;
}

// Draw actual proxy frames and the decoded final mix. Never substitute a generated waveform.
function paintMedia() {
  const width = $("board").clientWidth;
  const wave = $("wave");
  if (wave && peaks) {
    wave.width = Math.min(peaks.length, width * 2);
    wave.height = 64;
    const ctx = wave.getContext("2d");
    ctx.fillStyle = "#76cab0";
    for (let x = 0; x < wave.width; x++) {
      const start = Math.floor(x * peaks.length / wave.width);
      const stop = Math.ceil((x + 1) * peaks.length / wave.width);
      const amplitude = Math.max(...peaks.subarray(start, stop)) * 31;
      ctx.fillRect(x, 32 - amplitude, 1, 1 + amplitude * 2);
    }
  }
  if (!posters.length) return;
  for (const [c, block] of blocks) {
    if (c.track !== "picture") continue;
    const strip = block.querySelector("canvas");
    strip.width = Math.min(4096, block.clientWidth);
    strip.height = 54;
    const ctx = strip.getContext("2d");
    const count = Math.max(1, Math.ceil(block.clientWidth / 96));
    for (let i = 0; i < count; i++) {
      const f = c.start + (i + 0.5) * c.length / count;
      const match = posters.filter(p => at(c, p.frame)).reduce((best, p) =>
        !best || Math.abs(p.frame - f) < Math.abs(best.frame - f) ? p : best, null);
      if (match) ctx.drawImage(match.canvas, i * strip.width / count, 0, Math.ceil(strip.width / count), strip.height);
    }
  }
}

async function decodeMix(url, version) {
  try {
    const data = await fetch(url);
    if (!data.ok || Number(data.headers.get("Content-Length")) > 48e6) return;
    const ctx = new OfflineAudioContext(1, 1, 16000);
    const mix = await ctx.decodeAudioData(await data.arrayBuffer());
    if (project !== version) return;
    const bins = new Float32Array(Math.min(16384, mix.length));
    for (let channel = 0; channel < mix.numberOfChannels; channel++) {
      const samples = mix.getChannelData(channel);
      for (let i = 0; i < samples.length; i++) {
        const bin = Math.floor(i * bins.length / samples.length);
        bins[bin] = Math.max(bins[bin], Math.abs(samples[i]));
      }
    }
    const max = Math.max(0.01, ...bins);
    peaks = bins.map(n => n / max);
    $("mixLabel").hidden = $("mixLane").hidden = false;
    paintMedia();
  } catch {
    // Browsers without an MP4 audio decoder can still edit the timeline.
  }
}

function sampleProxy() {
  if (total / fps <= 120 && $("wave")) decodeMix(video.currentSrc, project);
  const frames = [];
  lane("picture").forEach(c => {
    const count = Math.max(1, Math.round(24 * c.length / total));
    for (let i = 0; i < count; i++) frames.push(Math.floor(c.start + (i + 0.5) * c.length / count));
  });
  const reader = sampler = element("video");
  reader.muted = true;
  let pos = 0;
  const next = () => {
    if (reader !== sampler || pos >= frames.length) {
      reader.removeAttribute("src");
      reader.load();
    } else {
      reader.currentTime = (frames[pos] + 0.1) / fps;
    }
  };
  reader.onloadedmetadata = next;
  reader.onseeked = () => {
    if (reader !== sampler) return;
    const canvas = element("canvas");
    canvas.width = 120;
    canvas.height = 68;
    const scale = Math.max(canvas.width / reader.videoWidth, canvas.height / reader.videoHeight);
    const w = reader.videoWidth * scale, h = reader.videoHeight * scale;
    canvas.getContext("2d").drawImage(reader, (120 - w) / 2, (68 - h) / 2, w, h);
    posters.push({frame: frames[pos++], canvas});
    paintMedia();
    next();
  };
  reader.src = video.currentSrc;
}

function resizeTimeline() {
  if (!project) return;
  $("tracks").style.width = (100 * 2 ** +$("zoom").value) + "%";
  $("less").disabled = $("zoom").value === "0";
  $("more").disabled = $("zoom").value === $("zoom").max;
  const width = $("board").clientWidth;
  if (!width) return;
  const span = total * 96 / width;
  const step = [1, 2, 5, 10, ...[1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200, 3600]
    .map(n => n * Math.round(fps))].find(n => n >= span) || Math.ceil(span);
  $("ruler").replaceChildren();
  for (let f = 0; f < total; f += step) {
    const mark = element("span", "", tc(f, true));
    mark.style.left = ratio(f);
    $("ruler").append(mark);
    for (let m = 1; m < 5 && step >= 5; m++) {
      const small = element("span", "minor");
      small.style.left = ratio(f + m * step / 5);
      $("ruler").append(small);
    }
  }
  for (const [c, block] of blocks) {
    const narrow = width * c.length / total < 32;
    block.classList.toggle("narrow", narrow);
    block.querySelectorAll(".handle").forEach(h => h.hidden = narrow);
  }
  paintMedia();
}

function timeline() {
  blocks.clear();
  $("labels").replaceChildren(element("div", "ruler mono", project.rate + " fps"));
  $("rows").replaceChildren();
  let n = 0;
  for (const track of [...tracks, "mix"]) {
    const clips = lane(track);
    if (!clips.length && track !== "mix") continue;
    if (track === "mix" && !project.clips.some(c => ["ambience", "music", "dialogue"].includes(c.track))) continue;
    // Stack overlapping captions and graphics so even a covered clip is selectable.
    const lanes = [];
    function row() {
      const head = element("div", "lane " + track), body = element("div", "lane " + track);
      head.append(icon(track), label(track) + (lanes.length ? " " + (lanes.length + 1) : ""));
      $("labels").append(head);
      $("rows").append(body);
      if (track === "mix") {
        head.id = "mixLabel";
        body.id = "mixLane";
        head.hidden = body.hidden = true;
        head.title = "Normalized waveform of the proxy mix";
        const canvas = element("canvas");
        canvas.id = "wave";
        body.append(canvas);
      }
      const result = {body, end: 0};
      lanes.push(result);
      return result;
    }
    if (track === "mix") row();
    else n++;
    for (const c of clips) {
      const slot = lanes.find(l => l.end <= c.start) || row();
      slot.end = end(c);
      const block = element("button", "clip");
      block.style.left = ratio(c.start);
      block.style.width = ratio(c.length);
      block.title = c.id + " · " + tc(c.start) + " → " + tc(end(c));
      if (track === "picture") block.append(element("canvas"));
      if (c.locks.length) block.append(icon("lock"));
      block.append(element("span", "", c.text || c.source || c.id));
      if (track === "picture") {
        const group = links(c);
        const start = Math.min(...group.map(k => k.start)), stop = Math.max(...group.map(end));
        for (const side of ["head", "tail"]) {
          // The J/L cut inside a group is not a ripple boundary.
          if (side === "head" ? c.start !== start : end(c) !== stop) continue;
          const handle = element("i", "handle " + side);
          handle.title = "Drag inward to trim the " + (side === "head" ? "start" : "end");
          handle.onpointerdown = e => dragTrim(e, c, side, block);
          block.append(handle);
        }
      }
      block.onclick = e => {
        if (!e.target.closest(".handle")) choose(c, e.detail ? Math.min(end(c) - 1, Math.max(c.start, under(e))) : c.start);
      };
      blocks.set(c, block);
      slot.body.append(block);
    }
  }
  $("trackCount").textContent = n + (n === 1 ? " track" : " tracks");
  const locks = new Set(project.clips.filter(c => c.locks.length).map(c => c.group));
  $("protectedCount").textContent = locks.size + " locked " + (locks.size === 1 ? "group" : "groups");
  resizeTimeline();
}

function under(e) {
  const box = $("board").getBoundingClientRect();
  return bound((e.clientX - box.left) * total / box.width);
}

function dragTrim(e, c, side, block) {
  e.preventDefault();
  e.stopPropagation();
  const handle = e.currentTarget;
  const sign = side === "head" ? 1 : -1;
  const origin = e.clientX, scale = total / $("board").clientWidth;
  let amount = 0;
  handle.setPointerCapture(e.pointerId);
  choose(c, side === "head" ? c.start : end(c) - 1);
  handle.onpointermove = move => {
    amount = Math.max(0, Math.min(c.length - 1, Math.round((move.clientX - origin) * scale * sign)));
    block.style.width = ratio(c.length - amount);
    if (sign > 0) block.style.left = ratio(c.start + amount);
    $("trim").elements[side].value = amount;
    seek(sign > 0 ? c.start + amount : end(c) - 1 - amount, false);
  };
  handle.onpointerup = handle.onpointercancel = up => {
    handle.onpointermove = null;
    block.style.left = ratio(c.start);
    block.style.width = ratio(c.length);
    if (amount && up.type === "pointerup") $("trim").requestSubmit();
    else $("trim").reset();
  };
}
$("board").onpointerdown = e => {
  if (!project || e.target.closest(".clip")) return;
  const board = $("board");
  board.setPointerCapture(e.pointerId);
  seek(under(e), false);
  board.onpointermove = move => seek(under(move), false);
  board.onlostpointercapture = () => {
    board.onpointermove = null;
    selectAtPlayhead();
  };
};
$("zoom").oninput = () => {
  resizeTimeline();
  $("lanes").scrollLeft = $("board").clientWidth * frame / total - $("lanes").clientWidth / 2;
};
$("more").onclick = () => { $("zoom").stepUp(4); $("zoom").oninput(); };
$("less").onclick = () => { $("zoom").stepDown(4); $("zoom").oninput(); };
$("fit").onclick = () => { $("zoom").value = 0; $("zoom").oninput(); };
new ResizeObserver(resizeTimeline).observe($("lanes"));

// Preview and commit use the same command and revision. A lock change is its own edit.
function review(command, result) {
  const {op, id} = command;
  const {conflicts, changes} = result;
  const names = {trim: "Ripple trim", remove: "Remove group", lock: "Lock group",
    unlock: "Unlock group", grade: "Change brightness", correct: "Correct caption", undo: "Undo edit"};
  const details = {
    trim: "Remove " + command.head + " frames from the start of this group and " + command.tail + " from the end.",
    remove: "Remove the linked group and ripple later clips.",
    lock: "Protect this group and its timing.",
    unlock: "Remove all locks from this group, including protected timing and manual edits.",
    grade: "Set brightness to " + command.grade + ".",
    correct: command.text,
    undo: "Restore the previous saved revision."
  };
  pending = command;
  $("action").textContent = conflicts.length ? "Resolve conflicts first" : names[op];
  $("description").textContent = (id ? id + "\n" : "") + details[op];
  $("apply").hidden = !!conflicts.length;
  $("impact").replaceChildren();
  for (const message of conflicts) $("impact").append(element("div", "conflict", message));
  const interval = span => span ? tc(span[0], true) + "–" + tc(span[1], true) : "∅";
  for (const change of changes || []) {
    const row = element("div", "", change.id);
    const before = interval(change.before), after = interval(change.after);
    row.append(element("span", "mono", before === after ? before + " · timing unchanged" : before + " → " + after));
    $("impact").append(row);
  }
  if (!$("review").open) $("review").showModal();
}

async function edit(path, command) {
  if (busy) return;
  busy = true;
  video.pause();
  $("apply").disabled = true;
  try {
    const result = await api(path, command);
    if (path === "preview" || result.conflicts.length) review(command, result);
    else {
      $("review").close();
      openProject(result.project);
      notice("Saved revision " + project.revision);
    }
  } catch (error) {
    $("review").close();
    notice(error.message, true);
  } finally {
    busy = false;
    $("apply").disabled = false;
  }
}
function preview(command) {
  return edit("preview", {...command, revision: project.revision});
}
$("apply").onclick = () => edit("apply", pending);
document.querySelectorAll("[data-close]").forEach(button => button.onclick = () => button.closest("dialog").close());
$("trim").onsubmit = e => {
  e.preventDefault();
  const {head, tail} = $("trim").elements;
  if (!+head.value && !+tail.value) return notice("Enter frames to trim or drag a picture edge inward");
  preview({op: "trim", id: (linked(selected, "picture") || selected).id, head: +head.value, tail: +tail.value});
};
$("remove").onclick = () => preview({op: "remove", id: selected.id});
$("brightness").oninput = () => {
  const value = +$("brightness").value;
  $("value").textContent = value.toFixed(2);
  $("grade").querySelector("button").disabled = value === (linked(selected, "picture").grade || 0);
};
$("grade").onsubmit = e => {
  e.preventDefault();
  preview({op: "grade", id: linked(selected, "picture").id, grade: +$("brightness").value});
};
$("undo").onclick = () => preview({op: "undo"});
$("render").onclick = async () => {
  const revision = project.revision;
  $("render").disabled = true;
  $("render").replaceChildren("Rendering…");
  try {
    const result = await api("render", {});
    notice("Rendered revision " + revision + " to " + result.file, true);
  } catch (e) {
    notice(e.message, true);
  } finally {
    $("render").disabled = false;
    $("render").replaceChildren(icon("export"), "Render");
  }
};
document.addEventListener("keydown", e => {
  if (!project || e.target.matches("input,textarea") || document.querySelector("dialog[open]")) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
    e.preventDefault();
    $("undo").click();
  } else if (e.code === "Space" && (!e.target.closest("button") || e.target.matches(".cue,.clip"))) {
    e.preventDefault();
    $("play").click();
  } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault();
    seek(frame + (e.key === "ArrowRight" ? 1 : -1));
  }
});

function openProject(p) {
  project = p;
  total = duration(p);
  const [numerator, denominator = 1] = String(p.rate).split("/").map(Number);
  fps = numerator / denominator;
  frame = bound(frame);
  $("title").textContent = p.title;
  document.title = p.title + " · Cutline";
  $("revision").textContent = "Rev " + p.revision;
  $("format").textContent = p.width + " × " + p.height + " · " + Number(fps.toFixed(3)) + " fps";
  $("duration").textContent = tc(total);
  $("position").max = total - 1;
  $("undo").disabled = !p.can_undo;
  $("play").disabled = true;
  $("loading").hidden = false;
  $("loading").textContent = "Preparing proxy…";
  video.pause();
  sampler = null;
  posters = [];
  peaks = null;
  captions = lane("captions");
  transcript();
  timeline();
  const pick = byId(selected?.id) || lane("picture").find(c => at(c, frame)) || p.clips[0];
  if (!pick) {
    $("controls").hidden = true;
    $("correct").disabled = $("render").disabled = true;
    $("loading").textContent = "Empty timeline";
    video.removeAttribute("src");
    video.load();
    return;
  }
  choose(pick, frame);
  video.src = "/preview.mp4?rev=" + encodeURIComponent(p.revision);
}
api("project").then(p => {
  $("render").disabled = false;
  openProject(p);
}).catch(err => {
  $("loading").textContent = "Could not open project";
  notice(err.message, true);
});

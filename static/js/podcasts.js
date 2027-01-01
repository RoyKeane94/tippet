const SAMPLE_RATE = 16000;
const CLIP_SECONDS = 60;
const MAX_EPISODE_BYTES = 200 * 1024 * 1024;
const MAX_EPISODE_SECONDS = 3 * 60 * 60;

function extractClip(buffer, playhead) {
  const end = Math.min(Math.floor(playhead * SAMPLE_RATE), buffer.length);
  const start = Math.max(0, end - CLIP_SECONDS * SAMPLE_RATE);
  if (end - start < 16) throw new Error("Play a little of the episode first.");

  const samples = new Float32Array(end - start);
  for (let index = 0; index < buffer.numberOfChannels; index++) {
    const channel = buffer.getChannelData(index);
    for (let i = 0; i < samples.length; i++) samples[i] += channel[start + i] / buffer.numberOfChannels;
  }
  if (!samples.some(sample => Math.abs(sample) > 0.0001)) {
    throw new Error("This clip is silent.");
  }
  return { samples, endMs: Math.round(end * 1000 / SAMPLE_RATE) };
}

const player = document.querySelector("[data-podcast-player]");
const searchForm = player.querySelector("[data-podcast-search]");
const searchButton = searchForm.querySelector("button");
const results = player.querySelector("[data-podcast-results]");
const back = player.querySelector("[data-podcast-back]");
const episodeList = player.querySelector("[data-podcast-episodes]");
const show = player.querySelector("[data-podcast-show]");
const episodeSelect = player.querySelector("[data-podcast-episode]");
const episodeQuery = player.querySelector("[data-podcast-episode-query]");
const playingTitle = player.querySelector("[data-podcast-playing]");
const form = player.querySelector("[data-podcast-form]");
const picker = player.querySelector("[data-podcast-file]");
const audio = player.querySelector("[data-podcast-audio]");
const save = player.querySelector("[data-podcast-save]");
const status = player.querySelector("[data-podcast-status]");
const transcript = player.querySelector("[data-podcast-transcript]");
const transcriptText = transcript.querySelector("[data-podcast-text]");
const transcriptRange = transcript.querySelector("[data-podcast-range]");
const highlightLink = transcript.querySelector("[data-podcast-highlight]");

let episodes = [];
let episode = null;
let objectUrl = "";
let decodedEpisode = null;
let audioDownload = null;
let loadingCatalog = false;
let saving = false;
let worker = null;

function post(url, fields) {
  const body = new URLSearchParams({
    ...fields, csrfmiddlewaretoken: form.elements.csrfmiddlewaretoken.value,
  });
  return fetch(url, { method: "POST", body });
}

async function jsonResponse(response, fallback) {
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) throw new Error(result?.error || fallback);
  return result;
}

function refreshControls() {
  const busy = saving || loadingCatalog;
  searchButton.disabled = busy;
  back.disabled = busy;
  episodeQuery.disabled = busy;
  for (const button of results.querySelectorAll("button")) button.disabled = busy;
  picker.disabled = busy;
  episodeSelect.disabled = busy;
  save.disabled = busy || !episode || audio.seeking || !Number.isFinite(audio.duration) ||
    audio.currentTime < 0.01 || audio.currentTime > MAX_EPISODE_SECONDS ||
    (audio.duration > MAX_EPISODE_SECONDS && !episode.timed);
}

function loadEpisode(selected) {
  audio.pause();
  audio.removeAttribute("src");
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = "";
  decodedEpisode = null;
  audioDownload = null;
  episode = selected;
  transcript.hidden = true;
  audio.hidden = !selected;
  playingTitle.hidden = !selected;
  playingTitle.textContent = selected?.title || "";
  status.textContent = "";
  if (selected?.file) {
    objectUrl = URL.createObjectURL(selected.file);
    audio.src = objectUrl;
  } else if (selected) {
    audio.src = selected.audio;
  }
  audio.load();
  refreshControls();
}

function renderEpisodes() {
  const selected = episodeSelect.value;
  const terms = episodeQuery.value.toLocaleLowerCase().trim().split(/\s+/);
  const matching = Array.from(episodes.entries()).filter(([, entry]) => {
    const title = entry.title.toLocaleLowerCase();
    return terms.every(term => title.includes(term));
  });
  const options = Array.from(matching, ([index, entry]) => new Option(entry.title, String(index)));
  episodeSelect.replaceChildren(new Option(options.length ? "Choose an episode" : "No matching episodes", ""), ...options);
  episodeSelect.value = options.some(option => option.value === selected) ? selected : "";
}

async function openShow(feed) {
  if (loadingCatalog || saving) return;
  loadingCatalog = true;
  refreshControls();
  status.textContent = "Loading episodes…";
  try {
    const response = await post(player.dataset.feedUrl, { url: feed });
    const result = await jsonResponse(response, "Couldn’t load episodes for this show.");
    episodes = result.episodes;
    show.textContent = result.title;
    episodeQuery.value = "";
    episodeSelect.value = "";
    renderEpisodes();
    results.hidden = true;
    episodeList.hidden = false;
    picker.value = "";
    loadEpisode(null);
  } catch (error) {
    status.textContent = error.message || "Couldn’t load episodes for this show.";
  } finally {
    loadingCatalog = false;
    refreshControls();
    if (results.hidden && !episodeList.hidden) episodeQuery.focus();
  }
}

searchForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (loadingCatalog || saving) return;
  loadingCatalog = true;
  refreshControls();
  status.textContent = "Searching Apple Podcasts…";
  try {
    const response = await post(searchForm.action, { query: searchForm.elements.query.value.trim() });
    const result = await jsonResponse(response, "Couldn’t search Apple Podcasts.");
    results.replaceChildren();
    for (const show of result.shows) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "text-button";
      button.textContent = show.title;
      button.addEventListener("click", () => openShow(show.feed));
      row.append(button);
      if (show.publisher) {
        const publisher = document.createElement("p");
        publisher.className = "metadata";
        publisher.textContent = show.publisher;
        row.append(publisher);
      }
      results.append(row);
    }
    results.hidden = !result.shows.length;
    back.hidden = !result.shows.length;
    status.textContent = result.shows.length ? "Choose a show." : "No shows found.";
  } catch (error) {
    status.textContent = error.message || "Couldn’t search Apple Podcasts.";
  } finally {
    loadingCatalog = false;
    refreshControls();
  }
});

back.addEventListener("click", () => {
  results.hidden = false;
  results.querySelector("button")?.focus();
});

episodeQuery.addEventListener("input", renderEpisodes);

episodeSelect.addEventListener("change", () => {
  picker.value = "";
  loadEpisode(episodes[episodeSelect.value] || null);
});

picker.addEventListener("change", () => {
  const selected = picker.files[0];
  episodeSelect.value = "";
  if (selected && selected.size > MAX_EPISODE_BYTES) {
    picker.value = "";
    loadEpisode(null);
    status.textContent = "Choose an episode under 200 MB.";
    return;
  }
  const title = selected?.name.replace(/\.[^.]+$/, "").trim().slice(0, 300);
  loadEpisode(selected ? { file: selected, title: title || "Podcast episode" } : null);
});

async function readAudio(response) {
  if (!response.ok || !response.body) throw new Error("The episode audio is unavailable.");
  if (Number(response.headers.get("Content-Length")) > MAX_EPISODE_BYTES) {
    await response.body.cancel();
    throw new Error("The episode is over 200 MB.");
  }
  const stream = response.body.getReader();
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await stream.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_EPISODE_BYTES) {
      await stream.cancel();
      throw new Error("The episode is over 200 MB.");
    }
    chunks.push(value);
  }
  return new Blob(chunks, { type: response.headers.get("Content-Type") || "audio/mpeg" });
}

async function getAudio(selected, relayOnly = false) {
  if (selected.file) return selected.file;
  if (!relayOnly) {
    try {
      return await readAudio(await fetch(selected.audio, { credentials: "omit", referrerPolicy: "no-referrer" }));
    } catch {
      // Some podcast hosts allow streaming but restrict cross-origin reads.
    }
  }
  const response = await post(player.dataset.audioUrl, { episode: selected.token });
  if (!response.ok) await jsonResponse(response, "Couldn’t load the episode audio.");
  return readAudio(response);
}

for (const event of ["loadedmetadata", "timeupdate", "seeking", "seeked", "emptied"]) {
  audio.addEventListener(event, refreshControls);
}
audio.addEventListener("loadedmetadata", () => {
  if (audio.duration > MAX_EPISODE_SECONDS && !episode?.timed) {
    status.textContent = "Transcription supports episodes up to three hours.";
  }
});
audio.addEventListener("error", async () => {
  if (!episode) return;
  const selected = episode;
  if (!selected.file && !objectUrl) {
    status.textContent = "Loading episode audio…";
    try {
      audioDownload ??= getAudio(selected, true);
      const file = await audioDownload;
      if (episode !== selected) return;
      objectUrl = URL.createObjectURL(file);
      audio.src = objectUrl;
      audio.load();
      status.textContent = "";
      return;
    } catch (error) {
      if (episode !== selected) return;
      status.textContent = error.message || "Couldn’t load the episode audio.";
    }
  } else {
    status.textContent = "This audio couldn’t be played. Try a downloaded MP3, M4A, or WAV file.";
  }
  audio.hidden = true;
  episode = null;
  playingTitle.hidden = true;
  refreshControls();
});

function transcribe(samples) {
  return new Promise((resolve, reject) => {
    worker ??= new Worker(player.dataset.transcriptionWorker, { type: "module" });
    const finish = (error, text) => {
      clearTimeout(timeout);
      worker.onmessage = null;
      worker.onerror = null;
      if (error) {
        worker.terminate();
        worker = null;
        reject(new Error(error));
      } else {
        resolve(text);
      }
    };
    const timeout = setTimeout(() => finish("Transcription timed out. Try again."), 240_000);
    worker.onerror = () => finish("The speech model couldn’t load. Check your connection and try again.");
    worker.onmessage = ({ data }) => {
      if (data.phase === "loading") {
        status.textContent = "Loading the speech model. The first save may take a moment…";
      } else if (data.phase === "transcribing") {
        status.textContent = "Transcribing on this device…";
      } else {
        finish(data.error, data.text);
      }
    };
    worker.postMessage(samples, [samples.buffer]);
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (save.disabled) return;
  const playhead = audio.currentTime;
  const selected = episode;
  saving = true;
  refreshControls();
  status.textContent = "Preparing the clip…";

  try {
    let endMs = Math.round(playhead * 1000);
    let text = "";
    if (selected.timed) {
      const response = await post(player.dataset.excerptUrl, { episode: selected.token, end_ms: endMs });
      const result = await jsonResponse(response, "Couldn’t read the published transcript.");
      text = result.text;
    }

    if (!text) {
      if (audio.duration > MAX_EPISODE_SECONDS) throw new Error("Transcription supports episodes up to three hours.");
      if (!decodedEpisode) {
        if (!selected.file && !audioDownload) status.textContent = "Loading audio for transcription…";
        audioDownload ??= getAudio(selected);
        let file;
        try {
          file = await audioDownload;
        } catch (error) {
          audioDownload = null;
          throw error;
        }
        const decoder = new OfflineAudioContext(1, 1, SAMPLE_RATE);
        decodedEpisode = await decoder.decodeAudioData(await file.arrayBuffer());
      }
      const clip = extractClip(decodedEpisode, playhead);
      endMs = clip.endMs;
      text = await transcribe(clip.samples);
    }
    if (!text) throw new Error("No speech was detected in this clip.");

    status.textContent = "Saving transcript…";
    const response = await post(form.action, {
      title: selected.title,
      episode: selected.token || "",
      text: text.slice(0, 12000),
      end_ms: endMs,
    });
    const result = await jsonResponse(response, "Couldn’t save this clip. Try again.");
    transcriptText.textContent = result.text;
    transcriptRange.textContent = result.time_range;
    highlightLink.href = result.url;
    transcript.hidden = false;
    status.textContent = "Saved to Highlights.";
  } catch (error) {
    status.textContent = error.message || "Couldn’t save this clip. Try again.";
  } finally {
    saving = false;
    refreshControls();
  }
});

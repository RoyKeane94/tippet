"use strict";

const captureKey = "tippet.capture";
const closeTabKey = "tippet.closeTab";

function tippetBookmarklet(endpoint) {
  const selectionCache = { text: "" };

  function cacheSelection() {
    const text = String(window.getSelection() || "").trim();
    if (text) selectionCache.text = text.slice(0, 12000);
  }

  function bindSelectionCache() {
    if (bindSelectionCache.ready) return;
    bindSelectionCache.ready = true;
    document.addEventListener("selectionchange", cacheSelection);
    document.addEventListener("mouseup", cacheSelection);
    document.addEventListener("keyup", cacheSelection);
  }

  function openCapture() {
    cacheSelection();
    const selection = (String(window.getSelection() || "").trim() || selectionCache.text).slice(0, 12000);
    const data = new URLSearchParams({
      quotation: selection,
      source_title: document.title.slice(0, 300),
      source_url: location.href.slice(0, 2000),
    });
    if (!["http:", "https:"].includes(location.protocol)) return false;
    window.open(endpoint + "#" + data, "_blank", "noopener,noreferrer");
    return Boolean(selection);
  }

  bindSelectionCache();
  cacheSelection();

  const id = "tippet-capture-button";
  let button = document.getElementById(id);
  if (!button) {
    button = document.createElement("button");
    button.id = id;
    button.type = "button";
    button.title = "Save the selected passage to Tippet";
    button.textContent = "Tippet";
    button.setAttribute("aria-label", "Save selection to Tippet");
    Object.assign(button.style, {
      position: "fixed",
      right: "1rem",
      bottom: "1rem",
      zIndex: "2147483646",
      margin: "0",
      padding: ".55rem .85rem",
      border: "1px solid #3a3d44",
      borderRadius: ".3rem",
      font: '600 .82rem/1.2 system-ui, -apple-system, "Segoe UI", sans-serif',
      color: "#f7f7f8",
      background: "#17181b",
      cursor: "pointer",
      boxShadow: "0 4px 18px #17181b33",
    });
    const toast = document.createElement("div");
    toast.hidden = true;
    toast.setAttribute("role", "status");
    Object.assign(toast.style, {
      position: "fixed",
      right: "1rem",
      bottom: "3.35rem",
      zIndex: "2147483646",
      maxWidth: "14rem",
      padding: ".45rem .65rem",
      borderRadius: ".25rem",
      font: '500 .78rem/1.35 system-ui, -apple-system, "Segoe UI", sans-serif',
      color: "#f7f7f8",
      background: "#3a3d44",
      boxShadow: "0 4px 18px #17181b33",
    });
    document.documentElement.append(toast, button);
    button.addEventListener("click", () => {
      if (!openCapture()) {
        toast.textContent = "Select a passage on the page, then press Tippet.";
        toast.hidden = false;
        clearTimeout(toast._tippetTimer);
        toast._tippetTimer = setTimeout(() => { toast.hidden = true; }, 2400);
      }
    });
  }
  return openCapture();
}

const bridge = document.querySelector("[data-capture-bridge]");
if (bridge) {
  const fragment = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);
  if (fragment) {
    try {
      sessionStorage.setItem(captureKey, JSON.stringify({ fragment, expires: Date.now() + 900000 }));
      sessionStorage.setItem(closeTabKey, "1");
    } catch {
      // The capture form still supports manual entry when storage is unavailable.
    }
  }
  location.replace(bridge.dataset.destination);
}

const highlight = document.querySelector("[data-highlight-form]");
if (highlight) {
  const source = highlight.elements.source_url;
  const status = highlight.querySelector("[data-metadata-status]");
  const note = highlight.elements.observation;
  const sourceDetails = highlight.querySelector("[data-source-details]");
  const sourceFavicon = highlight.querySelector("[data-source-favicon]");
  const privateAction = highlight.querySelector("[data-shortcut-private]");
  let quickCapture = false;
  let request;
  let timer;

  function setMetadataStatus(loading, message = "") {
    if (!status) return;
    status.classList.toggle("metadata-fetching", loading);
    status.textContent = loading ? "Fetching details" : message;
  }

  function guessFavicon(url) {
    try {
      return new URL(url).origin + "/favicon.ico";
    } catch {
      return "";
    }
  }

  function setSourceFavicon(url) {
    if (!sourceFavicon) return;
    if (!url) {
      sourceFavicon.hidden = true;
      sourceFavicon.removeAttribute("src");
      return;
    }
    sourceFavicon.onerror = () => {
      sourceFavicon.hidden = true;
      sourceFavicon.removeAttribute("src");
    };
    sourceFavicon.onload = () => {
      sourceFavicon.hidden = false;
    };
    sourceFavicon.src = url;
  }

  async function retrieveMetadata() {
    if (request) request.abort();
    const url = source.value.trim();
    setMetadataStatus(false);
    if (!url) return;
    if (!/^https?:\/\//i.test(url)) return;
    const current = new AbortController();
    request = current;
    setMetadataStatus(true);
    try {
      const response = await fetch(highlight.dataset.metadataUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRFToken": highlight.elements.csrfmiddlewaretoken.value },
        body: new URLSearchParams({ source_url: url }),
        signal: current.signal,
      });
      const data = response.ok ? await response.json() : {};
      if (current.signal.aborted || source.value.trim() !== url) return;
      let found = false;
      for (const key of ["title", "author", "publication"]) {
        const field = highlight.elements["source_" + key];
        if (typeof data[key] === "string" && data[key]) {
          found = true;
          if (!field.value && !field.dataset.touched) {
            field.value = data[key];
            field.dataset.autofilled = data[key];
          }
        }
      }
      if (typeof data.favicon_url === "string" && data.favicon_url) {
        setSourceFavicon(data.favicon_url);
      } else {
        setSourceFavicon(guessFavicon(url));
      }
      setMetadataStatus(false, found ? "" : "Source details are unavailable. You can enter them yourself.");
    } catch (error) {
      if (error.name !== "AbortError") {
        setSourceFavicon(guessFavicon(url));
        setMetadataStatus(false, "Source details are unavailable. You can enter them yourself.");
      }
    }
  }

  for (const key of ["title", "author", "publication"]) {
    const field = highlight.elements["source_" + key];
    field.addEventListener("input", () => { field.dataset.touched = "true"; });
  }
  source.addEventListener("input", () => {
    if (request) request.abort();
    setMetadataStatus(false);
    const url = source.value.trim();
    setSourceFavicon(url ? guessFavicon(url) : "");
    for (const key of ["title", "author", "publication"]) {
      const field = highlight.elements["source_" + key];
      if (!field.dataset.touched && field.value === field.dataset.autofilled) field.value = "";
      delete field.dataset.autofilled;
    }
    clearTimeout(timer);
    timer = setTimeout(retrieveMetadata, 550);
  });
  sourceDetails.addEventListener("invalid", () => { sourceDetails.open = true; }, true);
  highlight.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing) return;
    const shortcut = event.metaKey || event.ctrlKey;
    const quickSave = quickCapture && event.target === note && !event.shiftKey && !event.altKey;
    if (!shortcut && !quickSave) return;

    event.preventDefault();
    if (!event.repeat) {
      const action = shortcut && event.shiftKey ? highlight.querySelector("[data-shortcut-publish]") : privateAction;
      highlight.requestSubmit(action);
    }
  });

  if (highlight.hasAttribute("data-capture-target")) {
    let captured = false;
    try {
      const stored = sessionStorage.getItem(captureKey);
      sessionStorage.removeItem(captureKey);
      const data = stored && JSON.parse(stored);
      if (data && data.expires > Date.now()) {
        captured = true;
        const fields = new URLSearchParams(data.fragment);
        for (const [name, limit] of [["quotation", 12000], ["source_title", 300], ["source_url", 2000]]) {
          if (!highlight.elements[name].value) highlight.elements[name].value = (fields.get(name) || "").slice(0, limit);
        }
        if (highlight.elements.quotation.value.trim()) {
          quickCapture = true;
          const hint = highlight.querySelector("[data-quick-capture-hint]");
          hint.hidden = false;
          note.setAttribute("aria-describedby", hint.id);
          note.setAttribute("enterkeyhint", "done");
          sourceDetails.open = false;
          note.focus();
        } else {
          highlight.elements.quotation.focus();
        }
        if (source.value) {
          setSourceFavicon(guessFavicon(source.value));
          retrieveMetadata();
        }
      }
      if (captured && sessionStorage.getItem(closeTabKey) === "1") {
        const closeField = document.createElement("input");
        closeField.type = "hidden";
        closeField.name = "close_tab";
        closeField.value = "1";
        highlight.append(closeField);
      } else {
        sessionStorage.removeItem(closeTabKey);
      }
    } catch {
      // Manual entry remains available.
    }
  }
}

function copyButtonLabel(button) {
  return button.dataset.copyLabel || "Copy link";
}

async function copyLink(button) {
  try {
    await navigator.clipboard.writeText(button.dataset.copy);
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = copyButtonLabel(button); }, 1800);
  } catch {
    window.prompt("Copy this link", button.dataset.copy);
  }
}

const sharePrivateDialog = document.querySelector("[data-share-private-dialog]");

for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    if (button.dataset.copyGated === "private" && sharePrivateDialog) {
      const toggle = sharePrivateDialog.querySelector("[data-profile-public-toggle]");
      const enable = sharePrivateDialog.querySelector("[data-share-enable]");
      if (toggle) toggle.checked = false;
      if (enable) enable.disabled = true;
      sharePrivateDialog.showModal();
      return;
    }
    await copyLink(button);
  });
}

if (sharePrivateDialog) {
  const toggle = sharePrivateDialog.querySelector("[data-profile-public-toggle]");
  const enable = sharePrivateDialog.querySelector("[data-share-enable]");
  const visibilityUrl = sharePrivateDialog.querySelector("[data-visibility-url]")?.value;
  const token = sharePrivateDialog.querySelector("[name=csrfmiddlewaretoken]")?.value;
  const statusLink = document.querySelector(".profile-preview-status");
  const copyButton = document.querySelector(".profile-toolbar [data-copy]");

  toggle?.addEventListener("change", () => {
    if (enable) enable.disabled = !toggle.checked;
  });

  enable?.addEventListener("click", async () => {
    if (!toggle?.checked || !visibilityUrl || !token) return;
    enable.disabled = true;
    try {
      const response = await fetch(visibilityUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRFToken": token, "X-Requested-With": "XMLHttpRequest" },
        body: new URLSearchParams({ is_profile_public: "true" }),
      });
      const data = response.ok ? await response.json() : {};
      if (!response.ok || !data.is_profile_public) {
        throw new Error();
      }
      if (copyButton) {
        copyButton.dataset.copy = data.share_url;
        delete copyButton.dataset.copyGated;
        await copyLink(copyButton);
      }
      if (statusLink) {
        statusLink.textContent = "Public";
      }
      sharePrivateDialog.close();
    } catch {
      if (enable) enable.disabled = !toggle.checked;
      window.alert("Couldn't update your profile. Try again from Settings.");
    }
  });
}

const favourites = document.querySelector("[data-favourites]");
if (favourites) {
  const rows = Array.from(favourites.querySelectorAll("[data-favourite-row]"));
  favourites.addEventListener("click", (event) => {
    const action = event.target.closest("[data-move]");
    if (!action) return;
    const current = rows.indexOf(action.closest("[data-favourite-row]"));
    const target = current + Number(action.dataset.move);
    const a = rows[current].querySelectorAll("input, textarea");
    const b = rows[target].querySelectorAll("input, textarea");
    for (let index = 0; index < a.length; index++) {
      [a[index].value, b[index].value] = [b[index].value, a[index].value];
    }
    const focus = rows[target].querySelector("[data-move='" + action.dataset.move + "']") || b[0];
    focus.focus();
    favourites.querySelector("[data-order-status]").textContent =
      "Selection " + (current + 1) + " moved to position " + (target + 1) + ".";
  });
}

if (document.querySelector("[data-close-tab]")) {
  try {
    sessionStorage.removeItem(closeTabKey);
  } catch {
    // Closing still works when storage is unavailable.
  }
  window.close();
}

const instantSearchForm = document.querySelector("[data-instant-search-form]");
if (instantSearchForm) {
  const input = instantSearchForm.querySelector("[data-instant-search]");
  let timer;
  let lastValue = input?.value || "";
  input?.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const value = input.value.trim();
      if (value === lastValue) return;
      lastValue = value;
      const url = new URL(instantSearchForm.getAttribute("action") || location.pathname, location.origin);
      if (value) url.searchParams.set("q", value);
      else url.searchParams.delete("q");
      url.searchParams.delete("page");
      location.assign(url.pathname + url.search);
    }, 280);
  });
}

const showPasswords = document.querySelector("[data-show-passwords]");
if (showPasswords) {
  const fields = showPasswords.getAttribute("aria-controls").split(" ").map(id => document.getElementById(id));
  showPasswords.hidden = false;
  showPasswords.addEventListener("click", () => {
    const visible = showPasswords.getAttribute("aria-pressed") === "true";
    for (const field of fields) field.type = visible ? "password" : "text";
    showPasswords.setAttribute("aria-pressed", String(!visible));
  });
}

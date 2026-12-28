"use strict";

const reader = document.querySelector("[data-reader]");

if (reader) {
  const openForm = reader.querySelector("[data-reader-open]");
  const status = reader.querySelector("[data-reader-status]");
  const library = reader.querySelector("[data-reader-library]");
  const article = reader.querySelector(".reader-article");
  const text = reader.querySelector("[data-reader-text]");
  const notes = reader.querySelector("[data-reader-notes]");
  const highlightButton = reader.querySelector("[data-reader-highlight]");
  const dialog = reader.querySelector(".reader-dialog");
  const noteForm = dialog.querySelector("form");
  const noteError = dialog.querySelector("[data-reader-note-error]");
  let active;
  let selection;
  let editing;
  let displayVersion = 0;

  function csrfToken() {
    return openForm.elements.csrfmiddlewaretoken.value;
  }

  async function postCollection(url, fields) {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrfToken() },
      body: new URLSearchParams(fields),
    });
    let data = {};
    try {
      data = await response.json();
    } catch {
      // Non-JSON responses are treated as failures below.
    }
    if (!response.ok) {
      throw new Error(data.error || "Couldn’t save to your collection.");
    }
    return data;
  }

  function removeHighlightUrl(id) {
    return reader.dataset.removeUrl.replace("/0/", "/" + id + "/");
  }

  function highlightPayload(annotation, article, extra = {}) {
    return {
      url: article.url,
      source_url: article.url,
      source_title: article.title,
      source_author: article.byline || "",
      quotation: annotation.quote,
      observation: annotation.note || "",
      ...extra,
    };
  }

  async function registerArticle(article) {
    return postCollection(reader.dataset.registerUrl, {
      url: article.url,
      title: article.title,
      author: article.byline || "",
    });
  }

  async function syncAnnotation(annotation, article) {
    const fields = highlightPayload(annotation, article);
    if (annotation.serverId) fields.id = String(annotation.serverId);
    const data = await postCollection(reader.dataset.syncUrl, fields);
    annotation.serverId = data.id;
    return data;
  }

  const database = new Promise((resolve, reject) => {
    const request = indexedDB.open("tippet-reader-" + reader.dataset.account, 1);
    request.onupgradeneeded = () => {
      const store = request.result.createObjectStore("articles", { keyPath: "url" });
      store.createIndex("library", ["updatedAt", "title"]);
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });

  async function useStore(mode, run) {
    const db = await database;
    return new Promise((resolve, reject) => {
      const transaction = db.transaction("articles", mode);
      let result;
      transaction.oncomplete = () => resolve(result);
      transaction.onabort = () => reject(transaction.error);
      run(transaction.objectStore("articles"), value => { result = value; });
    });
  }

  function load(url) {
    return useStore("readonly", (store, setResult) => {
      const request = store.get(url);
      request.onsuccess = () => setResult(request.result);
    });
  }

  function write(url, update) {
    return useStore("readwrite", (store, setResult) => {
      const request = store.get(url);
      request.onsuccess = () => {
        const updated = update(request.result);
        if (updated) store.put(updated);
        setResult(updated);
      };
    });
  }

  async function refreshLibrary() {
    const items = await useStore("readonly", (store, setResult) => {
      const entries = [];
      setResult(entries);
      const request = store.index("library").openKeyCursor(null, "prev");
      request.onsuccess = () => {
        const cursor = request.result;
        if (cursor) {
          entries.push({ url: cursor.primaryKey, title: cursor.key[1] });
          cursor.continue();
        }
      };
    });

    library.replaceChildren();
    library.closest("details").hidden = items.length === 0;
    for (const item of items) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "text-button";
      button.textContent = item.title;
      button.addEventListener("click", async () => {
        const version = ++displayVersion;
        try {
          const saved = await load(item.url);
          if (version === displayVersion && saved) showArticle(saved);
        } catch {
          status.textContent = "This article couldn’t be opened from browser storage.";
        }
      });
      row.append(button);
      library.append(row);
    }
    return items;
  }

  function renderMarks(block, index, annotations) {
    const ranges = annotations.flatMap(annotation => {
      const range = annotation.segments.find(segment => segment.block === index);
      return range ? [{ ...range, id: annotation.id }] : [];
    });
    const boundaries = [...new Set([0, block.length, ...ranges.flatMap(range => [range.start, range.end])])]
      .sort((a, b) => a - b);
    const fragment = document.createDocumentFragment();
    boundaries.slice(0, -1).forEach((start, i) => {
      const end = boundaries[i + 1];
      const value = block.slice(start, end);
      const annotation = ranges.find(range => range.start <= start && range.end >= end);
      if (!annotation) {
        fragment.append(value);
        return;
      }
      const mark = document.createElement("mark");
      mark.dataset.annotation = annotation.id;
      mark.textContent = value;
      fragment.append(mark);
    });
    return fragment;
  }

  function showArticle(saved) {
    active = saved;
    selection = null;
    highlightButton.disabled = true;
    article.hidden = false;
    reader.querySelector("[data-reader-title]").textContent = saved.title;
    reader.querySelector("[data-reader-byline]").textContent = saved.byline;
    reader.querySelector("[data-reader-source]").href = saved.url;
    const tags = { heading: "h3", paragraph: "p", "list-item": "p", quote: "blockquote", code: "pre" };
    text.replaceChildren(...saved.blocks.map((block, index) => {
      const node = document.createElement(tags[block.kind] || "p");
      node.dataset.readerBlock = index;
      if (block.kind === "list-item") node.className = "reader-list-item";
      node.append(renderMarks(block.text, index, saved.annotations));
      return node;
    }));

    notes.replaceChildren();
    notes.closest("section").hidden = saved.annotations.length === 0;
    for (const annotation of saved.annotations) {
      const row = document.createElement("li");
      const quote = document.createElement("blockquote");
      const button = document.createElement("button");
      quote.textContent = annotation.quote;
      button.type = "button";
      button.className = "text-button";
      button.textContent = annotation.note ? "Edit note" : "Add a note";
      button.setAttribute("aria-label", button.textContent + " for “" + annotation.quote.slice(0, 55) + "”");
      button.addEventListener("click", () => editNote(annotation.id));
      row.append(quote);
      if (annotation.note) {
        const note = document.createElement("p");
        note.textContent = annotation.note;
        row.append(note);
      }
      row.append(button);
      notes.append(row);
    }
  }

  openForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = openForm.querySelector("button");
    const version = ++displayVersion;
    button.disabled = true;
    status.textContent = "Opening article…";
    try {
      const input = new URL(openForm.elements.url.value);
      input.hash = "";
      let saved = await load(input.href);
      if (!saved) {
        const response = await fetch(reader.dataset.articleUrl, {
          method: "POST",
          body: new URLSearchParams({ url: input.href, csrfmiddlewaretoken: openForm.elements.csrfmiddlewaretoken.value }),
        });
        if (response.redirected) {
          location.assign(response.url);
          return;
        }
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "The article couldn’t be opened.");
        saved = await write(data.url, existing => existing || { ...data, annotations: [], updatedAt: Date.now() });
      }
      if (version === displayVersion) {
        showArticle(saved);
        try {
          await registerArticle(saved);
          status.textContent = "Article added to your collection.";
        } catch (error) {
          status.textContent = error.message || "Opened here, but the URL couldn’t be registered.";
        }
        openForm.reset();
      }
      await refreshLibrary();
      navigator.storage?.persist?.().catch(() => {});
    } catch (error) {
      if (version === displayVersion) {
        status.textContent = error instanceof DOMException ? "The article couldn’t be saved in browser storage." :
          error.message || "The article couldn’t be opened.";
      }
    } finally {
      button.disabled = false;
    }
  });

  function blockAt(node) {
    const element = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    return element?.closest("[data-reader-block]");
  }

  function offsetWithin(block, node, offset) {
    const before = document.createRange();
    before.selectNodeContents(block);
    before.setEnd(node, offset);
    return before.toString().length;
  }

  function readSelection() {
    const selected = window.getSelection();
    if (!active || !selected?.rangeCount || selected.isCollapsed) return null;
    const range = selected.getRangeAt(0);
    const startBlock = blockAt(range.startContainer);
    const endBlock = blockAt(range.endContainer);
    if (!text.contains(startBlock) || !text.contains(endBlock)) return null;
    const startIndex = Number(startBlock.dataset.readerBlock);
    const endIndex = Number(endBlock.dataset.readerBlock);
    const segments = [];
    for (let block = startIndex; block <= endIndex; block++) {
      const start = block === startIndex ? offsetWithin(startBlock, range.startContainer, range.startOffset) : 0;
      const end = block === endIndex ? offsetWithin(endBlock, range.endContainer, range.endOffset) : active.blocks[block].text.length;
      if (end > start) segments.push({ block, start, end });
    }
    const quote = segments.map(({ block, start, end }) => active.blocks[block].text.slice(start, end)).join("\n").trim();
    return quote ? { segments, quote } : null;
  }

  document.addEventListener("selectionchange", () => {
    const current = readSelection();
    if (current) selection = current;
    highlightButton.disabled = !selection;
  });
  text.addEventListener("pointerdown", () => {
    selection = null;
    highlightButton.disabled = true;
  });

  async function saveHighlight() {
    if (!active || !selection) return;
    const { url } = active;
    const annotation = { ...selection, id: crypto.randomUUID(), note: "" };
    selection = null;
    highlightButton.disabled = true;
    window.getSelection()?.removeAllRanges();
    try {
      await syncAnnotation(annotation, active);
      const saved = await write(url, existing => existing && {
        ...existing, annotations: [...existing.annotations, annotation], updatedAt: Date.now(),
      });
      if (active?.url === url && saved) showArticle(saved);
      status.textContent = saved ? "Highlight saved to your collection. Select it to add a note." : "This article was removed.";
    } catch (error) {
      status.textContent = error.message || "This highlight couldn’t be saved.";
    }
  }

  highlightButton.addEventListener("click", saveHighlight);
  document.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing || event.repeat || event.altKey || event.metaKey || event.ctrlKey ||
        event.shiftKey || dialog.open || event.target.closest?.("input, textarea, button, a, summary")) return;
    selection = readSelection();
    if (selection) {
      event.preventDefault();
      saveHighlight();
    }
  });

  function editNote(id) {
    const annotation = active?.annotations.find(item => item.id === id);
    if (!annotation) return;
    editing = { url: active.url, id };
    dialog.querySelector("[data-reader-quote]").textContent = annotation.quote;
    noteForm.elements.note.value = annotation.note;
    noteError.textContent = "";
    dialog.showModal();
    noteForm.elements.note.focus();
  }

  text.addEventListener("click", event => {
    const mark = event.target.closest("mark[data-annotation]");
    if (mark && window.getSelection()?.isCollapsed) editNote(mark.dataset.annotation);
  });

  async function changeNote(remove) {
    const { url, id } = editing;
    const note = noteForm.elements.note.value.trim();
    const actions = [...noteForm.querySelectorAll("button")];
    actions.forEach(button => { button.disabled = true; });
    const annotation = active?.annotations.find(item => item.id === id);
    try {
      if (annotation?.serverId && remove) {
        await postCollection(removeHighlightUrl(annotation.serverId), {});
      } else if (annotation && !remove) {
        annotation.note = note;
        await syncAnnotation(annotation, active);
      }
      const saved = await write(url, existing => existing && {
        ...existing,
        annotations: remove ? existing.annotations.filter(item => item.id !== id) :
          existing.annotations.map(item => item.id === id ? { ...item, note } : item),
        updatedAt: Date.now(),
      });
      dialog.close();
      if (active?.url === url && saved) showArticle(saved);
      status.textContent = remove ? "Highlight removed from your collection." : "Note saved to your collection.";
    } catch (error) {
      noteError.textContent = error.message || "The change couldn’t be saved.";
    } finally {
      actions.forEach(button => { button.disabled = false; });
    }
  }

  noteForm.addEventListener("submit", event => {
    event.preventDefault();
    changeNote(false);
  });
  noteForm.querySelector("[data-reader-note-cancel]").addEventListener("click", () => dialog.close());
  noteForm.querySelector("[data-reader-note-remove]").addEventListener("click", () => changeNote(true));
  noteForm.elements.note.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !event.repeat) {
      event.preventDefault();
      const submit = noteForm.querySelector("[type=submit]");
      if (!submit.disabled) noteForm.requestSubmit(submit);
    }
  });

  reader.querySelector("[data-reader-remove]").addEventListener("click", async () => {
    if (!active || !window.confirm("Remove this saved article and its highlights from this browser?")) return;
    const { url } = active;
    try {
      await useStore("readwrite", store => store.delete(url));
      if (active?.url === url) {
        active = selection = null;
        article.hidden = true;
        text.replaceChildren();
        notes.replaceChildren();
      }
      await refreshLibrary();
      status.textContent = "Article removed from this browser.";
    } catch {
      status.textContent = "This article couldn’t be removed.";
    }
  });

  function openFromQuery() {
    const raw = new URLSearchParams(location.search).get("url");
    if (!raw) return false;
    try {
      const input = new URL(raw);
      if (!["http:", "https:"].includes(input.protocol)) return false;
      openForm.elements.url.value = input.href.slice(0, 2000);
      openForm.requestSubmit(openForm.querySelector("button"));
      return true;
    } catch {
      return false;
    }
  }

  const initialVersion = displayVersion;
  refreshLibrary().then(async items => {
    if (openFromQuery()) return;
    if (items.length) {
      const saved = await load(items[0].url);
      if (saved && initialVersion === displayVersion) showArticle(saved);
    }
  }).catch(() => {
    status.textContent = "Reader needs browser storage. This browser couldn’t open it.";
  });
}

const qs = new URLSearchParams(window.location.search);
const TOKEN = qs.get("token") || "";

const metaEl = document.getElementById("meta");
const scopeEl = document.getElementById("scope");
const contentEl = document.getElementById("content");
const refreshEl = document.getElementById("refresh");
const commitIntentEl = document.getElementById("commit-intent");
const exitEl = document.getElementById("exit");

async function api(path, options = {}) {
  const headers = options.headers || {};
  if (TOKEN) headers["X-Session-Token"] = TOKEN;
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`${res.status}: ${txt}`);
  }
  return res.json();
}

function esc(s) {
  return (s || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function requireCodeMirror() {
  if (!window.CM6 || typeof window.CM6.createEditor !== "function") {
    throw new Error("CodeMirror 6 bundle is required but not loaded.");
  }
}

function serializeHunkBody(lines) {
  return (lines || [])
    .map((l) => `${l.type === "add" ? "+" : l.type === "remove" ? "-" : " "}${l.text}`)
    .join("\n");
}

function buildEditedPatch(filePath, oldStart, newStart, section, bodyText) {
  const rows = bodyText.replace(/\r\n/g, "\n").split("\n");
  while (rows.length && rows[rows.length - 1] === "") rows.pop();
  const normalized = [];
  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i];
    if (!row.length) {
      throw new Error(`Line ${i + 1} is empty; include a diff prefix (space, +, -).`);
    }
    const prefix = row[0];
    if (prefix !== " " && prefix !== "+" && prefix !== "-") {
      throw new Error(`Line ${i + 1} must start with diff prefix (space, +, -).`);
    }
    normalized.push(row);
  }

  if (!normalized.length) {
    throw new Error("Edited hunk cannot be empty.");
  }

  let oldLen = 0;
  let newLen = 0;
  for (const row of normalized) {
    const prefix = row[0];
    if (prefix === " " || prefix === "-") oldLen += 1;
    if (prefix === " " || prefix === "+") newLen += 1;
  }

  const sec = section ? ` ${section}` : "";
  const header = `@@ -${oldStart},${oldLen} +${newStart},${newLen} @@${sec}`;
  return [
    `diff --git a/${filePath} b/${filePath}`,
    `--- a/${filePath}`,
    `+++ b/${filePath}`,
    header,
    ...normalized,
    "",
  ].join("\n");
}

function createCodeMirrorFromTextarea(textarea, readOnly, mode = "diff") {
  requireCodeMirror();
  const host = document.createElement("div");
  host.className = readOnly ? "cm6-readonly-host" : "cm6-editor-host";
  textarea.insertAdjacentElement("afterend", host);
  textarea.style.display = "none";
  return window.CM6.createEditor({
    parent: host,
    doc: textarea.value,
    readOnly,
    mode,
  });
}

function ensureHunkEditor(editorEl) {
  if (editorEl._cm) return editorEl._cm;
  const textarea = editorEl.querySelector(".hunk-editor-text");
  if (!textarea) throw new Error("Hunk editor textarea missing");
  const cm = createCodeMirrorFromTextarea(textarea, false);
  editorEl._cm = cm;
  return cm;
}

function getEditorText(editorEl) {
  if (!editorEl?._cm) throw new Error("Hunk editor is not initialized");
  return window.CM6.getText(editorEl._cm);
}

function mountReadOnlyView(hunkEl) {
  const textarea = hunkEl.querySelector(".hunk-view-text");
  if (!textarea) throw new Error("Hunk view textarea missing");
  const cm = createCodeMirrorFromTextarea(textarea, true, "diff");
  hunkEl._cmView = cm;
}

function mountReadOnlyText(panelEl, text) {
  const textarea = document.createElement("textarea");
  textarea.className = "untracked-code-text";
  textarea.textContent = text;
  panelEl.appendChild(textarea);
  panelEl._cmView = createCodeMirrorFromTextarea(textarea, true, "plain");
}

async function loadUntrackedContents(untracked) {
  await Promise.all(
    untracked.map(async (filePath) => {
      const panel = contentEl.querySelector(`.untracked-content[data-file-path="${CSS.escape(filePath)}"]`);
      if (!panel) return;
      panel.innerHTML = `<div class="untracked-meta">Loading…</div>`;
      try {
        const data = await api(`/api/untracked/content?file_path=${encodeURIComponent(filePath)}`);
        if (!panel.isConnected) return;
        if (data.is_binary) {
          panel.innerHTML = `<div class="untracked-meta">binary file • ${data.size} bytes${data.truncated ? " • truncated" : ""}</div>`;
        } else {
          panel.innerHTML = `<div class="untracked-meta">${data.size} bytes${data.truncated ? " • truncated" : ""}</div>`;
          mountReadOnlyText(panel, data.content);
        }
      } catch (e) {
        if (!panel.isConnected) return;
        panel.innerHTML = `<div class="error">${esc(String(e))}</div>`;
      }
    })
  );
}

async function loadMeta() {
  const meta = await api("/api/meta");
  metaEl.textContent = `${meta.repo_root} • ${meta.branch} • base_ref=${meta.base_ref}`;
}

async function loadAllDiffs() {
  const scope = scopeEl.value;
  const bundlesPromise = api(`/api/diffs?scope=${encodeURIComponent(scope)}`);
  const untrackedPromise = scope === "branch" ? Promise.resolve([]) : api("/api/untracked");
  const [bundles, untracked] = await Promise.all([bundlesPromise, untrackedPromise]);
  renderAllDiffs(scope, bundles, untracked);
  await updateExitVisibility();
}

async function updateExitVisibility() {
  if (!exitEl) return;
  const [unstaged, staged, untracked] = await Promise.all([
    api("/api/files?scope=unstaged"),
    api("/api/files?scope=staged"),
    api("/api/untracked"),
  ]);
  const done = unstaged.length === 0 && staged.length === 0 && untracked.length === 0;
  exitEl.style.display = done ? "" : "none";
}

function renderAllDiffs(scope, bundles, untracked) {
  contentEl.innerHTML = "";

  if (untracked.length) {
    const untrackedSection = document.createElement("section");
    untrackedSection.className = "untracked-section";
    const rows = untracked
      .map(
        (f) => `
          <div class="untracked-row">
            <div class="untracked-main">
              <div class="untracked-path">${esc(f)}</div>
              <div class="untracked-actions">
                <button class="untracked-add" data-file-path="${esc(f)}">Add</button>
                <button class="untracked-remove" data-file-path="${esc(f)}">Remove</button>
                <button class="untracked-ignore-repo" data-file-path="${esc(f)}">Ignore (repo)</button>
                <button class="untracked-ignore-local" data-file-path="${esc(f)}">Ignore (local)</button>
              </div>
            </div>
            <div class="untracked-content" data-file-path="${esc(f)}"></div>
          </div>
        `
      )
      .join("");
    untrackedSection.innerHTML = `
      <div class="file-header">Untracked files</div>
      <div class="untracked-list">${rows}</div>
    `;
    contentEl.appendChild(untrackedSection);
    loadUntrackedContents(untracked);
  }

  if (!bundles.length) {
    const msg = document.createElement("div");
    msg.className = "error";
    msg.textContent = `No changed files in ${scope} scope.`;
    contentEl.appendChild(msg);
  }

  for (const bundle of bundles) {
    const fileSection = document.createElement("section");
    fileSection.className = "file-section";
    fileSection.innerHTML = `<div class="file-header">${esc(bundle.file_path)}</div>`;

    const byId = Object.fromEntries((bundle.threads || []).map((t) => [t.identity.thread_id, t]));
    for (const h of bundle.diff.hunks) {
      const thread = byId[h.thread_id];
      const comments = (thread?.comments || [])
        .map((c) => `<div class="comment"><div class="comment-meta">${esc(c.author)} • ${esc(c.created_at)}</div><div>${esc(c.body)}</div></div>`)
        .join("");

      const status = thread?.status?.resolved ? "resolved" : "unresolved";
      const orphanCls = thread?.binding?.orphaned ? "orphan" : "";
      const sessionFile = thread?.binding?.pi_session_file || "";
      const exportFile = thread?.binding?.pi_export_file || "";
      const sessionLink = sessionFile
        ? `/api/thread/${encodeURIComponent(h.thread_id)}/pi-artifact?scope=${encodeURIComponent(scope)}&file_path=${encodeURIComponent(bundle.file_path)}&kind=session&token=${encodeURIComponent(TOKEN)}`
        : "";
      const htmlLink = exportFile
        ? `/api/thread/${encodeURIComponent(h.thread_id)}/pi-artifact?scope=${encodeURIComponent(scope)}&file_path=${encodeURIComponent(bundle.file_path)}&kind=html&token=${encodeURIComponent(TOKEN)}`
        : "";
      const sessionInfo = [
        sessionLink ? `<a href="${sessionLink}" target="_blank" rel="noopener">session</a>` : "",
        htmlLink ? `<a href="${htmlLink}" target="_blank" rel="noopener">html</a>` : "",
      ].filter(Boolean).join(" • ");
      const stageDisabled = scope === "staged" || scope === "branch" ? "disabled" : "";
      const discardDisabled = scope === "branch" ? "disabled" : "";
      const editDisabled = scope === "branch" ? "disabled" : "";
      const stageTitle =
        scope === "staged"
          ? "Already staged"
          : scope === "branch"
            ? "Read-only in branch scope"
            : "Stage this hunk";
      const discardTitle =
        scope === "staged"
          ? "Unstage this hunk"
          : scope === "branch"
            ? "Read-only in branch scope"
            : "Discard this hunk from working tree";

      const div = document.createElement("section");
      div.className = "hunk";
      div.innerHTML = `
        <div class="hunk-header">${esc(h.header)} • thread=${esc(h.thread_id)}</div>
        <div class="hunk-view">
          <textarea class="hunk-view-text">${esc(serializeHunkBody(h.lines))}</textarea>
        </div>
        <div class="thread">
          <div class="thread-meta ${orphanCls}">status=${status}${thread?.binding?.orphaned ? " • orphaned" : ""}${sessionInfo ? ` • ${sessionInfo}` : ""}</div>
          <div class="hunk-actions">
            <button class="stage-hunk" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" title="${esc(stageTitle)}" ${stageDisabled}>Stage hunk</button>
            <button class="discard-hunk" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" title="${esc(discardTitle)}" ${discardDisabled}>${scope === "staged" ? "Unstage hunk" : "Discard hunk"}</button>
            <button class="edit-hunk-toggle" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" ${editDisabled}>Edit hunk</button>
          </div>
          <div class="hunk-editor" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" data-old-start="${h.coords.old_start}" data-new-start="${h.coords.new_start}" data-section="${encodeURIComponent(h.section || "")}" style="display:none">
            <textarea class="hunk-editor-text">${esc(serializeHunkBody(h.lines))}</textarea>
            <div class="hunk-editor-actions">
              <button class="apply-hunk-edit" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}">Apply edit</button>
              <button class="cancel-hunk-edit" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}">Cancel</button>
            </div>
          </div>
          ${comments}
          <form data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" class="comment-form">
            <textarea name="body" rows="3" placeholder="Give feedback to pi for this hunk"></textarea>
            <div><button type="submit">Send to pi</button></div>
          </form>
        </div>
      `;
      fileSection.appendChild(div);
      mountReadOnlyView(div.querySelector(".hunk-view"));
    }

    contentEl.appendChild(fileSection);
  }

  for (const form of contentEl.querySelectorAll(".comment-form")) {
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const threadId = form.getAttribute("data-thread-id");
      const filePath = form.getAttribute("data-file-path");
      const textarea = form.querySelector("textarea");
      const submitBtn = form.querySelector("button[type='submit']");
      const prompt = textarea.value.trim();
      if (!threadId || !filePath) {
        window.alert("Missing thread context for this hunk.");
        return;
      }
      if (!prompt) return;

      const oldText = submitBtn?.textContent || "Send to pi";
      const pending = document.createElement("div");
      pending.className = "comment comment-pending";
      pending.innerHTML = `
        <div class="comment-meta">you • pending</div>
        <div>${esc(prompt)}</div>
        <div class="comment-meta">pi is working…</div>
      `;
      form.parentNode.insertBefore(pending, form);

      textarea.value = "";
      textarea.disabled = true;
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Working...";
      }
      try {
        const res = await api(`/api/thread/${encodeURIComponent(threadId)}/pi-comment`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            scope: scopeEl.value,
            file_path: filePath,
            prompt,
            author: "pi",
            export_html: true,
          }),
        });
        console.info("pi session", res?.pi?.session_file, "export", res?.pi?.export_file);
        await loadAllDiffs();
      } catch (e) {
        pending.remove();
        textarea.value = prompt;
        window.alert(`Send to pi failed:\n${String(e)}`);
      } finally {
        textarea.disabled = false;
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = oldText;
        }
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".stage-hunk")) {
    btn.addEventListener("click", async () => {
      const threadId = btn.getAttribute("data-thread-id");
      const filePath = btn.getAttribute("data-file-path");
      if (!threadId || !filePath) return;
      btn.disabled = true;
      try {
        await api(`/api/hunk/${encodeURIComponent(threadId)}/stage`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scope: scopeEl.value, file_path: filePath }),
        });
      } finally {
        await loadAllDiffs();
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".discard-hunk")) {
    btn.addEventListener("click", async () => {
      const threadId = btn.getAttribute("data-thread-id");
      const filePath = btn.getAttribute("data-file-path");
      if (!threadId || !filePath) return;
      btn.disabled = true;
      try {
        await api(`/api/hunk/${encodeURIComponent(threadId)}/discard`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scope: scopeEl.value, file_path: filePath }),
        });
      } finally {
        await loadAllDiffs();
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".edit-hunk-toggle")) {
    btn.addEventListener("click", () => {
      const threadId = btn.getAttribute("data-thread-id");
      const filePath = btn.getAttribute("data-file-path");
      const editor = contentEl.querySelector(`.hunk-editor[data-file-path="${CSS.escape(filePath)}"][data-thread-id="${CSS.escape(threadId)}"]`);
      if (!editor) return;
      const opening = editor.style.display === "none";
      editor.style.display = opening ? "block" : "none";
      if (opening) {
        ensureHunkEditor(editor);
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".cancel-hunk-edit")) {
    btn.addEventListener("click", () => {
      const threadId = btn.getAttribute("data-thread-id");
      const filePath = btn.getAttribute("data-file-path");
      const editor = contentEl.querySelector(`.hunk-editor[data-file-path="${CSS.escape(filePath)}"][data-thread-id="${CSS.escape(threadId)}"]`);
      if (!editor) return;
      editor.style.display = "none";
    });
  }

  for (const btn of contentEl.querySelectorAll(".apply-hunk-edit")) {
    btn.addEventListener("click", async () => {
      const threadId = btn.getAttribute("data-thread-id");
      const filePath = btn.getAttribute("data-file-path");
      const editor = contentEl.querySelector(`.hunk-editor[data-file-path="${CSS.escape(filePath)}"][data-thread-id="${CSS.escape(threadId)}"]`);
      if (!threadId || !filePath || !editor) return;

      const text = getEditorText(editor);
      const oldStart = Number(editor.getAttribute("data-old-start") || "0");
      const newStart = Number(editor.getAttribute("data-new-start") || "0");
      const section = decodeURIComponent(editor.getAttribute("data-section") || "");

      let patchText;
      try {
        patchText = buildEditedPatch(filePath, oldStart, newStart, section, text);
      } catch (e) {
        window.alert(String(e));
        return;
      }

      btn.disabled = true;
      try {
        await api(`/api/hunk/${encodeURIComponent(threadId)}/edit`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scope: scopeEl.value, file_path: filePath, patch_text: patchText }),
        });
      } catch (e) {
        window.alert(`Edit failed:\n${String(e)}`);
      } finally {
        await loadAllDiffs();
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".untracked-add")) {
    btn.addEventListener("click", async () => {
      const filePath = btn.getAttribute("data-file-path");
      if (!filePath) return;
      btn.disabled = true;
      try {
        await api("/api/untracked/add", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ file_path: filePath }),
        });
      } finally {
        await loadAllDiffs();
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".untracked-remove")) {
    btn.addEventListener("click", async () => {
      const filePath = btn.getAttribute("data-file-path");
      if (!filePath) return;
      if (!window.confirm(`Remove untracked file from disk?\n\n${filePath}`)) return;
      btn.disabled = true;
      try {
        await api("/api/untracked/remove", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ file_path: filePath }),
        });
      } finally {
        await loadAllDiffs();
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".untracked-ignore-repo")) {
    btn.addEventListener("click", async () => {
      const filePath = btn.getAttribute("data-file-path");
      if (!filePath) return;
      btn.disabled = true;
      try {
        await api("/api/untracked/ignore", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ file_path: filePath, target: "repo" }),
        });
      } finally {
        await loadAllDiffs();
      }
    });
  }

  for (const btn of contentEl.querySelectorAll(".untracked-ignore-local")) {
    btn.addEventListener("click", async () => {
      const filePath = btn.getAttribute("data-file-path");
      if (!filePath) return;
      btn.disabled = true;
      try {
        await api("/api/untracked/ignore", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ file_path: filePath, target: "local" }),
        });
      } finally {
        await loadAllDiffs();
      }
    });
  }
}

scopeEl.addEventListener("change", loadAllDiffs);
refreshEl.addEventListener("click", loadAllDiffs);
if (commitIntentEl) {
  commitIntentEl.addEventListener("click", async () => {
    commitIntentEl.disabled = true;
    try {
      const res = await api("/api/commit/from-intent", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ intent_path: ".review/intent.md" }),
      });
      const out = res?.output ? `\n\n${res.output}` : "";
      window.alert(`Commit created from .review/intent.md${out}`);
      await loadAllDiffs();
    } catch (e) {
      window.alert(`Commit failed:\n${String(e)}`);
    } finally {
      commitIntentEl.disabled = false;
    }
  });
}
if (exitEl) {
  exitEl.addEventListener("click", async () => {
    exitEl.disabled = true;
    try {
      await api("/api/exit", { method: "POST" });
      contentEl.innerHTML = `<div>Server stopped. You can close this tab.</div>`;
    } catch (e) {
      contentEl.innerHTML = `<div class="error">${esc(String(e))}</div>`;
      exitEl.disabled = false;
    }
  });
}

(async () => {
  try {
    requireCodeMirror();
    await loadMeta();
    await loadAllDiffs();
  } catch (e) {
    contentEl.innerHTML = `<div class="error">${esc(String(e))}</div>`;
  }
})();

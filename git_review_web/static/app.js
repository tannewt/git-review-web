const qs = new URLSearchParams(window.location.search);
const TOKEN = qs.get("token") || "";

const metaEl = document.getElementById("meta");
const scopeEl = document.getElementById("scope");
const contentEl = document.getElementById("content");
const refreshEl = document.getElementById("refresh");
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

async function loadMeta() {
  const meta = await api("/api/meta");
  metaEl.textContent = `${meta.repo_root} • ${meta.branch} • base_ref=${meta.base_ref}`;
}

async function loadAllDiffs() {
  const scope = scopeEl.value;
  const [bundles, untracked] = await Promise.all([
    api(`/api/diffs?scope=${encodeURIComponent(scope)}`),
    api("/api/untracked"),
  ]);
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
            <div class="untracked-path">${esc(f)}</div>
            <div class="untracked-actions">
              <button class="untracked-view" data-file-path="${esc(f)}">View</button>
              <button class="untracked-add" data-file-path="${esc(f)}">Add</button>
              <button class="untracked-remove" data-file-path="${esc(f)}">Remove</button>
              <button class="untracked-ignore-repo" data-file-path="${esc(f)}">Ignore (repo)</button>
              <button class="untracked-ignore-local" data-file-path="${esc(f)}">Ignore (local)</button>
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
      const div = document.createElement("section");
      div.className = "hunk";
      const lines = h.lines
        .map((l) => `<div class="line ${l.type}">${esc(l.type === "add" ? "+" : l.type === "remove" ? "-" : " ")}${esc(l.text)}</div>`)
        .join("");
      const comments = (thread?.comments || [])
        .map((c) => `<div class="comment"><div class="comment-meta">${esc(c.author)} • ${esc(c.created_at)}</div><div>${esc(c.body)}</div></div>`)
        .join("");

      const status = thread?.status?.resolved ? "resolved" : "unresolved";
      const orphanCls = thread?.binding?.orphaned ? "orphan" : "";
      const stageDisabled = scope === "staged" ? "disabled" : "";
      const stageTitle = scope === "staged" ? "Already staged" : "Stage this hunk";
      const discardTitle = scope === "staged" ? "Unstage this hunk" : "Discard this hunk from working tree";

      div.innerHTML = `
        <div class="hunk-header">${esc(h.header)} • thread=${esc(h.thread_id)}</div>
        ${lines}
        <div class="thread">
          <div class="thread-meta ${orphanCls}">status=${status}${thread?.binding?.orphaned ? " • orphaned" : ""}</div>
          <div class="hunk-actions">
            <button class="stage-hunk" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" title="${esc(stageTitle)}" ${stageDisabled}>Stage hunk</button>
            <button class="discard-hunk" data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" title="${esc(discardTitle)}">${scope === "staged" ? "Unstage hunk" : "Discard hunk"}</button>
          </div>
          ${comments}
          <form data-file-path="${esc(bundle.file_path)}" data-thread-id="${esc(h.thread_id)}" class="comment-form">
            <textarea name="body" rows="3" placeholder="Add comment"></textarea>
            <div><button type="submit">Comment</button></div>
          </form>
        </div>
      `;
      fileSection.appendChild(div);
    }

    contentEl.appendChild(fileSection);
  }

  for (const form of contentEl.querySelectorAll(".comment-form")) {
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const threadId = form.getAttribute("data-thread-id");
      const filePath = form.getAttribute("data-file-path");
      const body = form.querySelector("textarea").value.trim();
      if (!body) return;
      await api(`/api/thread/${encodeURIComponent(threadId)}/comment`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope: scopeEl.value, file_path: filePath, body, author: "local" }),
      });
      await loadAllDiffs();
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

  for (const btn of contentEl.querySelectorAll(".untracked-view")) {
    btn.addEventListener("click", async () => {
      const filePath = btn.getAttribute("data-file-path");
      if (!filePath) return;
      const panel = contentEl.querySelector(`.untracked-content[data-file-path="${CSS.escape(filePath)}"]`);
      if (!panel) return;
      if (panel.getAttribute("data-open") === "1") {
        panel.innerHTML = "";
        panel.setAttribute("data-open", "0");
        btn.textContent = "View";
        return;
      }
      btn.disabled = true;
      try {
        const data = await api(`/api/untracked/content?file_path=${encodeURIComponent(filePath)}`);
        if (data.is_binary) {
          panel.innerHTML = `<div class="untracked-meta">binary file • ${data.size} bytes${data.truncated ? " • truncated" : ""}</div>`;
        } else {
          panel.innerHTML = `<div class="untracked-meta">${data.size} bytes${data.truncated ? " • truncated" : ""}</div><pre>${esc(data.content)}</pre>`;
        }
        panel.setAttribute("data-open", "1");
        btn.textContent = "Hide";
      } finally {
        btn.disabled = false;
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
    await loadMeta();
    await loadAllDiffs();
  } catch (e) {
    contentEl.innerHTML = `<div class="error">${esc(String(e))}</div>`;
  }
})();

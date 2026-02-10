const qs = new URLSearchParams(window.location.search);
const TOKEN = qs.get("token") || "";

const metaEl = document.getElementById("meta");
const scopeEl = document.getElementById("scope");
const contentEl = document.getElementById("content");
const refreshEl = document.getElementById("refresh");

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
  const bundles = await api(`/api/diffs?scope=${encodeURIComponent(scope)}`);
  renderAllDiffs(scope, bundles);
}

function renderAllDiffs(scope, bundles) {
  contentEl.innerHTML = "";
  if (!bundles.length) {
    contentEl.innerHTML = `<div class="error">No changed files in ${esc(scope)} scope.</div>`;
    return;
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
}

scopeEl.addEventListener("change", loadAllDiffs);
refreshEl.addEventListener("click", loadAllDiffs);

(async () => {
  try {
    await loadMeta();
    await loadAllDiffs();
  } catch (e) {
    contentEl.innerHTML = `<div class="error">${esc(String(e))}</div>`;
  }
})();

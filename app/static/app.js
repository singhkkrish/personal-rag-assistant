const $ = (id) => document.getElementById(id);
const state = { chatId: null, selected: new Set(), busy: false, poll: null, docs: [] };

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
function toast(message) {
  const t = $("toast");
  t.textContent = message;
  t.classList.add("show");
  clearTimeout(t.timer);
  t.timer = setTimeout(() => t.classList.remove("show"), 3500);
}
async function api(path, options = {}) {
  const res = await fetch("/api" + path, options);
  if (res.status === 401 && path !== "/login") { showLogin(); throw new Error("Please log in."); }
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Request failed");
  return res.json();
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// ---------- safe Markdown (all input is HTML-escaped first) ----------
const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function inline(s) {
  return s.split(/(`[^`]*`)/).map((part) => part.startsWith("`") && part.length > 1
    ? `<code>${part.slice(1, -1)}</code>`
    : part.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
          .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
          .replace(/\[(\d+(?:\s*,\s*\d+)*)\]/g, (_, nums) => nums.split(",").map((n) => `<button type="button" class="cite" data-n="${n.trim()}">${n.trim()}</button>`).join(""))
  ).join("");
}
function markdown(text) {
  const lines = escapeHtml(text).split("\n");
  let html = "", list = null;
  const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      closeList();
      const code = [];
      while (++i < lines.length && !lines[i].trim().startsWith("```")) code.push(lines[i]);
      html += `<pre><code>${code.join("\n")}</code></pre>`;
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line)) {
      closeList();
      const rows = [];
      for (; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++)
        if (!/^[\s|:-]+$/.test(lines[i])) rows.push(lines[i].trim().slice(1, -1).split("|"));
      i--;
      html += "<table>" + rows.map((r, n) => "<tr>" + r.map((c) => n ? `<td>${inline(c.trim())}</td>` : `<th>${inline(c.trim())}</th>`).join("") + "</tr>").join("") + "</table>";
      continue;
    }
    const item = line.match(/^\s*([-*]|\d+\.)\s+(.*)/);
    if (item) {
      const type = /\d/.test(item[1]) ? "ol" : "ul";
      if (list !== type) { closeList(); html += type === "ol" ? `<ol start="${parseInt(item[1])}">` : "<ul>"; list = type; }
      html += `<li>${inline(item[2])}</li>`;
      continue;
    }
    closeList();
    const heading = line.match(/^(#{1,4})\s+(.*)/);
    if (heading) html += `<h${heading[1].length + 2}>${inline(heading[2])}</h${heading[1].length + 2}>`;
    else if (line.trim()) html += `<p>${inline(line)}</p>`;
  }
  closeList();
  return html;
}

// ---------- messages ----------
function showSource(s) {
  $("sourceTitle").textContent = `[${s.n}] ${s.name}` + (s.page ? ` · page ${s.page}` : "");
  $("sourceText").textContent = s.text;
  $("sourceDialog").showModal();
}
function renderAssistant(node, content, sources) {
  node.innerHTML = markdown(content || "Thinking…");
  node.querySelectorAll(".cite").forEach((b) => {
    const source = sources.find((s) => s.n === Number(b.dataset.n));
    if (source) b.onclick = () => showSource(source); else b.replaceWith(`[${b.dataset.n}]`);
  });
  if (sources.length) {
    node.append(el("div", { className: "sources" }, ...sources.map((s) =>
      el("button", { type: "button", textContent: `[${s.n}] ${s.name}${s.page ? " p." + s.page : ""}`, onclick: () => showSource(s) }))));
  }
}
function addMessage(role, content, sources = []) {
  $("messages").querySelector(".empty")?.remove();
  const node = el("div", { className: "msg " + role });
  if (role === "user") node.textContent = content; else renderAssistant(node, content, sources);
  $("messages").append(node);
  $("messages").scrollTop = $("messages").scrollHeight;
  return node;
}
function emptyState() {
  const ideas = ["Summarise my documents", "List the key points as bullets", "Make 5 quiz questions from my notes"];
  $("messages").replaceChildren(el("div", { className: "empty" },
    el("h1", { textContent: "Chat with your own documents" }),
    el("p", { textContent: "Upload notes, PDFs or your resume, then ask questions. Every answer cites its sources." }),
    el("div", { className: "chips" }, ...ideas.map((q) => el("button", { textContent: q, onclick: () => { $("input").value = q; send(); } })))));
}

async function send() {
  const message = $("input").value.trim();
  if (!message || state.busy) return;
  state.busy = true;
  $("send").disabled = true;
  $("input").value = "";
  $("input").style.height = "auto";
  addMessage("user", message);
  const node = addMessage("assistant", "");
  let answer = "", sources = [], finished = false;
  const startedIn = state.chatId;
  try {
    const res = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, conversation_id: state.chatId, document_ids: [...state.selected] }),
    });
    if (res.status === 401) { showLogin(); return; }
    if (!res.ok) throw new Error("Request failed");
    const reader = res.body.getReader(), decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop();
      for (const raw of events) {
        const event = JSON.parse(raw.slice(6));
        if (event.type === "start" && state.chatId === startedIn) setChat(event.conversation_id);
        if (event.type === "sources") sources = event.sources;
        if (event.type === "token") answer += event.text;
        if (event.type === "error") { answer += `\n\n⚠️ ${event.message}`; finished = true; }
        if (event.type === "done") finished = true;
      }
      const box = $("messages");
      const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 120;
      renderAssistant(node, answer, sources);
      if (atBottom) box.scrollTop = box.scrollHeight;
    }
    if (!finished) throw new Error("Connection lost");
  } catch (err) {
    renderAssistant(node, `${answer}\n\n⚠️ ${err.message}`, sources);
  } finally {
    state.busy = false;
    $("send").disabled = false;
    loadChats();
  }
}

// ---------- chats ----------
function setChat(id) {
  state.chatId = id;
  $("export").hidden = !id;
  if (id) $("export").href = `/api/conversations/${id}/export`;
}
async function openChat(id) {
  if (state.busy) return toast("Wait for the current answer to finish.");
  const chat = await api(`/conversations/${id}`);
  setChat(id);
  $("messages").replaceChildren();
  chat.messages.forEach((m) => addMessage(m.role, m.content, m.sources));
  document.body.classList.remove("open");
  loadChats();
}
function newChat() {
  if (state.busy) return toast("Wait for the current answer to finish.");
  setChat(null);
  emptyState();
  document.body.classList.remove("open");
  loadChats();
}
async function loadChats() {
  const chats = await api("/conversations");
  $("chats").replaceChildren(...chats.map((c) => el("li", { className: c.id === state.chatId ? "active" : "" },
    el("button", { className: "item", textContent: c.title, onclick: () => openChat(c.id) }),
    el("button", { className: "del", textContent: "✕", title: "Delete chat", onclick: async () => {
      if (state.busy || !confirm("Delete this chat?")) return;
      await api(`/conversations/${c.id}`, { method: "DELETE" });
      if (c.id === state.chatId) newChat(); else loadChats();
    } }))));
  loadStats();
}

// ---------- documents ----------
function updateScope() {
  $("scope").textContent = state.selected.size ? `Searching ${state.selected.size} selected document(s)` : "Searching all documents";
}
async function loadDocs() {
  clearTimeout(state.poll);
  state.docs = await api("/documents");
  state.selected = new Set([...state.selected].filter((id) => state.docs.some((d) => d.id === id)));
  $("docs").replaceChildren(...state.docs.map((d) => {
    const info = d.status === "ready" ? `Ready · ${d.chunk_count} chunks` : d.status === "failed" ? d.error : `Indexing… ${d.progress}%`;
    const box = el("input", { type: "checkbox", checked: state.selected.has(d.id), disabled: d.status !== "ready", ariaLabel: `Search ${d.name}` });
    box.style.width = "auto";
    box.onchange = () => { box.checked ? state.selected.add(d.id) : state.selected.delete(d.id); updateScope(); };
    return el("li", {}, box,
      el("div", { className: "name", title: d.name }, d.name, el("span", { className: "meta " + d.status, textContent: info })),
      el("button", { className: "del", textContent: "✕", title: "Delete document", onclick: async () => {
        if (!confirm(`Delete ${d.name}?`)) return;
        await api(`/documents/${d.id}`, { method: "DELETE" });
        loadDocs();
      } }));
  }));
  updateScope();
  loadStats();
  if (state.docs.some((d) => d.status === "processing")) state.poll = setTimeout(loadDocs, 1500);
}
async function upload(files) {
  for (const file of files) {
    const form = new FormData();
    form.append("file", file);
    try { await api("/documents", { method: "POST", body: form }); toast(`Uploaded ${file.name}`); }
    catch (err) { toast(`${file.name}: ${err.message}`); }
  }
  loadDocs();
}
async function loadStats() {
  const s = await api("/stats");
  $("stats").textContent = `${s.documents} documents · ${s.chunks} chunks · ${s.conversations} chats`;
}

// ---------- start ----------
function showLogin() { $("app").hidden = true; $("login").hidden = false; }
async function start() {
  const s = await api("/session");
  if (!s.authenticated) return showLogin();
  $("login").hidden = true;
  $("app").hidden = false;
  $("logout").hidden = !s.password_required;
  $("limits").textContent = `PDF, DOCX, TXT, MD, CSV, code · max ${s.max_file_mb} MB`;
  const warnings = [];
  if (!s.api_key_set) warnings.push("GEMINI_API_KEY is not set, so uploads and chat will fail.");
  if (!s.persistent && !["localhost", "127.0.0.1"].includes(location.hostname))
    warnings.push("No DATABASE_URL: data is erased whenever the server restarts.");
  $("warning").textContent = warnings.join(" ");
  $("warning").hidden = !warnings.length;
  emptyState();
  await Promise.all([loadDocs(), loadChats()]);
}

$("loginForm").onsubmit = async (e) => {
  e.preventDefault();
  try { await post("/login", { password: $("password").value }); $("password").value = ""; $("loginError").textContent = ""; start(); }
  catch (err) { $("loginError").textContent = err.message; }
};
$("logout").onclick = async () => { await post("/logout", {}); location.reload(); };
$("newChat").onclick = newChat;
$("composer").onsubmit = (e) => { e.preventDefault(); send(); };
$("input").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } };
$("input").oninput = (e) => { e.target.style.height = "auto"; e.target.style.height = e.target.scrollHeight + 2 + "px"; };
$("file").onchange = (e) => { upload([...e.target.files]); e.target.value = ""; };
["dragover", "dragleave", "drop"].forEach((type) => $("drop").addEventListener(type, (e) => {
  e.preventDefault();
  $("drop").classList.toggle("over", type === "dragover");
  if (type === "drop") upload([...e.dataTransfer.files]);
}));
$("noteBtn").onclick = () => { $("noteDialog").returnValue = ""; $("noteDialog").showModal(); };
$("noteDialog").onclose = () => {
  if ($("noteDialog").returnValue !== "save" || !$("noteText").value.trim()) return;
  const title = ($("noteTitle").value.trim() || "note").replace(/[\\/]/g, "-");
  upload([new File([$("noteText").value], `${title}.txt`, { type: "text/plain" })]);
  $("noteTitle").value = $("noteText").value = "";
};
$("menu").onclick = () => document.body.classList.toggle("open");
$("scrim").onclick = () => document.body.classList.remove("open");
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch {}
}
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
let saved; try { saved = localStorage.getItem("theme"); } catch {}
setTheme(saved || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
start().catch((err) => toast(err.message));

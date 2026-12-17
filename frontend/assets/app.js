const chat = document.getElementById("chat");
const shell = document.getElementById("shell");
const form = document.getElementById("form");
const input = document.getElementById("input");
const send = document.getElementById("send");
const btnStop = document.getElementById("btnStop");
const btnNewChat = document.getElementById("btnNewChat");
const welcome = document.getElementById("welcome");
const chips = document.getElementById("chips");
const modeBadge = document.getElementById("modeBadge");
const welcomeBlurb = document.getElementById("welcomeBlurb");
const driverForm = document.getElementById("driverForm");
const errorBanner = document.getElementById("errorBanner");
const errorText = document.getElementById("errorText");
const btnRetry = document.getElementById("btnRetry");

const authGate = document.getElementById("authGate");
const authLoginBtn = document.getElementById("authLoginBtn");
const appLayout = document.getElementById("appLayout");
const topicsPanel = document.getElementById("topicsPanel");
const topicsScroll = document.getElementById("topicsScroll");
const topicsList = document.getElementById("topicsList");
const topicsEmpty = document.getElementById("topicsEmpty");
const topicsLoading = document.getElementById("topicsLoading");
const topicSearch = document.getElementById("topicSearch");
const panelUserName = document.getElementById("panelUserName");
const btnLogout = document.getElementById("btnLogout");
const btnMenu = document.getElementById("btnMenu");
const btnCloseDrawer = document.getElementById("btnCloseDrawer");
const drawerBackdrop = document.getElementById("drawerBackdrop");
const activeTopicTitle = document.getElementById("activeTopicTitle");
const chatLoadOlder = document.getElementById("chatLoadOlder");
const renameDialog = document.getElementById("renameDialog");
const renameForm = document.getElementById("renameForm");
const renameInput = document.getElementById("renameInput");
const renameCancel = document.getElementById("renameCancel");
const deleteDialog = document.getElementById("deleteDialog");
const deleteForm = document.getElementById("deleteForm");
const deleteCancel = document.getElementById("deleteCancel");
const deleteBlurb = document.getElementById("deleteBlurb");

/** @type {string | null} */
let conversationId = null;
let mode = "staff";
let abortController = null;
let lastPayload = null;
let stickToBottom = true;
let busy = false;
let cmsLoginUrl = "/auth/login";

/** @type {{ authenticated: boolean, owner_id?: string, owner_kind?: string, name?: string, roles?: string[], mode?: string, cms_login_url?: string } | null} */
let authMe = null;

/** Topic list state */
let topics = [];
let topicsCursor = null;
let topicsHasMore = false;
let topicsLoadingMore = false;
let topicsQuery = "";
let topicsSearchTimer = null;
let pendingRenameId = null;
let pendingDeleteId = null;

/** Message pagination */
let oldestSeq = null;
let messagesHasMore = false;
let loadingOlderMessages = false;
let messageLoadToken = 0;

const CLIENT_TIMEOUT_MS = 130_000;
const TOPICS_PAGE = 30;
const MESSAGES_PAGE = 40;
const GROUP_LABELS = {
  today: "Hôm nay",
  yesterday: "Hôm qua",
  week: "7 ngày trước",
  older: "Cũ hơn",
};
const GROUP_ORDER = ["today", "yesterday", "week", "older"];

const scrollRoot = shell || chat;

function syncComposerHeight() {
  const h = Math.ceil(form.getBoundingClientRect().height);
  document.documentElement.style.setProperty("--composer-h", `${h}px`);
}

if (typeof ResizeObserver !== "undefined") {
  new ResizeObserver(() => {
    syncComposerHeight();
    if (stickToBottom) scrollToBottom(false);
  }).observe(form);
}
syncComposerHeight();
window.addEventListener("resize", syncComposerHeight);

function friendlyError(fallback = "Đã xảy ra lỗi. Vui lòng thử lại.") {
  return fallback;
}

function nowTime() {
  const tz =
    Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Ho_Chi_Minh";
  return new Date().toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: tz,
  });
}

function formatMsgTime(iso) {
  if (!iso) return nowTime();
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return nowTime();
    const tz =
      Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Ho_Chi_Minh";
    return d.toLocaleTimeString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: tz,
    });
  } catch {
    return nowTime();
  }
}

function hideWelcome() {
  if (welcome) welcome.hidden = true;
}

function showWelcome() {
  if (welcome) welcome.hidden = false;
}

function setBusy(v) {
  busy = v;
  send.disabled = v;
  btnStop.hidden = !v;
}

function clearError() {
  errorBanner.hidden = true;
  errorText.textContent = "";
}

function showError(message) {
  errorText.textContent = message || friendlyError();
  errorBanner.hidden = false;
  errorBanner.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function isMobileDrawer() {
  return window.matchMedia("(max-width: 900px)").matches;
}

function openDrawer() {
  appLayout.classList.add("drawer-open");
  drawerBackdrop.hidden = false;
  btnMenu?.setAttribute("aria-expanded", "true");
}

function closeDrawer() {
  appLayout.classList.remove("drawer-open");
  drawerBackdrop.hidden = true;
  btnMenu?.setAttribute("aria-expanded", "false");
}

function enhanceAudioPlayers(root) {
  if (!root) return;
  const links = root.querySelectorAll("a[href]");
  links.forEach((a) => {
    const href = a.getAttribute("href") || "";
    if (!/\.mp3($|\?)/i.test(href)) return;
    if (a.closest(".audio-player")) return;
    const wrap = document.createElement("div");
    wrap.className = "audio-player";
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = href;
    audio.setAttribute("playsinline", "");
    a.parentNode?.insertBefore(wrap, a);
    wrap.appendChild(audio);
    wrap.appendChild(a);
  });
}

function renderMarkdown(text) {
  const raw = text || "";
  try {
    if (window.marked && window.DOMPurify) {
      const html = window.marked.parse(raw, { breaks: true, gfm: true });
      const clean = window.DOMPurify.sanitize(html, {
        USE_PROFILES: { html: true },
        ADD_TAGS: ["audio", "source"],
        ADD_ATTR: ["controls", "preload", "playsinline", "src"],
      });
      const holder = document.createElement("div");
      holder.innerHTML = clean;
      enhanceAudioPlayers(holder);
      return holder.innerHTML;
    }
  } catch {
    /* fall through */
  }
  const esc = raw
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
  return esc.replaceAll("\n", "<br>");
}

function scrollToBottom(smooth = true) {
  const el = scrollRoot;
  if (!el) return;
  const top = el.scrollHeight;
  if (smooth) el.scrollTo({ top, behavior: "smooth" });
  else el.scrollTop = top;
}

function scrollChatIfNeeded() {
  if (!stickToBottom) return;
  scrollToBottom(true);
}

scrollRoot.addEventListener("scroll", () => {
  const gap = scrollRoot.scrollHeight - scrollRoot.scrollTop - scrollRoot.clientHeight;
  stickToBottom = gap < 96;
  if (scrollRoot.scrollTop < 80) {
    void loadOlderMessages();
  }
});

function addUserBubble(text, { createdAt } = {}) {
  hideWelcome();
  const el = document.createElement("article");
  el.className = "msg user";
  el.innerHTML = `
    <div class="bubble">
      <div class="body"></div>
      <div class="meta"><time></time></div>
    </div>`;
  el.querySelector(".body").textContent = text;
  el.querySelector("time").textContent = formatMsgTime(createdAt);
  chat.appendChild(el);
  scrollChatIfNeeded();
  return el;
}

function addAssistantShell({ createdAt } = {}) {
  hideWelcome();
  const el = document.createElement("article");
  el.className = "msg assistant streaming";
  el.innerHTML = `
    <div class="avatar mark" aria-hidden="true">CG</div>
    <div class="bubble">
      <div class="step-live" data-testid="step-live">
        <span class="spinner" aria-hidden="true"></span>
        <span class="step-live-text">Đang hiểu câu hỏi…</span>
      </div>
      <button type="button" class="step-summary" hidden></button>
      <ol class="steps" hidden></ol>
      <div class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></div>
      <div class="md stream" aria-live="polite"></div>
      <div class="meta">
        <time class="ts"></time>
        <button type="button" class="btn-icon btn-copy" hidden>Sao chép</button>
      </div>
    </div>`;
  el.querySelector("time").textContent = formatMsgTime(createdAt);
  el._steps = [];
  chat.appendChild(el);
  scrollChatIfNeeded();
  return el;
}

function prependUserBubble(text, { createdAt } = {}) {
  const el = document.createElement("article");
  el.className = "msg user";
  el.innerHTML = `
    <div class="bubble">
      <div class="body"></div>
      <div class="meta"><time></time></div>
    </div>`;
  el.querySelector(".body").textContent = text;
  el.querySelector("time").textContent = formatMsgTime(createdAt);
  return el;
}

function prependAssistantMessage(text, { createdAt } = {}) {
  const el = document.createElement("article");
  el.className = "msg assistant";
  el.innerHTML = `
    <div class="avatar mark" aria-hidden="true">CG</div>
    <div class="bubble">
      <div class="md"></div>
      <div class="meta">
        <time class="ts"></time>
        <button type="button" class="btn-icon btn-copy" hidden>Sao chép</button>
      </div>
    </div>`;
  el.querySelector("time").textContent = formatMsgTime(createdAt);
  const md = el.querySelector(".md");
  md.dataset.raw = text || "";
  md.innerHTML = renderMarkdown(text || "");
  bindCopy(el, text || "");
  return el;
}

function addStep(msgShell, text) {
  if (!text) return;
  const steps = msgShell._steps || [];
  if (steps[steps.length - 1] === text) return;
  steps.push(text);
  msgShell._steps = steps;
  const live = msgShell.querySelector(".step-live-text");
  if (live) live.textContent = text;
  const ol = msgShell.querySelector(".steps");
  if (ol) {
    ol.innerHTML = "";
    for (const s of steps) {
      const li = document.createElement("li");
      li.textContent = s;
      ol.appendChild(li);
    }
  }
  scrollChatIfNeeded();
}

function bindCopy(msgShell, text) {
  const copy = msgShell.querySelector(".btn-copy");
  if (!copy) return;
  copy.hidden = !text;
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(text);
      copy.textContent = "Đã chép";
      setTimeout(() => { copy.textContent = "Sao chép"; }, 1200);
    } catch {
      copy.textContent = "Không chép được";
    }
  };
}

function setAssistantText(msgShell, text) {
  const md = msgShell.querySelector(".md");
  const dots = msgShell.querySelector(".typing-dots");
  if (dots) dots.hidden = true;
  md.innerHTML = renderMarkdown(text);
  md.dataset.raw = text;
  bindCopy(msgShell, text);
  scrollChatIfNeeded();
}

function appendToken(msgShell, token) {
  const md = msgShell.querySelector(".md");
  const dots = msgShell.querySelector(".typing-dots");
  if (dots) dots.hidden = true;
  const prev = md.dataset.raw || "";
  const next = prev + token;
  md.dataset.raw = next;
  if (!msgShell._raf) {
    msgShell._raf = requestAnimationFrame(() => {
      msgShell._raf = null;
      md.innerHTML = renderMarkdown(md.dataset.raw || "");
      scrollChatIfNeeded();
    });
  }
  bindCopy(msgShell, next);
}

function collapseSteps(msgShell) {
  const live = msgShell.querySelector(".step-live");
  const summary = msgShell.querySelector(".step-summary");
  const ol = msgShell.querySelector(".steps");
  const n = (msgShell._steps || []).length;
  if (live) live.hidden = true;
  if (!n || !summary || !ol) return;
  const last = msgShell._steps[msgShell._steps.length - 1] || "";
  const hint = last.includes("tra cứu") ? "Đã tra cứu" : "Đã xử lý";
  summary.textContent = `${hint} · ${n} bước`;
  summary.hidden = false;
  ol.hidden = true;
  summary.onclick = () => {
    const open = !ol.hidden;
    ol.hidden = open;
    summary.setAttribute("aria-expanded", String(!open));
  };
}

function finishShell(msgEl) {
  const dots = msgEl.querySelector(".typing-dots");
  if (dots) dots.remove();
  if (msgEl._raf) {
    cancelAnimationFrame(msgEl._raf);
    msgEl._raf = null;
  }
  const md = msgEl.querySelector(".md");
  if (md?.dataset.raw) {
    md.innerHTML = renderMarkdown(md.dataset.raw);
  }
  collapseSteps(msgEl);
  msgEl.classList.remove("streaming");
  syncComposerHeight();
  stickToBottom = true;
  requestAnimationFrame(() => {
    scrollToBottom(false);
    requestAnimationFrame(() => scrollToBottom(false));
  });
}

function autoGrow() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
}

function setActiveTopicTitle(title) {
  if (!activeTopicTitle) return;
  if (title) {
    activeTopicTitle.textContent = title;
    activeTopicTitle.hidden = false;
  } else {
    activeTopicTitle.textContent = "";
    activeTopicTitle.hidden = true;
  }
}

function highlightActiveTopic() {
  topicsList.querySelectorAll(".topic-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.id === conversationId);
  });
  const t = topics.find((x) => x.id === conversationId);
  setActiveTopicTitle(t?.title || "");
}

function groupKeyForItem(item) {
  if (item.group && GROUP_LABELS[item.group]) return item.group;
  try {
    const updated = new Date(item.updated_at || item.created_at);
    const now = new Date();
    const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const startYesterday = new Date(startToday);
    startYesterday.setDate(startYesterday.getDate() - 1);
    const startWeek = new Date(startToday);
    startWeek.setDate(startWeek.getDate() - 7);
    if (updated >= startToday) return "today";
    if (updated >= startYesterday) return "yesterday";
    if (updated >= startWeek) return "week";
  } catch {
    /* ignore */
  }
  return "older";
}

/** Defensive client-side Markdown → plain text for topic title/preview. */
function isTableSeparatorLine(line) {
  const s = String(line || "").trim();
  if (!s || !s.includes("|")) return false;
  const cells = s.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  return cells.length > 0 && cells.every((c) => /^:?-{3,}:?$/.test(c || ""));
}

function isTableRowLine(line) {
  const s = String(line || "").trim();
  if (!s.includes("|")) return false;
  if (isTableSeparatorLine(s)) return true;
  return s.startsWith("|") || s.endsWith("|") || (s.match(/\|/g) || []).length >= 2;
}

function tableCells(line) {
  return String(line || "")
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

function stripInlineMarkdown(fragment) {
  let raw = String(fragment || "");
  raw = raw.replace(/```[\s\S]*?```/g, " ");
  raw = raw.replace(/`([^`]+)`/g, "$1");
  raw = raw.replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1");
  raw = raw.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
  raw = raw.replace(/^#{1,6}\s+/gm, "");
  raw = raw.replace(/^>\s?/gm, "");
  raw = raw.replace(/^(\s*[-*_]\s*){3,}$/gm, " ");
  raw = raw.replace(/^[\s]*([-*+]|\d+\.)\s+/gm, "");
  for (let i = 0; i < 3; i += 1) {
    const next = raw
      .replace(/(\*\*\*|___|\*\*|__|\*|_)(.*?)\1/g, "$2")
      .replace(/~~(.*?)~~/g, "$1");
    if (next === raw) break;
    raw = next;
  }
  raw = raw.replace(/\*\*/g, "").replace(/__/g, "").replace(/`/g, "");
  raw = raw.replace(/(?<!\w)\*(?!\w)/g, "");
  raw = raw.replace(/#+/g, " ");
  raw = raw.replace(/\|/g, " ").replace(/-{3,}/g, " ");
  return raw;
}

function firstSentence(text) {
  const s = String(text || "").trim();
  if (!s) return "";
  const m = s.split(/(?<=[.!?…])\s+/);
  return (m[0] || s).trim();
}

function stripMarkdownPlain(text, maxChars) {
  const lines = String(text || "").split(/\r?\n/);
  const pre = [];
  const dataRows = [];
  const post = [];
  let seenSep = false;
  let header = null;
  let inTable = false;

  for (const ln of lines) {
    if (isTableSeparatorLine(ln)) {
      seenSep = true;
      inTable = true;
      continue;
    }
    if (isTableRowLine(ln)) {
      const cells = tableCells(ln);
      if (!seenSep && header == null) {
        header = cells;
        inTable = true;
        continue;
      }
      if (header != null && !dataRows.length && cells.join("\0") === header.join("\0")) {
        continue;
      }
      dataRows.push(cells);
      inTable = true;
      continue;
    }
    if (inTable && (seenSep || dataRows.length || header != null)) {
      inTable = false;
    }
    if (!seenSep && header == null && !dataRows.length) pre.push(ln);
    else post.push(ln);
  }

  let raw = "";
  const lead = stripInlineMarkdown(pre.join("\n")).replace(/\s+/g, " ").trim().replace(/^[\s\-•]+/, "").replace(/[\s\-•]+$/, "");
  if (lead) {
    raw = firstSentence(lead);
  } else if (dataRows.length) {
    const vals = dataRows[0].filter((c) => c && c !== "-");
    const joined = stripInlineMarkdown(vals.join(", ")).replace(/\s+/g, " ").trim();
    raw = joined ? `Bảng: ${joined}` : "Bảng";
  } else {
    raw = stripInlineMarkdown(post.join("\n") || String(text || ""))
      .replace(/\s+/g, " ")
      .trim()
      .replace(/^[\s\-•]+/, "")
      .replace(/[\s\-•]+$/, "");
  }

  if (typeof maxChars === "number" && raw.length > maxChars) {
    raw = `${raw.slice(0, maxChars - 1).replace(/[ ,.;:]+$/, "")}…`;
  }
  return raw;
}

function closeAllTopicMenus(except) {
  topicsList.querySelectorAll(".topic-menu-wrap.open").forEach((el) => {
    if (except && el === except) return;
    el.classList.remove("open");
    const btn = el.querySelector(".topic-more");
    const menu = el.querySelector(".topic-menu");
    if (btn) btn.setAttribute("aria-expanded", "false");
    if (menu) menu.hidden = true;
  });
}

function renderTopicsList() {
  topicsList.innerHTML = "";
  if (!topics.length) {
    topicsEmpty.hidden = false;
    return;
  }
  topicsEmpty.hidden = true;

  const buckets = { today: [], yesterday: [], week: [], older: [] };
  for (const item of topics) {
    if ((item.message_count || 0) <= 0 && !(item.last_message_preview || "").trim()) continue;
    const g = groupKeyForItem(item);
    (buckets[g] || buckets.older).push(item);
  }

  for (const g of GROUP_ORDER) {
    const items = buckets[g];
    if (!items.length) continue;
    const groupEl = document.createElement("div");
    groupEl.className = "topics-group";
    groupEl.setAttribute("role", "group");
    groupEl.setAttribute("aria-label", GROUP_LABELS[g]);

    const label = document.createElement("p");
    label.className = "topics-group-label";
    label.textContent = GROUP_LABELS[g];
    groupEl.appendChild(label);

    for (const item of items) {
      const row = document.createElement("div");
      row.className = "topic-item";
      row.dataset.id = item.id;
      row.setAttribute("role", "listitem");
      row.setAttribute("aria-current", item.id === conversationId ? "true" : "false");
      if (item.id === conversationId) row.classList.add("active");

      const plainTitle = stripMarkdownPlain(item.title || "Hội thoại mới", 80) || "Hội thoại mới";
      const plainPreview = stripMarkdownPlain(item.last_message_preview || "", 120);

      const main = document.createElement("div");
      main.className = "topic-item-main";
      const title = document.createElement("p");
      title.className = "topic-title";
      title.textContent = plainTitle;
      title.title = plainTitle;
      const preview = document.createElement("p");
      preview.className = "topic-preview";
      preview.textContent = plainPreview;
      if (plainPreview) preview.title = plainPreview;
      main.appendChild(title);
      if (plainPreview) main.appendChild(preview);

      const menuWrap = document.createElement("div");
      menuWrap.className = "topic-menu-wrap";
      const moreBtn = document.createElement("button");
      moreBtn.type = "button";
      moreBtn.className = "topic-more";
      moreBtn.setAttribute("aria-label", "Thêm thao tác hội thoại");
      moreBtn.setAttribute("aria-haspopup", "menu");
      moreBtn.setAttribute("aria-expanded", "false");
      moreBtn.title = "Thêm";
      moreBtn.textContent = "⋯";
      const menu = document.createElement("div");
      menu.className = "topic-menu";
      menu.setAttribute("role", "menu");
      menu.hidden = true;

      const renameItem = document.createElement("button");
      renameItem.type = "button";
      renameItem.className = "topic-menu-item";
      renameItem.setAttribute("role", "menuitem");
      renameItem.textContent = "Đổi tên";
      renameItem.addEventListener("click", (e) => {
        e.stopPropagation();
        closeAllTopicMenus();
        openRenameDialog(item);
      });
      const delItem = document.createElement("button");
      delItem.type = "button";
      delItem.className = "topic-menu-item danger";
      delItem.setAttribute("role", "menuitem");
      delItem.textContent = "Xóa";
      delItem.addEventListener("click", (e) => {
        e.stopPropagation();
        closeAllTopicMenus();
        openDeleteDialog(item);
      });
      menu.appendChild(renameItem);
      menu.appendChild(delItem);

      moreBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const willOpen = !menuWrap.classList.contains("open");
        closeAllTopicMenus(willOpen ? menuWrap : null);
        menuWrap.classList.toggle("open", willOpen);
        menu.hidden = !willOpen;
        moreBtn.setAttribute("aria-expanded", String(willOpen));
        if (willOpen) renameItem.focus();
      });
      moreBtn.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          e.stopPropagation();
          closeAllTopicMenus(menuWrap);
          menuWrap.classList.add("open");
          menu.hidden = false;
          moreBtn.setAttribute("aria-expanded", "true");
          renameItem.focus();
        }
      });
      menu.addEventListener("keydown", (e) => {
        const items = [renameItem, delItem];
        const idx = items.indexOf(document.activeElement);
        if (e.key === "Escape") {
          e.preventDefault();
          closeAllTopicMenus();
          menu.hidden = true;
          moreBtn.focus();
        } else if (e.key === "ArrowDown") {
          e.preventDefault();
          items[(Math.max(idx, 0) + 1) % items.length].focus();
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          items[(Math.max(idx, 0) - 1 + items.length) % items.length].focus();
        }
      });

      menuWrap.appendChild(moreBtn);
      menuWrap.appendChild(menu);

      row.tabIndex = 0;
      row.addEventListener("click", (e) => {
        if (e.target.closest(".topic-menu-wrap")) return;
        closeAllTopicMenus();
        void selectConversation(item.id);
        if (isMobileDrawer()) closeDrawer();
      });
      row.addEventListener("keydown", (e) => {
        if (e.target.closest(".topic-menu-wrap")) return;
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          void selectConversation(item.id);
          if (isMobileDrawer()) closeDrawer();
        }
      });

      row.appendChild(main);
      row.appendChild(menuWrap);
      groupEl.appendChild(row);
    }
    topicsList.appendChild(groupEl);
  }
}

document.addEventListener("click", () => {
  closeAllTopicMenus();
});

async function fetchJson(url, options = {}) {
  const res = await fetch(url, {
    credentials: "same-origin",
    ...options,
    headers: {
      accept: "application/json",
      ...(options.body ? { "content-type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  return { res, data };
}

async function loadTopics({ reset = false, q } = {}) {
  if (topicsLoadingMore && !reset) return;
  if (reset) {
    topicsCursor = null;
    topicsHasMore = false;
    topics = [];
  } else if (!topicsHasMore && topics.length) {
    return;
  }

  topicsLoadingMore = true;
  topicsLoading.hidden = false;
  try {
    const params = new URLSearchParams();
    params.set("mode", mode);
    params.set("limit", String(TOPICS_PAGE));
    const query = q !== undefined ? q : topicsQuery;
    if (query) params.set("q", query);
    if (topicsCursor) params.set("cursor", topicsCursor);

    const { res, data } = await fetchJson(`/api/conversations?${params}`);
    if (!res.ok) {
      if (reset) {
        topicsEmpty.hidden = false;
        topicsEmpty.textContent = "Không tải được danh sách hội thoại.";
      }
      return;
    }
    const items = Array.isArray(data?.items) ? data.items : [];
    if (reset) topics = items;
    else {
      const seen = new Set(topics.map((t) => t.id));
      for (const it of items) {
        if (!seen.has(it.id)) topics.push(it);
      }
    }
    topicsCursor = data?.next_cursor || null;
    topicsHasMore = Boolean(topicsCursor);
    renderTopicsList();
    highlightActiveTopic();
  } catch {
    if (reset) {
      topicsEmpty.hidden = false;
      topicsEmpty.textContent = "Không tải được danh sách hội thoại.";
    }
  } finally {
    topicsLoadingMore = false;
    topicsLoading.hidden = true;
  }
}

function clearChatView() {
  chat.innerHTML = "";
  oldestSeq = null;
  messagesHasMore = false;
  chatLoadOlder.hidden = true;
  clearError();
}

function renderStoredMessage(m, { prepend = false } = {}) {
  const role = m.role;
  const text = m.text || "";
  const createdAt = m.created_at;
  if (role === "user") {
    if (prepend) return prependUserBubble(text, { createdAt });
    return addUserBubble(text, { createdAt });
  }
  if (role === "assistant") {
    if (prepend) return prependAssistantMessage(text, { createdAt });
    const msgShell = addAssistantShell({ createdAt });
    setAssistantText(msgShell, text);
    finishShell(msgShell);
    return msgShell;
  }
  return null;
}

async function loadConversationMessages(id, { appendOlder = false } = {}) {
  if (!id) return;
  const token = ++messageLoadToken;
  const params = new URLSearchParams();
  params.set("limit", String(MESSAGES_PAGE));
  if (appendOlder && oldestSeq != null) {
    params.set("before_seq", String(oldestSeq));
  }

  if (appendOlder) {
    loadingOlderMessages = true;
    chatLoadOlder.hidden = false;
  }

  try {
    const { res, data } = await fetchJson(
      `/api/conversations/${encodeURIComponent(id)}/messages?${params}`
    );
    if (token !== messageLoadToken) return;
    if (!res.ok) {
      if (!appendOlder) {
        showError("Không tải được lịch sử hội thoại. Vui lòng thử lại.");
      }
      return;
    }

    const msgs = Array.isArray(data?.messages) ? data.messages : [];
    messagesHasMore = Boolean(data?.has_more);

    if (!appendOlder) {
      clearChatView();
      if (!msgs.length) {
        showWelcome();
        oldestSeq = null;
        return;
      }
      hideWelcome();
      stickToBottom = true;
      for (const m of msgs) {
        renderStoredMessage(m);
        if (typeof m.seq === "number") {
          oldestSeq = oldestSeq == null ? m.seq : Math.min(oldestSeq, m.seq);
        }
      }
      requestAnimationFrame(() => scrollToBottom(false));
    } else if (msgs.length) {
      const prevHeight = scrollRoot.scrollHeight;
      const frag = document.createDocumentFragment();
      for (const m of msgs) {
        const el = renderStoredMessage(m, { prepend: true });
        if (el) frag.appendChild(el);
        if (typeof m.seq === "number") {
          oldestSeq = oldestSeq == null ? m.seq : Math.min(oldestSeq, m.seq);
        }
      }
      chat.insertBefore(frag, chat.firstChild);
      scrollRoot.scrollTop = scrollRoot.scrollHeight - prevHeight;
    }
  } catch {
    if (!appendOlder && token === messageLoadToken) {
      showError("Không tải được lịch sử hội thoại. Vui lòng thử lại.");
    }
  } finally {
    if (appendOlder) {
      loadingOlderMessages = false;
      chatLoadOlder.hidden = true;
    }
  }
}

async function loadOlderMessages() {
  if (!conversationId || !messagesHasMore || loadingOlderMessages || busy) return;
  if (oldestSeq == null) return;
  await loadConversationMessages(conversationId, { appendOlder: true });
}

async function selectConversation(id) {
  if (!id || id === conversationId) {
    highlightActiveTopic();
    return;
  }
  abortController?.abort();
  conversationId = id;
  highlightActiveTopic();
  stickToBottom = true;
  await loadConversationMessages(id);
  input.focus();
}

async function createConversation() {
  const { res, data } = await fetchJson("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ mode }),
  });
  if (!res.ok || !data?.id) {
    throw new Error("create");
  }
  return data;
}

async function ensureConversation() {
  if (conversationId) return conversationId;
  // Lazy create on first message — không đưa topic rỗng vào list trước khi có tin
  const created = await createConversation();
  conversationId = created.id;
  setActiveTopicTitle("");
  highlightActiveTopic();
  return conversationId;
}

async function startNewChat() {
  abortController?.abort();
  clearError();
  // Chỉ reset UI — tạo topic khi gửi tin đầu tiên (tránh list đầy "Hội thoại mới" rỗng)
  conversationId = null;
  clearChatView();
  showWelcome();
  stickToBottom = true;
  setActiveTopicTitle("");
  highlightActiveTopic();
  if (isMobileDrawer()) closeDrawer();
  input.focus();
}

function openRenameDialog(item) {
  pendingRenameId = item.id;
  renameInput.value = item.title || "";
  if (typeof renameDialog.showModal === "function") renameDialog.showModal();
  else {
    const next = window.prompt("Đổi tên hội thoại", item.title || "");
    if (next != null && next.trim()) void renameConversation(item.id, next.trim());
  }
  renameInput.focus();
  renameInput.select();
}

function openDeleteDialog(item) {
  pendingDeleteId = item.id;
  deleteBlurb.textContent = `Bạn sắp xóa “${item.title || "Hội thoại"}”. Hội thoại sẽ bị ẩn khỏi danh sách.`;
  if (typeof deleteDialog.showModal === "function") deleteDialog.showModal();
  else if (window.confirm(`Xóa hội thoại “${item.title || ""}”?`)) {
    void deleteConversation(item.id);
  }
}

async function renameConversation(id, title) {
  const { res, data } = await fetchJson(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
  if (!res.ok) {
    showError("Không đổi được tên hội thoại. Vui lòng thử lại.");
    return;
  }
  const newTitle = data?.title || title;
  topics = topics.map((t) => (t.id === id ? { ...t, title: newTitle } : t));
  renderTopicsList();
  highlightActiveTopic();
}

async function deleteConversation(id) {
  const { res } = await fetchJson(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  if (!res.ok && res.status !== 204) {
    showError("Không xóa được hội thoại. Vui lòng thử lại.");
    return;
  }
  topics = topics.filter((t) => t.id !== id);
  renderTopicsList();
  if (conversationId === id) {
    conversationId = null;
    clearChatView();
    showWelcome();
    setActiveTopicTitle("");
    if (topics.length) {
      await selectConversation(topics[0].id);
    } else {
      await startNewChat();
    }
  } else {
    highlightActiveTopic();
  }
}

async function loadMode() {
  try {
    const res = await fetch("/api/mode", { credentials: "same-origin" });
    if (!res.ok) throw new Error("mode");
    const data = await res.json();
    mode = data.chat_mode || "staff";
    if (data.cms_login_url) cmsLoginUrl = data.cms_login_url;
    modeBadge.textContent = mode === "driver" ? "Tài xế" : "Nhân viên";
    modeBadge.classList.toggle("driver", mode === "driver");
    welcomeBlurb.textContent =
      mode === "driver"
        ? "Nhập biển số hoặc 4 số cuối SĐT (chỉ cần một) để xem xe của bạn."
        : "Hỏi về biển số, board máng, thống kê ngày — chỉ đọc dữ liệu CMS.";
    chips.innerHTML = "";
    for (const p of data.suggested_prompts || []) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.role = "listitem";
      b.textContent = p;
      b.onclick = () => {
        if (mode === "driver" && p.includes("xe của bạn")) {
          driverForm.hidden = false;
          document.getElementById("driverPlate")?.focus();
          return;
        }
        input.value = p;
        autoGrow();
        form.requestSubmit();
      };
      chips.appendChild(b);
    }
    driverForm.hidden = mode !== "driver";
  } catch {
    modeBadge.textContent = "Không rõ mode";
  }
}

async function loadAuth() {
  try {
    const { res, data } = await fetchJson("/auth/me");
    if (!res.ok || !data) {
      authMe = { authenticated: false, mode };
      return authMe;
    }
    authMe = data;
    if (data.cms_login_url) cmsLoginUrl = data.cms_login_url;
    if (data.mode === "staff" || data.mode === "driver") mode = data.mode;
    return authMe;
  } catch {
    authMe = { authenticated: false, mode };
    return authMe;
  }
}

function showAuthGate() {
  authGate.hidden = false;
  appLayout.hidden = true;
  authLoginBtn.href = cmsLoginUrl || "/auth/login";
}

function showAppShell() {
  authGate.hidden = true;
  appLayout.hidden = false;
  const name = (authMe?.name || "").trim();
  if (authMe?.authenticated && name) {
    panelUserName.textContent = name;
    btnLogout.hidden = false;
  } else if (mode === "driver") {
    panelUserName.textContent = "Tài xế";
    btnLogout.hidden = true;
  } else {
    panelUserName.textContent = "Hội thoại";
    btnLogout.hidden = !authMe?.authenticated;
  }
}

async function logout() {
  try {
    await fetchJson("/auth/logout", { method: "POST" });
  } catch {
    /* ignore */
  }
  conversationId = null;
  topics = [];
  if (mode === "staff") {
    showAuthGate();
  } else {
    location.reload();
  }
}

function bumpTopicAfterSend(preview) {
  if (!conversationId) return;
  const now = new Date().toISOString();
  const idx = topics.findIndex((t) => t.id === conversationId);
  if (idx >= 0) {
    const cur = topics[idx];
    const plainPrev = stripMarkdownPlain(preview || cur.last_message_preview || "", 120);
    const next = {
      ...cur,
      updated_at: now,
      group: "today",
      last_message_preview: plainPrev || cur.last_message_preview,
      message_count: (cur.message_count || 0) + 1,
    };
    if ((!cur.title || cur.title === "Hội thoại mới") && plainPrev) {
      next.title = stripMarkdownPlain(plainPrev, 60) || "Hội thoại mới";
    }
    topics.splice(idx, 1);
    topics.unshift(next);
  }
  renderTopicsList();
  highlightActiveTopic();
}

async function streamChat(text, extra = {}) {
  clearError();
  stickToBottom = true;

  try {
    await ensureConversation();
  } catch {
    showError("Không tạo được hội thoại. Vui lòng thử lại.");
    return;
  }

  const msgShell = addAssistantShell();
  abortController = new AbortController();
  const timer = setTimeout(() => abortController.abort(), CLIENT_TIMEOUT_MS);
  lastPayload = { message: text, ...extra };

  const body = {
    message: text,
    conversation_id: conversationId,
    thread_id: conversationId,
    auto_approve: false,
    actor: "user",
    ...extra,
  };

  bumpTopicAfterSend(text);

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      credentials: "same-origin",
      headers: { "content-type": "application/json", accept: "text/event-stream" },
      body: JSON.stringify(body),
      signal: abortController.signal,
    });

    if (!res.ok) {
      let msg = "Không kết nối được máy chủ. Vui lòng thử lại.";
      try {
        const data = await res.json();
        if (data.message && typeof data.message === "string") msg = data.message;
      } catch { /* ignore */ }
      msgShell.remove();
      showError(msg);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let gotAnswer = false;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";
      for (const part of parts) {
        const line = part
          .split("\n")
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).trim())
          .join("");
        if (!line) continue;
        let ev;
        try {
          ev = JSON.parse(line);
        } catch {
          continue;
        }
        if (ev.type === "stream_reset") {
          const md = msgShell.querySelector(".md");
          if (md) {
            md.dataset.raw = "";
            md.innerHTML = "";
          }
          gotAnswer = false;
        } else if (ev.type === "step" && ev.message) {
          addStep(msgShell, ev.message);
        } else if (ev.type === "token" && ev.content) {
          gotAnswer = true;
          appendToken(msgShell, ev.content);
        } else if (ev.type === "message" && ev.text) {
          gotAnswer = true;
          setAssistantText(msgShell, ev.text);
        } else if (ev.type === "error") {
          // Server already sent stream_reset + one friendly message when busy
          finishShell(msgShell);
          const hasText = Boolean(msgShell.querySelector(".md")?.dataset?.raw);
          if (!hasText) msgShell.remove();
          showError(ev.message || "Mô hình AI đang lỗi/quá tải, vui lòng thử lại.");
          // Refresh list so persisted user+busy turn shows with real title
          void loadTopics({ reset: true });
          return;
        } else if (ev.type === "done") {
          if (typeof ev.text === "string" && ev.text.length) {
            gotAnswer = true;
            setAssistantText(msgShell, ev.text);
          }
          finishShell(msgShell);
          if (!gotAnswer) {
            const md = msgShell.querySelector(".md");
            if (!md?.dataset.raw) msgShell.remove();
          }
          const preview =
            msgShell.querySelector(".md")?.dataset?.raw || text;
          bumpTopicAfterSend(
            typeof preview === "string" ? preview.slice(0, 80) : text
          );
          void loadTopics({ reset: true });
        }
      }
    }
    if (msgShell.isConnected && msgShell.classList.contains("streaming")) {
      finishShell(msgShell);
    }
  } catch (err) {
    if (msgShell.isConnected) {
      finishShell(msgShell);
      if (!msgShell.querySelector(".md")?.dataset.raw) msgShell.remove();
    } else {
      msgShell.remove();
    }
    if (err?.name === "AbortError") {
      showError("Đã dừng hoặc quá thời gian chờ. Bạn có thể thử lại.");
    } else {
      showError("Lỗi mạng. Vui lòng thử lại.");
    }
  } finally {
    clearTimeout(timer);
    abortController = null;
  }
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;
  addUserBubble(text);
  input.value = "";
  autoGrow();
  setBusy(true);
  try {
    await streamChat(text);
  } finally {
    setBusy(false);
    input.focus();
  }
});

driverForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (busy) return;
  const plate = document.getElementById("driverPlate").value.trim();
  const phoneLast4 = document.getElementById("driverPhone").value.trim();
  if (!plate && !phoneLast4) {
    showError("Nhập biển số hoặc 4 số cuối SĐT (chỉ cần một).");
    return;
  }
  if (phoneLast4 && !/^\d{4}$/.test(phoneLast4)) {
    showError("4 số cuối SĐT phải đúng 4 chữ số.");
    return;
  }
  const label = [plate || null, phoneLast4 ? `đuôi ${phoneLast4}` : null]
    .filter(Boolean)
    .join(" · ");
  const text = plate
    ? `Cho tôi thông tin xe ${plate}`
    : "Cho tôi thông tin xe theo 4 số cuối SĐT đã nhập.";
  addUserBubble(label);
  setBusy(true);
  try {
    const extra = {};
    if (plate) extra.plate = plate;
    if (phoneLast4) extra.phoneLast4 = phoneLast4;
    await streamChat(text, extra);
  } finally {
    setBusy(false);
  }
});

btnStop.addEventListener("click", () => {
  abortController?.abort();
});

btnRetry.addEventListener("click", async () => {
  if (!lastPayload || busy) return;
  clearError();
  const text = lastPayload.message;
  addUserBubble(text);
  setBusy(true);
  try {
    const { message, ...extra } = lastPayload;
    await streamChat(message, extra);
  } finally {
    setBusy(false);
  }
});

btnNewChat.addEventListener("click", () => {
  void startNewChat();
});

btnMenu?.addEventListener("click", () => openDrawer());
btnCloseDrawer?.addEventListener("click", () => closeDrawer());
drawerBackdrop?.addEventListener("click", () => closeDrawer());

btnLogout?.addEventListener("click", () => {
  void logout();
});

topicSearch?.addEventListener("input", () => {
  clearTimeout(topicsSearchTimer);
  topicsSearchTimer = setTimeout(() => {
    topicsQuery = topicSearch.value.trim();
    void loadTopics({ reset: true, q: topicsQuery });
  }, 250);
});

topicsScroll?.addEventListener("scroll", () => {
  const el = topicsScroll;
  const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
  if (gap < 120) void loadTopics({ reset: false });
});

renameCancel?.addEventListener("click", () => {
  renameDialog.close();
  pendingRenameId = null;
});

renameForm?.addEventListener("submit", (e) => {
  e.preventDefault();
  const title = renameInput.value.trim();
  const id = pendingRenameId;
  renameDialog.close();
  pendingRenameId = null;
  if (id && title) void renameConversation(id, title);
});

deleteCancel?.addEventListener("click", () => {
  deleteDialog.close();
  pendingDeleteId = null;
});

deleteForm?.addEventListener("submit", (e) => {
  e.preventDefault();
  const id = pendingDeleteId;
  deleteDialog.close();
  pendingDeleteId = null;
  if (id) void deleteConversation(id);
});

input.addEventListener("input", autoGrow);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    form.requestSubmit();
  }
});

window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && isMobileDrawer()) closeDrawer();
});

async function boot() {
  await loadMode();
  const me = await loadAuth();

  const staffNeedsLogin =
    mode === "staff" && me && me.authenticated === false;

  if (staffNeedsLogin) {
    if (me.cms_login_url) cmsLoginUrl = me.cms_login_url;
    showAuthGate();
    return;
  }

  showAppShell();
  await loadTopics({ reset: true });
  if (!topics.length) {
    await startNewChat();
  } else {
    await selectConversation(topics[0].id);
  }
  input.focus();
}

await boot();

export {
  renderMarkdown,
  streamChat,
  showError,
  loadMode,
};

/* Museum Tour Guide Web App — Client Controller */
const state = {
  floor: "all",
  floorLabel: "Tất cả khu vực",
  view: "chat",
  history: [],
  pendingImageFile: null,
  pendingImageUrl: null,
  isSending: false,
  stats: null,
  currentExhibitDetail: null,
  speakingBtn: null,
};

// DOM refs
const el = {
  sidebar: document.getElementById("sidebar"),
  sidebarBackdrop: document.getElementById("sidebarBackdrop"),
  menuToggleBtn: document.getElementById("menuToggleBtn"),
  newChatBtn: document.getElementById("newChatBtn"),
  tabChatBtn: document.getElementById("tabChatBtn"),
  tabCatalogBtn: document.getElementById("tabCatalogBtn"),
  floorList: document.getElementById("floorList"),
  languageSelect: document.getElementById("languageSelect"),
  webSearchToggle: document.getElementById("webSearchToggle"),
  openSettingsBtn: document.getElementById("openSettingsBtn"),
  topbarSettingsBtn: document.getElementById("topbarSettingsBtn"),
  themeToggleBtn: document.getElementById("themeToggleBtn"),
  apiStatusDot: document.getElementById("apiStatusDot"),
  apiStatusText: document.getElementById("apiStatusText"),
  apiBanner: document.getElementById("apiBanner"),
  bannerConfigBtn: document.getElementById("bannerConfigBtn"),
  topbarTitle: document.getElementById("topbarTitle"),
  topbarSub: document.getElementById("topbarSub"),
  chatView: document.getElementById("chatView"),
  catalogView: document.getElementById("catalogView"),
  chatScroll: document.getElementById("chatScroll"),
  welcomeScreen: document.getElementById("welcomeScreen"),
  messagesList: document.getElementById("messagesList"),
  chatForm: document.getElementById("chatForm"),
  messageInput: document.getElementById("messageInput"),
  sendBtn: document.getElementById("sendBtn"),
  uploadImgBtn: document.getElementById("uploadImgBtn"),
  cameraImgBtn: document.getElementById("cameraImgBtn"),
  imageInput: document.getElementById("imageInput"),
  cameraInput: document.getElementById("cameraInput"),
  imagePreviewBar: document.getElementById("imagePreviewBar"),
  imagePreviewThumb: document.getElementById("imagePreviewThumb"),
  imagePreviewName: document.getElementById("imagePreviewName"),
  removeImageBtn: document.getElementById("removeImageBtn"),
  catalogSearchInput: document.getElementById("catalogSearchInput"),
  catalogCountLabel: document.getElementById("catalogCountLabel"),
  catalogGrid: document.getElementById("catalogGrid"),
  settingsModal: document.getElementById("settingsModal"),
  closeSettingsBtn: document.getElementById("closeSettingsBtn"),
  cancelSettingsBtn: document.getElementById("cancelSettingsBtn"),
  saveSettingsBtn: document.getElementById("saveSettingsBtn"),
  apiKeyInput: document.getElementById("apiKeyInput"),
  modelInput: document.getElementById("modelInput"),
  settingsMsg: document.getElementById("settingsMsg"),
  exhibitModal: document.getElementById("exhibitModal"),
  closeExModalBtn: document.getElementById("closeExModalBtn"),
  closeExModalBtn2: document.getElementById("closeExModalBtn2"),
  exModalFloor: document.getElementById("exModalFloor"),
  exModalTitle: document.getElementById("exModalTitle"),
  exModalImgWrap: document.getElementById("exModalImgWrap"),
  exModalImg: document.getElementById("exModalImg"),
  exModalContent: document.getElementById("exModalContent"),
  askAboutExBtn: document.getElementById("askAboutExBtn"),
};

// Lightweight safe Markdown renderer
function renderMarkdown(md) {
  const esc = (s) =>
    s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  const lines = (md || "").replace(/\r\n/g, "\n").split("\n");
  let html = "";
  let inUl = false;
  let inOl = false;

  const formatInline = (text) =>
    esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(
        /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
        '<a href="$2" target="_blank" rel="noopener">$1</a>'
      );

  const closeLists = () => {
    if (inUl) { html += "</ul>"; inUl = false; }
    if (inOl) { html += "</ol>"; inOl = false; }
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      closeLists();
      continue;
    }
    if (line.startsWith("### ")) {
      closeLists();
      html += `<h4>${formatInline(line.slice(4))}</h4>`;
    } else if (line.startsWith("## ") || line.startsWith("# ")) {
      closeLists();
      html += `<h3>${formatInline(line.replace(/^#+\s+/, ""))}</h3>`;
    } else if (line.startsWith("> ")) {
      closeLists();
      html += `<blockquote>${formatInline(line.slice(2))}</blockquote>`;
    } else if (/^[-*•]\s+/.test(line)) {
      if (inOl) { html += "</ol>"; inOl = false; }
      if (!inUl) { html += "<ul>"; inUl = true; }
      html += `<li>${formatInline(line.replace(/^[-*•]\s+/, ""))}</li>`;
    } else if (/^\d+\.\s+/.test(line)) {
      if (inUl) { html += "</ul>"; inUl = false; }
      if (!inOl) { html += "<ol>"; inOl = true; }
      html += `<li>${formatInline(line.replace(/^\d+\.\s+/, ""))}</li>`;
    } else {
      closeLists();
      html += `<p>${formatInline(line)}</p>`;
    }
  }
  closeLists();
  return html || `<p>${esc(md || "")}</p>`;
}

// Health & initialization
async function loadHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    state.stats = data.stats;
    state.publicMode = Boolean(data.public_mode);
    updateApiStatus(data.has_api_key, data.model, state.publicMode);
    renderFloors(data.stats);
    updateTopbarSub();
  } catch (err) {
    console.error("Health check failed:", err);
  }
}

function updateApiStatus(hasKey, model, isPublic = false) {
  if (isPublic) {
    // Public 24/7 mode: hide API Key settings controls so visitors cannot alter server secrets
    el.openSettingsBtn.parentElement.classList.add("hidden");
    el.topbarSettingsBtn.classList.add("hidden");
    el.apiBanner.classList.add("hidden");
    return;
  }
  if (hasKey) {
    el.apiStatusDot.className = "status-dot status-ok";
    el.apiStatusText.textContent = `Gemini sẵn sàng (${model})`;
    el.apiBanner.classList.add("hidden");
  } else {
    el.apiStatusDot.className = "status-dot status-warn";
    el.apiStatusText.textContent = "Chưa nhập Gemini API Key";
    el.apiBanner.classList.remove("hidden");
  }
  if (model && [...el.modelInput.options].some((o) => o.value === model)) {
    el.modelInput.value = model;
  }
}

function renderFloors(stats) {
  const total = stats.total_exhibits;
  el.floorList.innerHTML = "";

  const allBtn = document.createElement("button");
  allBtn.type = "button";
  allBtn.className = `floor-btn ${state.floor === "all" ? "active" : ""}`;
  allBtn.dataset.floor = "all";
  allBtn.innerHTML = `<span>Tất cả khu vực</span><span class="badge">${total}</span>`;
  allBtn.onclick = () => selectFloor("all", "Tất cả khu vực");
  el.floorList.appendChild(allBtn);

  for (const fl of stats.floors) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `floor-btn ${state.floor === fl.code ? "active" : ""}`;
    btn.dataset.floor = fl.code;
    btn.title = fl.theme_vi;
    btn.innerHTML = `<span>${fl.label_vi}</span><span class="badge">${fl.count}</span>`;
    btn.onclick = () => selectFloor(fl.code, fl.label_vi);
    el.floorList.appendChild(btn);
  }
}

function selectFloor(code, label) {
  state.floor = code;
  state.floorLabel = label;
  document.querySelectorAll(".floor-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.floor === code);
  });
  updateTopbarSub();
  closeMobileSidebar();
  if (state.view === "catalog") {
    loadCatalog();
  }
}

function updateTopbarSub() {
  const total = state.stats ? state.stats.total_exhibits : 166;
  const imgs = state.stats ? state.stats.total_images : 167;
  el.topbarSub.textContent = `${state.floorLabel} · ${total} tư liệu · ${imgs} ảnh`;
}

// View switching
function switchView(view) {
  state.view = view;
  el.tabChatBtn.classList.toggle("active", view === "chat");
  el.tabCatalogBtn.classList.toggle("active", view === "catalog");
  el.chatView.classList.toggle("active", view === "chat");
  el.catalogView.classList.toggle("active", view === "catalog");
  el.topbarTitle.textContent =
    view === "chat" ? "Hướng dẫn viên ảo" : "Kho hiện vật";
  closeMobileSidebar();
  if (view === "catalog") {
    loadCatalog();
  }
}

// Catalog explorer
let catalogDebounce = null;
async function loadCatalog() {
  const q = el.catalogSearchInput.value.trim();
  const params = new URLSearchParams({ floor: state.floor, q, limit: "200" });
  const res = await fetch(`/api/exhibits?${params.toString()}`);
  const data = await res.json();
  el.catalogCountLabel.textContent = `${data.total} mục`;

  el.catalogGrid.innerHTML = "";
  if (!data.items.length) {
    el.catalogGrid.innerHTML = `<p style="color:var(--text-muted);padding:12px;">Không tìm thấy hiện vật phù hợp.</p>`;
    return;
  }

  for (const item of data.items) {
    const card = document.createElement("div");
    card.className = "cat-card";
    card.onclick = () => openExhibitModal(item.id);
    card.innerHTML = `
      ${item.image_url ? `<img class="cat-card-img" src="${item.image_url}" alt="${item.title_vi}" loading="lazy" />` : ""}
      <div class="cat-card-body">
        <div class="cat-card-floor">${item.floor_vi} • ${item.id}</div>
        <div class="cat-card-title">${item.title_vi}</div>
        <div class="cat-card-snip">${item.snippet}</div>
      </div>
    `;
    el.catalogGrid.appendChild(card);
  }
}

async function openExhibitModal(exhibitId) {
  try {
    const res = await fetch(`/api/exhibits/${encodeURIComponent(exhibitId)}`);
    if (!res.ok) return;
    const ex = await res.json();
    state.currentExhibitDetail = ex;
    el.exModalFloor.textContent = `${ex.floor_vi} (${ex.id})`;
    el.exModalTitle.textContent = ex.title_vi;
    el.exModalContent.textContent = ex.content || "(Không có nội dung văn bản)";
    if (ex.image_urls && ex.image_urls.length) {
      el.exModalImg.src = ex.image_urls[0];
      el.exModalImgWrap.classList.remove("hidden");
    } else {
      el.exModalImgWrap.classList.add("hidden");
    }
    el.exhibitModal.classList.remove("hidden");
  } catch (err) {
    console.error(err);
  }
}

function closeExhibitModal() {
  el.exhibitModal.classList.add("hidden");
}

// Image handling
function attachImageFile(file) {
  if (!file || !file.type.startsWith("image/")) return;
  clearPendingImage();
  state.pendingImageFile = file;
  state.pendingImageUrl = URL.createObjectURL(file);
  el.imagePreviewThumb.src = state.pendingImageUrl;
  el.imagePreviewName.textContent = file.name || "anh_chup_hien_vat.jpg";
  el.imagePreviewBar.classList.remove("hidden");
  el.messageInput.focus();
}

function clearPendingImage() {
  if (state.pendingImageUrl) URL.revokeObjectURL(state.pendingImageUrl);
  state.pendingImageFile = null;
  state.pendingImageUrl = null;
  el.imageInput.value = "";
  el.cameraInput.value = "";
  el.imagePreviewBar.classList.add("hidden");
}

// Text-to-Speech (Audio tour guide)
const GUIDE_AVATAR_SVG = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 21h18M4 18h16M6 18V9M10 18V9M14 18V9M18 18V9M3 9l9-5 9 5"/></svg>`;

function toggleSpeak(text, btn) {
  if (!("speechSynthesis" in window)) {
    alert("Trình duyệt của bạn chưa hỗ trợ đọc giọng nói.");
    return;
  }
  const wasSame = state.speakingBtn === btn;
  window.speechSynthesis.cancel();
  if (state.speakingBtn) {
    state.speakingBtn.classList.remove("speaking");
    state.speakingBtn.textContent = "Nghe thuyết minh";
    state.speakingBtn = null;
  }
  if (wasSame) return;

  const clean = text.replace(/[#*_`>]/g, " ").replace(/\s+/g, " ").trim();
  const utter = new SpeechSynthesisUtterance(clean);
  const hasVi = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i.test(clean);
  utter.lang = hasVi ? "vi-VN" : "en-US";
  utter.rate = 1.0;

  btn.classList.add("speaking");
  btn.textContent = "Dừng đọc";
  state.speakingBtn = btn;

  utter.onend = utter.onerror = () => {
    btn.classList.remove("speaking");
    btn.textContent = "Nghe thuyết minh";
    if (state.speakingBtn === btn) state.speakingBtn = null;
  };
  window.speechSynthesis.speak(utter);
}

// Rendering chat messages
function appendUserMessage(text, imagePreviewUrl) {
  el.welcomeScreen.classList.add("hidden");
  const row = document.createElement("div");
  row.className = "msg-row user";

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  if (imagePreviewUrl) {
    const img = document.createElement("img");
    img.className = "user-uploaded-img";
    img.src = imagePreviewUrl;
    img.alt = "Ảnh du khách gửi";
    bubble.appendChild(img);
  }
  const p = document.createElement("div");
  p.textContent = text || "Nhận diện hiện vật trong ảnh này giúp tôi";
  bubble.appendChild(p);

  row.appendChild(bubble);
  el.messagesList.appendChild(row);
  scrollToBottom();
}

function appendTypingIndicator(hasImage) {
  const row = document.createElement("div");
  row.className = "msg-row assistant";
  row.id = "typingRow";
  row.innerHTML = `
    <div class="msg-avatar">${GUIDE_AVATAR_SVG}</div>
    <div class="msg-bubble">
      <div style="font-size:12px;color:var(--text-muted);margin-bottom:4px;">
        ${hasImage ? "Đang phân tích hình ảnh và đối chiếu kho hiện vật..." : "Đang tra cứu tư liệu bảo tàng..."}
      </div>
      <div class="typing-dots"><span></span><span></span><span></span></div>
    </div>
  `;
  el.messagesList.appendChild(row);
  scrollToBottom();
  return row;
}

function appendAssistantMessage(data) {
  const row = document.createElement("div");
  row.className = "msg-row assistant";

  const avatar = document.createElement("div");
  avatar.className = "msg-avatar";
  avatar.innerHTML = GUIDE_AVATAR_SVG;

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";

  // Meta bar
  const meta = document.createElement("div");
  meta.className = "msg-meta-bar";

  const pill = document.createElement("span");
  if (data.mode === "web_grounded") {
    pill.className = "mode-pill web";
    pill.textContent = "Tư liệu bảo tàng · Web";
  } else if (data.mode === "vision_2stage") {
    pill.className = "mode-pill";
    pill.textContent = "Nhận diện ảnh 2 tầng";
  } else {
    pill.className = "mode-pill";
    pill.textContent = "Tư liệu bảo tàng";
  }
  meta.appendChild(pill);

  const ttsBtn = document.createElement("button");
  ttsBtn.type = "button";
  ttsBtn.className = "tts-btn";
  ttsBtn.textContent = "Nghe thuyết minh";
  ttsBtn.onclick = () => toggleSpeak(data.reply, ttsBtn);
  meta.appendChild(ttsBtn);
  bubble.appendChild(meta);

  // Markdown content
  const body = document.createElement("div");
  body.className = "md-body";
  body.innerHTML = renderMarkdown(data.reply);
  bubble.appendChild(body);

  // Exhibit source cards
  if (data.exhibits && data.exhibits.length) {
    const srcBlock = document.createElement("div");
    srcBlock.className = "sources-block";
    srcBlock.innerHTML = `<div class="sources-title">Tư liệu hiện vật tham chiếu (bấm để xem chi tiết)</div>`;
    const cardsRow = document.createElement("div");
    cardsRow.className = "exhibit-cards-row";

    for (const ex of data.exhibits) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mini-ex-card";
      btn.onclick = () => openExhibitModal(ex.id);
      btn.innerHTML = `
        ${ex.image_url ? `<img src="${ex.image_url}" alt="${ex.title_vi}" loading="lazy" />` : ""}
        <div>
          <div class="mini-ex-floor">${ex.floor_vi} • ${ex.id}</div>
          <div class="mini-ex-title">${ex.title_vi}</div>
        </div>
      `;
      cardsRow.appendChild(btn);
    }
    srcBlock.appendChild(cardsRow);
    bubble.appendChild(srcBlock);
  }

  // Web grounding sources
  if (data.web_sources && data.web_sources.length) {
    const webBlock = document.createElement("div");
    webBlock.className = "sources-block";
    webBlock.innerHTML = `<div class="sources-title">Nguồn thông tin tham quan từ Web</div>`;
    const linksRow = document.createElement("div");
    linksRow.className = "web-links-row";
    for (const src of data.web_sources) {
      const a = document.createElement("a");
      a.className = "web-link-pill";
      a.href = src.url;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = src.title;
      linksRow.appendChild(a);
    }
    webBlock.appendChild(linksRow);
    bubble.appendChild(webBlock);
  }

  row.appendChild(avatar);
  row.appendChild(bubble);
  el.messagesList.appendChild(row);
  scrollToBottom();
}

function appendErrorMessage(errText) {
  const row = document.createElement("div");
  row.className = "msg-row assistant";
  row.innerHTML = `
    <div class="msg-avatar" style="color:var(--danger);">!</div>
    <div class="msg-bubble" style="color:var(--danger);">
      <strong>Không thể xử lý yêu cầu:</strong><br/>${errText}
    </div>
  `;
  el.messagesList.appendChild(row);
  scrollToBottom();
}

function scrollToBottom() {
  el.chatScroll.scrollTop = el.chatScroll.scrollHeight;
}

// Live-streaming assistant bubble helpers
function createStreamingAssistantBubble(hasImage) {
  const row = document.createElement("div");
  row.className = "msg-row assistant";

  const avatar = document.createElement("div");
  avatar.className = "msg-avatar";
  avatar.innerHTML = GUIDE_AVATAR_SVG;

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";

  const meta = document.createElement("div");
  meta.className = "msg-meta-bar";

  const pill = document.createElement("span");
  pill.className = "mode-pill";
  pill.textContent = hasImage ? "Nhận diện ảnh 2 tầng" : "Tư liệu bảo tàng";
  meta.appendChild(pill);

  const ttsBtn = document.createElement("button");
  ttsBtn.type = "button";
  ttsBtn.className = "tts-btn hidden";
  ttsBtn.textContent = "Nghe thuyết minh";
  meta.appendChild(ttsBtn);
  bubble.appendChild(meta);

  const statusLine = document.createElement("div");
  statusLine.style.cssText = "font-size:12px;color:var(--text-muted);margin-bottom:4px;";
  statusLine.textContent = hasImage
    ? "Đang phân tích hình ảnh và đối chiếu kho hiện vật..."
    : "Đang tra cứu tư liệu...";

  const dots = document.createElement("div");
  dots.className = "typing-dots";
  dots.innerHTML = "<span></span><span></span><span></span>";

  const body = document.createElement("div");
  body.className = "md-body";

  const sourcesHost = document.createElement("div");

  bubble.appendChild(statusLine);
  bubble.appendChild(dots);
  bubble.appendChild(body);
  bubble.appendChild(sourcesHost);

  row.appendChild(avatar);
  row.appendChild(bubble);
  el.messagesList.appendChild(row);
  scrollToBottom();

  return { row, pill, ttsBtn, statusLine, dots, body, sourcesHost };
}

function finalizeStreamingBubble(ui, fullText, data) {
  ui.statusLine.remove();
  ui.dots.remove();

  if (data.mode === "web_grounded") {
    ui.pill.className = "mode-pill web";
    ui.pill.textContent = "Tư liệu bảo tàng · Web";
  } else if (data.mode === "vision_2stage") {
    ui.pill.className = "mode-pill";
    ui.pill.textContent = "Nhận diện ảnh 2 tầng";
  } else {
    ui.pill.className = "mode-pill";
    ui.pill.textContent = "Tư liệu bảo tàng";
  }

  ui.body.innerHTML = renderMarkdown(fullText);
  if (fullText) {
    ui.ttsBtn.classList.remove("hidden");
    ui.ttsBtn.onclick = () => toggleSpeak(fullText, ui.ttsBtn);
  }

  // Exhibit source cards
  if (data.exhibits && data.exhibits.length) {
    const srcBlock = document.createElement("div");
    srcBlock.className = "sources-block";
    srcBlock.innerHTML = `<div class="sources-title">Tư liệu hiện vật tham chiếu</div>`;
    const cardsRow = document.createElement("div");
    cardsRow.className = "exhibit-cards-row";

    for (const ex of data.exhibits) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mini-ex-card";
      btn.onclick = () => openExhibitModal(ex.id);
      btn.innerHTML = `
        ${ex.image_url ? `<img src="${ex.image_url}" alt="${ex.title_vi}" loading="lazy" />` : ""}
        <div>
          <div class="mini-ex-floor">${ex.floor_vi} · ${ex.id}</div>
          <div class="mini-ex-title">${ex.title_vi}</div>
        </div>
      `;
      cardsRow.appendChild(btn);
    }
    srcBlock.appendChild(cardsRow);
    ui.sourcesHost.appendChild(srcBlock);
  }

  // Web grounding sources
  if (data.web_sources && data.web_sources.length) {
    const webBlock = document.createElement("div");
    webBlock.className = "sources-block";
    webBlock.innerHTML = `<div class="sources-title">Nguồn thông tin từ Web</div>`;
    const linksRow = document.createElement("div");
    linksRow.className = "web-links-row";
    for (const src of data.web_sources) {
      const a = document.createElement("a");
      a.className = "web-link-pill";
      a.href = src.url;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = src.title;
      linksRow.appendChild(a);
    }
    webBlock.appendChild(linksRow);
    ui.sourcesHost.appendChild(webBlock);
  }
  scrollToBottom();
}

// Send message (real-time NDJSON streaming!)
async function sendMessage(overrideText) {
  if (state.isSending) return;
  const text = (overrideText !== undefined ? overrideText : el.messageInput.value).trim();
  const imgFile = state.pendingImageFile;
  if (!text && !imgFile) return;

  let bubbleImgUrl = null;
  if (imgFile) {
    bubbleImgUrl = await new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.readAsDataURL(imgFile);
    });
  }

  if (state.view !== "chat") switchView("chat");
  appendUserMessage(text, bubbleImgUrl);

  el.messageInput.value = "";
  autoResizeTextarea();
  clearPendingImage();

  state.isSending = true;
  el.sendBtn.disabled = true;
  const ui = createStreamingAssistantBubble(Boolean(imgFile));

  try {
    const fd = new FormData();
    fd.append("message", text);
    fd.append("history", JSON.stringify(state.history.slice(-8)));
    fd.append("floor_code", state.floor);
    fd.append("language", el.languageSelect.value);
    fd.append("allow_web_search", el.webSearchToggle.checked ? "true" : "false");
    fd.append("force_web_search", "false");
    if (imgFile) {
      fd.append("image", imgFile, imgFile.name || "photo.jpg");
    }

    const res = await fetch("/api/chat/stream", { method: "POST", body: fd });
    if (!res.ok) {
      let detail = "Đã xảy ra lỗi không xác định.";
      try { detail = (await res.json()).detail || detail; } catch {}
      ui.row.remove();
      appendErrorMessage(detail);
      if (res.status === 400 || res.status === 401) openSettingsModal();
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let fullText = "";
    let firstDelta = false;
    let finalData = { mode: "museum_rag", exhibits: [], web_sources: [] };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        const ev = JSON.parse(trimmed);

        if (ev.type === "status") {
          ui.statusLine.textContent = ev.text;
        } else if (ev.type === "meta") {
          if (ev.mode === "web_grounded") {
            ui.pill.className = "mode-pill web";
            ui.pill.textContent = "Tư liệu bảo tàng · Web";
          }
        } else if (ev.type === "delta" && ev.text) {
          if (!firstDelta) {
            firstDelta = true;
            ui.statusLine.classList.add("hidden");
            ui.dots.classList.add("hidden");
          }
          fullText += ev.text;
          ui.body.innerHTML = renderMarkdown(fullText);
          scrollToBottom();
        } else if (ev.type === "done") {
          finalData = ev;
        } else if (ev.type === "error") {
          ui.row.remove();
          appendErrorMessage(ev.detail || "Lỗi gọi Gemini API.");
          if (ev.status === 400 || ev.status === 401) openSettingsModal();
          return;
        }
      }
    }

    finalizeStreamingBubble(ui, fullText, finalData);
    state.history.push({ role: "user", content: text || "[Ảnh hiện vật]" });
    state.history.push({ role: "assistant", content: fullText });
  } catch (err) {
    ui.row.remove();
    appendErrorMessage("Không kết nối được tới máy chủ web. Hãy đảm bảo server đang chạy.");
  } finally {
    state.isSending = false;
    el.sendBtn.disabled = false;
    el.messageInput.focus();
  }
}

// Settings modal
function openSettingsModal() {
  el.settingsMsg.classList.add("hidden");
  el.settingsModal.classList.remove("hidden");
}
function closeSettingsModal() {
  el.settingsModal.classList.add("hidden");
}
async function saveSettings() {
  const api_key = el.apiKeyInput.value.trim();
  const model = el.modelInput.value;
  try {
    const res = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_key: api_key || null, model, save_to_env: true }),
    });
    const data = await res.json();
    if (data.ok) {
      updateApiStatus(data.has_api_key, data.model);
      el.apiKeyInput.value = "";
      el.settingsMsg.textContent = "✅ Đã lưu cấu hình thành công vào file .env!";
      el.settingsMsg.classList.remove("hidden");
      setTimeout(closeSettingsModal, 900);
    }
  } catch (err) {
    el.settingsMsg.textContent = "Lỗi lưu cấu hình.";
    el.settingsMsg.classList.remove("hidden");
  }
}

function autoResizeTextarea() {
  el.messageInput.style.height = "auto";
  el.messageInput.style.height = Math.min(el.messageInput.scrollHeight, 140) + "px";
}

function closeMobileSidebar() {
  el.sidebar.classList.remove("open");
  el.sidebarBackdrop.classList.add("hidden");
}

// Wire events
el.menuToggleBtn.onclick = () => {
  el.sidebar.classList.add("open");
  el.sidebarBackdrop.classList.remove("hidden");
};
el.sidebarBackdrop.onclick = closeMobileSidebar;

el.newChatBtn.onclick = () => {
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  state.history = [];
  el.messagesList.innerHTML = "";
  el.welcomeScreen.classList.remove("hidden");
  clearPendingImage();
  switchView("chat");
};

el.tabChatBtn.onclick = () => switchView("chat");
el.tabCatalogBtn.onclick = () => switchView("catalog");

el.openSettingsBtn.onclick = openSettingsModal;
el.topbarSettingsBtn.onclick = openSettingsModal;
el.bannerConfigBtn.onclick = openSettingsModal;
el.closeSettingsBtn.onclick = closeSettingsModal;
el.cancelSettingsBtn.onclick = closeSettingsModal;
el.saveSettingsBtn.onclick = saveSettings;

el.closeExModalBtn.onclick = closeExhibitModal;
el.closeExModalBtn2.onclick = closeExhibitModal;
el.askAboutExBtn.onclick = () => {
  const ex = state.currentExhibitDetail;
  closeExhibitModal();
  if (ex) {
    sendMessage(`Hãy thuyết minh chi tiết cho tôi về hiện vật "${ex.title_vi}" (Mã ${ex.id} ở ${ex.floor_vi}).`);
  }
};

el.themeToggleBtn.onclick = () => {
  const isLight = document.body.classList.toggle("light");
  document.body.classList.toggle("dark", !isLight);
  localStorage.setItem("museum_theme", isLight ? "light" : "dark");
};
if (localStorage.getItem("museum_theme") === "light") {
  document.body.classList.remove("dark");
  document.body.classList.add("light");
} else {
  document.body.classList.add("dark");
  document.body.classList.remove("light");
}

el.uploadImgBtn.onclick = () => el.imageInput.click();
el.cameraImgBtn.onclick = () => el.cameraInput.click();
el.imageInput.onchange = (e) => attachImageFile(e.target.files[0]);
el.cameraInput.onchange = (e) => attachImageFile(e.target.files[0]);
el.removeImageBtn.onclick = clearPendingImage;

el.messageInput.addEventListener("input", autoResizeTextarea);
el.messageInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

// Support paste image (Ctrl+V) and drag-drop
window.addEventListener("paste", (e) => {
  const items = e.clipboardData?.items || [];
  for (const item of items) {
    if (item.type.startsWith("image/")) {
      attachImageFile(item.getAsFile());
      break;
    }
  }
});
el.chatView.addEventListener("dragover", (e) => e.preventDefault());
el.chatView.addEventListener("drop", (e) => {
  e.preventDefault();
  const file = e.dataTransfer?.files?.[0];
  if (file && file.type.startsWith("image/")) attachImageFile(file);
});

el.chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage();
});

document.querySelectorAll(".suggestion-chip").forEach((chip) => {
  chip.addEventListener("click", () => sendMessage(chip.dataset.q));
});

el.catalogSearchInput.addEventListener("input", () => {
  clearTimeout(catalogDebounce);
  catalogDebounce = setTimeout(loadCatalog, 220);
});

// Close modals on Escape or backdrop click
[el.settingsModal, el.exhibitModal].forEach((modal) => {
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });
});
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeSettingsModal();
    closeExhibitModal();
  }
});

loadHealth();

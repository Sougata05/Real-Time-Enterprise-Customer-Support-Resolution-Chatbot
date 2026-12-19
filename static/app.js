const API_KEY_STORAGE = "resolveai-api-key";

const state = {
  customers: [],
  activeCustomerId: null,
  activeConversationId: null,
  selectedStar: 5,
  handoffs: [],
  activeHandoffId: null,
  pollTimer: null,
  isSending: false,
};

let sseController = null;
let sseReconnectTimer = null;

function getApiKey() {
  return (localStorage.getItem(API_KEY_STORAGE) || "").trim();
}

function setApiKey(key) {
  const trimmed = String(key || "").trim();
  if (trimmed) {
    localStorage.setItem(API_KEY_STORAGE, trimmed);
  } else {
    localStorage.removeItem(API_KEY_STORAGE);
  }
  syncApiKeyInput();
}

function clearApiKey() {
  localStorage.removeItem(API_KEY_STORAGE);
  syncApiKeyInput();
}

function syncApiKeyInput() {
  const input = document.getElementById("apiKeyInput");
  if (input) input.value = getApiKey();
}

async function api(url, options = {}) {
  const { skipAuth = false, headers: customHeaders = {}, ...fetchOptions } = options;
  const apiKey = skipAuth ? "" : getApiKey();
  const headers = {
    "Content-Type": "application/json",
    ...(apiKey ? { "X-API-Key": apiKey } : {}),
    ...customHeaders,
  };
  const res = await fetch(url, { ...fetchOptions, headers });
  const rawText = await res.text();
  let data = null;
  if (rawText) {
    try {
      data = JSON.parse(rawText);
    } catch (_) {
      data = null;
    }
  }
  if (!res.ok) {
    const message =
      data?.error?.message ||
      (typeof data?.detail === "string" ? data.detail : null) ||
      data?.message ||
      `API request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    err.code = data?.error?.code || null;
    err.requestId = data?.error?.request_id || res.headers.get("x-request-id") || null;
    throw err;
  }
  return data;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function getInitials(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "CU";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function showToast(message, variant = "info") {
  const region = document.getElementById("toastRegion");
  if (!region) return;
  const toast = document.createElement("div");
  toast.className = `toast ${variant}`;
  toast.textContent = message;
  region.appendChild(toast);
  setTimeout(() => {
    toast.remove();
  }, 3800);
}

// --- Theme Toggle (Light SaaS default per design system, optional Dark Mode) ---
(function initTheme() {
  const saved = localStorage.getItem("resolveai-theme") || "light";
  document.documentElement.setAttribute("data-theme", saved);
  const toggleBtn = document.getElementById("themeToggleBtn");
  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "light";
      const next = current === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("resolveai-theme", next);
    });
  }
})();

// --- Tabs & Deep-Link Hash Sync ---
function activateTab(tabName, updateHash = true) {
  const btn = document.querySelector(`.tab-btn[data-tab="${tabName}"]`);
  if (!btn) return;
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.remove("active");
    b.setAttribute("aria-selected", "false");
  });
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  btn.classList.add("active");
  btn.setAttribute("aria-selected", "true");
  document.getElementById(`tab-${tabName}`).classList.add("active");

  if (updateHash && window.location.hash !== `#${tabName}`) {
    history.replaceState(null, "", `#${tabName}`);
  }
  if (tabName === "handoff") loadHandoffs();
  if (tabName === "proactive") loadProactiveAlerts();
  if (tabName === "analytics") loadAnalytics();
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => activateTab(btn.dataset.tab));
});

// --- Customer Context ---
function renderCustomerSelectOptions(customers) {
  const select = document.getElementById("customerSelect");
  if (!select) return;
  select.innerHTML = (customers || [])
    .map(
      (c) =>
        `<option value="${escapeHtml(c.customer_id)}">${escapeHtml(c.name)} (${escapeHtml(c.industry.toUpperCase())} • ${escapeHtml(c.tier)})</option>`
    )
    .join("");
}

function renderScopedCustomerPrompt(defaultId = "") {
  const select = document.getElementById("customerSelect");
  if (select) {
    select.innerHTML = `<option value="">Customer-scoped session</option>`;
    select.value = "";
  }
  const profileBox = document.getElementById("customerProfileBox");
  if (profileBox) {
    profileBox.innerHTML = `
      <div class="muted" style="margin-bottom:8px;">Customer-scoped API key active. Enter your Customer ID to load your profile:</div>
      <div style="display:flex; gap:6px;">
        <input id="scopedCustomerIdInput" class="text-input small-input" placeholder="e.g. CUST-201" value="${escapeHtml(defaultId)}" aria-label="Customer ID" />
        <button id="loadScopedCustomerBtn" type="button" class="btn secondary small">Load</button>
      </div>
    `;
    const loadBtn = document.getElementById("loadScopedCustomerBtn");
    const cidInput = document.getElementById("scopedCustomerIdInput");
    const submitScoped = async () => {
      const cid = (cidInput?.value || "").trim();
      if (!cid) return;
      state.activeCustomerId = cid;
      if (select) {
        select.innerHTML = `<option value="${escapeHtml(cid)}">${escapeHtml(cid)}</option>`;
        select.value = cid;
      }
      await refreshActiveCustomerContext();
    };
    loadBtn?.addEventListener("click", submitScoped);
    cidInput?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitScoped();
      }
    });
  }
  const recordsBox = document.getElementById("customerRecordsBox");
  if (recordsBox) recordsBox.innerHTML = "";
  const convList = document.getElementById("customerConversationsList");
  if (convList) convList.innerHTML = "";
  const prevList = document.getElementById("prevInteractionsList");
  if (prevList) prevList.innerHTML = "";
}

async function loadCustomers() {
  if (!getApiKey()) {
    renderUnauthenticatedState();
    return false;
  }
  try {
    const data = await api("/api/v1/customers?limit=100");
    state.customers = data.items || [];
    renderCustomerSelectOptions(state.customers);

    if (!state.activeCustomerId && state.customers.length) {
      state.activeCustomerId = state.customers[0].customer_id;
    } else if (
      state.activeCustomerId &&
      !state.customers.some((c) => c.customer_id === state.activeCustomerId)
    ) {
      state.activeCustomerId = state.customers.length ? state.customers[0].customer_id : null;
    }
    const select = document.getElementById("customerSelect");
    if (select && state.activeCustomerId) {
      select.value = state.activeCustomerId;
    }
    await refreshActiveCustomerContext();
    return true;
  } catch (err) {
    if (err.status === 403) {
      let fallbackId = state.activeCustomerId || "CUST-101";
      let custData = null;
      try {
        custData = await api(`/api/v1/customers/${encodeURIComponent(fallbackId)}`);
      } catch (innerErr) {
        if (innerErr.status === 403) {
          try {
            const alertPage = await api("/api/v1/proactive/alerts?limit=1");
            const inferredId = alertPage?.items?.[0]?.customer_id;
            if (inferredId) {
              fallbackId = inferredId;
              custData = await api(`/api/v1/customers/${encodeURIComponent(fallbackId)}`);
            }
          } catch (_) {}
        }
      }
      if (custData?.customer) {
        state.customers = [custData.customer];
        state.activeCustomerId = custData.customer.customer_id;
        renderCustomerSelectOptions(state.customers);
        const select = document.getElementById("customerSelect");
        if (select) select.value = state.activeCustomerId;
        renderActiveCustomerContext(custData);
        showToast("Connected with customer-scoped API key.", "info");
        return true;
      }
      state.customers = [];
      state.activeCustomerId = null;
      renderScopedCustomerPrompt("");
      showToast("Customer-scoped key active. Enter your Customer ID to load profile.", "info");
      return true;
    }
    state.customers = [];
    showToast(err.message || "Failed to load customers", "error");
    return false;
  }
}

function formatINR(amount) {
  return "₹" + Number(amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function getRecordStatusVariant(status) {
  const s = String(status || "").toLowerCase();
  if (s.includes("fail") || s.includes("delay") || s.includes("degrad") || s.includes("fraud") || s.includes("disput")) {
    return "danger";
  }
  if (s.includes("pend") || s.includes("transit") || s.includes("warn")) {
    return "warning";
  }
  if (s.includes("deliver") || s.includes("active") || s.includes("resolv") || s.includes("paid")) {
    return "success";
  }
  return "subtle";
}

function renderActiveCustomerContext(data) {
  const c = data.customer;
  const select = document.getElementById("customerSelect");
  if (select && ![...select.options].some((opt) => opt.value === c.customer_id)) {
    const opt = document.createElement("option");
    opt.value = c.customer_id;
    opt.textContent = `${c.name} (${c.industry.toUpperCase()} • ${c.tier})`;
    select.appendChild(opt);
    select.value = c.customer_id;
  }

  document.getElementById("industryPill").textContent = c.industry.toUpperCase();
  document.getElementById("customerProfileBox").innerHTML = `
    <div class="profile-head">
      <div class="avatar-circle" aria-hidden="true">${escapeHtml(getInitials(c.name))}</div>
      <div style="min-width:0;">
        <div style="font-weight:700; color:var(--text);">${escapeHtml(c.name)}</div>
        <div class="muted" style="overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.email)}</div>
      </div>
    </div>
    <div class="profile-meta-grid">
      <div class="profile-stat">
        <span class="profile-stat-label">Tier</span>
        <span class="profile-stat-val">${escapeHtml(c.tier)}</span>
      </div>
      <div class="profile-stat">
        <span class="profile-stat-label">LTV</span>
        <span class="profile-stat-val mono-num">₹${Number(c.lifetime_value).toLocaleString("en-IN")}</span>
      </div>
      <div class="profile-stat">
        <span class="profile-stat-label">Language</span>
        <span class="profile-stat-val">${escapeHtml(c.preferred_language.toUpperCase())}</span>
      </div>
    </div>
  `;

  document.getElementById("customerRecordsBox").innerHTML = (c.records || [])
    .map(
      (r) => `
      <div class="record-item">
        <div class="record-top">
          <strong class="mono-num">${escapeHtml(r.record_id)}</strong>
          <span class="pill ${getRecordStatusVariant(r.status)}">${escapeHtml(r.status)}</span>
        </div>
        <div style="font-weight:600; margin-bottom:2px;">${escapeHtml(r.title)}</div>
        <div class="muted mono-num">${formatINR(r.amount)}</div>
        <div class="muted">${escapeHtml(r.eta)}</div>
      </div>`
    )
    .join("");

  document.getElementById("prevInteractionsList").innerHTML = (c.previous_interactions || [])
    .map((item) => `<li>${escapeHtml(item)}</li>`)
    .join("");

  renderCustomerConversations(data.conversations || []);

  const banner = document.getElementById("proactiveBanner");
  if (data.proactive_alerts && data.proactive_alerts.length > 0) {
    const latest = data.proactive_alerts[0];
    banner.classList.remove("hidden");
    banner.innerHTML = `
      <div><strong>Proactive Alert (${escapeHtml(latest.issue_type)}):</strong> ${escapeHtml(latest.outreach_message)}</div>
      <button type="button" class="btn small accent" data-action="open-conversation" data-conv-id="${escapeHtml(latest.conversation_id)}">Open Proactive Chat</button>
    `;
  } else {
    banner.classList.add("hidden");
  }
}

async function refreshActiveCustomerContext() {
  if (!state.activeCustomerId || !getApiKey()) return;
  try {
    const data = await api(`/api/v1/customers/${encodeURIComponent(state.activeCustomerId)}`);
    renderActiveCustomerContext(data);
  } catch (err) {
    showToast(err.message || "Failed to load customer context", "error");
  }
}

document.getElementById("customerSelect").addEventListener("change", async (e) => {
  if (!e.target.value) return;
  state.activeCustomerId = e.target.value;
  resetConversationView();
  await refreshActiveCustomerContext();
});

function renderEmptyChatState() {
  return `
    <div class="empty-state">
      <div class="empty-icon" aria-hidden="true">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
      </div>
      <p class="empty-title">Start an Enterprise Support Session</p>
      <p class="empty-sub">Select a customer profile, launch a test scenario above, or message in EN, HI, BN, ES, FR, DE, or PT.</p>
    </div>`;
}

function renderCustomerConversations(conversations) {
  const listEl = document.getElementById("customerConversationsList");
  if (!listEl) return;
  if (!conversations || !conversations.length) {
    listEl.innerHTML = `<div class="muted" style="padding:6px 2px;">No conversations yet for this customer.</div>`;
    return;
  }
  listEl.innerHTML = conversations
    .map((conv) => {
      const isActive = conv.conversation_id === state.activeConversationId;
      const confPct = Math.round(Number(conv.current_confidence || 0) * 100);
      const statusCls = conv.status === "escalated" ? "danger" : conv.status === "active" ? "warning" : "success";
      const intentText = conv.current_intent || (conv.is_proactive ? "proactive_outreach" : "general_support");
      return `
        <button type="button" class="conv-item ${isActive ? "active" : ""}" data-action="open-conversation" data-conv-id="${escapeHtml(conv.conversation_id)}">
          <div class="conv-item-top">
            <strong class="mono-num" style="font-size:12px;">${escapeHtml(conv.conversation_id)}</strong>
            <span class="pill ${statusCls}">${escapeHtml(conv.status)}</span>
          </div>
          <div class="conv-item-meta">
            <span>${escapeHtml(intentText)}</span>
            <span class="mono-num">${escapeHtml((conv.detected_language || "en").toUpperCase())} • ${confPct}%</span>
          </div>
        </button>
      `;
    })
    .join("");
}

function resetConversationView() {
  state.activeConversationId = null;
  document.querySelectorAll(".conv-item").forEach((el) => el.classList.remove("active"));
  document.getElementById("chatTitle").textContent = "New Support Session";
  document.getElementById("langPill").textContent = "Lang: Auto";
  document.getElementById("intentPill").textContent = "Intent: —";
  document.getElementById("tonePill").textContent = "Tone: —";
  const statusPill = document.getElementById("statusPill");
  statusPill.textContent = "Status: ready";
  statusPill.className = "pill subtle";
  document.getElementById("confValue").textContent = "—";
  document.getElementById("confBarFill").style.width = "0%";
  document.getElementById("surveyCard").classList.add("hidden");
  document.getElementById("piiBadge").textContent = "PII Guard: Clean";
  document.getElementById("piiBadge").className = "pill subtle";
  document.getElementById("sentimentValue").textContent = "Neutral (0.00)";
  document.getElementById("sentimentTrend").textContent = "No messages yet";
  document.getElementById("sentimentSparkline").innerHTML = "";
  document.getElementById("angerValue").textContent = "0.00 / 0.00";
  document.getElementById("normalizedPreview").textContent = "—";
  document.getElementById("ragPreview").textContent = "—";
  document.getElementById("confBreakdownBox").innerHTML = `<div class="muted">Send a message to view factor breakdown.</div>`;
  document.getElementById("chatMessages").innerHTML = renderEmptyChatState();
}

document.getElementById("newConvBtn").addEventListener("click", resetConversationView);
document.getElementById("sidebarNewChatBtn").addEventListener("click", resetConversationView);

window.openConversation = async function (conversationId) {
  if (!conversationId) return;
  try {
    activateTab("chat");
    const data = await api(`/api/v1/conversations/${encodeURIComponent(conversationId)}`);
    const conv = data.conversation;
    state.activeCustomerId = conv.customer_id;
    state.activeConversationId = conv.conversation_id;
    const select = document.getElementById("customerSelect");
    if (select && [...select.options].some((opt) => opt.value === conv.customer_id)) {
      select.value = conv.customer_id;
    }
    await refreshActiveCustomerContext();

    renderConversationMessages(conv.messages);
    document.getElementById("chatTitle").textContent = `Session ${conv.conversation_id}`;
    document.getElementById("langPill").textContent = `Lang: ${(conv.detected_language || "en").toUpperCase()}`;
    document.getElementById("intentPill").textContent = `Intent: ${conv.current_intent || "—"}`;
    const lastBot = [...(conv.messages || [])].reverse().find((m) => m.sender !== "customer");
    document.getElementById("tonePill").textContent = `Tone: ${(lastBot && lastBot.tone_used) || "—"}`;

    const statusPill = document.getElementById("statusPill");
    statusPill.textContent = `Status: ${conv.status}`;
    statusPill.className = "pill " + (conv.status === "escalated" ? "danger" : "success");

    const confScore = Number(conv.current_confidence || 0);
    if (confScore > 0) {
      document.getElementById("confValue").textContent = `${(confScore * 100).toFixed(0)}% (${confScore.toFixed(2)})`;
      const bar = document.getElementById("confBarFill");
      bar.style.width = `${Math.round(confScore * 100)}%`;
      bar.style.background = conv.status === "escalated" ? "var(--danger)" : "var(--success)";
    } else {
      document.getElementById("confValue").textContent = "—";
      document.getElementById("confBarFill").style.width = "0%";
    }

    const traj = data.sentiment_trajectory;
    if (traj) {
      const label = traj.latest_sentiment >= 0.15 ? "POSITIVE" : traj.latest_sentiment <= -0.25 ? "NEGATIVE" : "NEUTRAL";
      document.getElementById("sentimentValue").textContent = `${label} (${traj.latest_sentiment})`;
      document.getElementById("sentimentTrend").textContent = `Trend: ${traj.trajectory} | Avg: ${traj.avg_sentiment}`;
      renderSparkline(traj.scores || []);
      document.getElementById("angerValue").textContent = `${traj.peak_anger} / —`;
    }

    const showSurvey = conv.messages.some((m) => m.metadata && m.metadata.trigger_survey);
    document.getElementById("surveyCard").classList.toggle("hidden", !showSurvey);
  } catch (err) {
    showToast(err.message || "Failed to open conversation", "error");
  }
};

function renderConversationMessages(messages) {
  const container = document.getElementById("chatMessages");
  if (!messages || !messages.length) {
    container.innerHTML = renderEmptyChatState();
    return;
  }
  container.innerHTML = messages
    .map((m) => {
      const isCustomer = m.sender === "customer";
      const isAgent = m.sender === "human_agent";
      const label = isCustomer
        ? "Customer"
        : isAgent
        ? `Human Agent (${escapeHtml((m.metadata && m.metadata.agent_name) || "Specialist")})`
        : "ResolveAI Bot";
      const avatarText = isCustomer ? "CU" : isAgent ? "AG" : "AI";
      const meta = `${label} • ${escapeHtml(m.language.toUpperCase())}${
        m.tone_used ? ` • tone: ${escapeHtml(m.tone_used)}` : ""
      }`;
      return `
        <div class="msg-row ${escapeHtml(m.sender)}">
          <div class="msg-avatar ${escapeHtml(m.sender)}" aria-hidden="true">${avatarText}</div>
          <div class="msg-bubble ${escapeHtml(m.sender)}">
            <div class="msg-meta">${meta}</div>
            <div>${escapeHtml(m.text)}</div>
          </div>
        </div>
      `;
    })
    .join("");
  container.scrollTop = container.scrollHeight;
}

function appendPendingMessageBubble(text) {
  const container = document.getElementById("chatMessages");
  const empty = container.querySelector(".empty-state");
  if (empty) container.innerHTML = "";

  const userRow = document.createElement("div");
  userRow.className = "msg-row customer";
  userRow.innerHTML = `
    <div class="msg-avatar customer" aria-hidden="true">CU</div>
    <div class="msg-bubble customer">
      <div class="msg-meta">Customer • Sending...</div>
      <div>${escapeHtml(text)}</div>
    </div>
  `;
  container.appendChild(userRow);

  const typingRow = document.createElement("div");
  typingRow.className = "msg-row bot";
  typingRow.id = "typingIndicatorRow";
  typingRow.innerHTML = `
    <div class="msg-avatar bot" aria-hidden="true">AI</div>
    <div class="msg-bubble bot">
      <div class="typing-dots" aria-label="ResolveAI is analyzing"><span></span><span></span><span></span></div>
    </div>
  `;
  container.appendChild(typingRow);
  container.scrollTop = container.scrollHeight;
}

async function sendCustomerMessage(text) {
  if (!text.trim() || state.isSending) return;
  if (!getApiKey() || !state.activeCustomerId) {
    showToast("Connect with an API key and select a customer first.", "error");
    return;
  }
  state.isSending = true;
  const sendBtn = document.getElementById("sendChatBtn");
  if (sendBtn) sendBtn.disabled = true;
  appendPendingMessageBubble(text);

  try {
    const res = await api("/api/v1/chat", {
      method: "POST",
      body: JSON.stringify({
        customer_id: state.activeCustomerId,
        conversation_id: state.activeConversationId,
        message: text,
      }),
    });

    state.activeConversationId = res.conversation_id;
    const convData = await api(`/api/v1/conversations/${encodeURIComponent(res.conversation_id)}`);
    renderConversationMessages(convData.conversation.messages);
    await refreshActiveCustomerContext();

    document.getElementById("chatTitle").textContent = `Session ${res.conversation_id}`;
    document.getElementById("langPill").textContent = `Lang: ${res.language_name} (${res.language.toUpperCase()})`;
    document.getElementById("intentPill").textContent = `Intent: ${res.intent.intent}`;
    document.getElementById("tonePill").textContent = `Tone: ${res.sentiment.recommended_tone}`;

    const statusPill = document.getElementById("statusPill");
    statusPill.textContent = `Status: ${res.status}`;
    statusPill.className = "pill " + (res.status === "escalated" ? "danger" : "success");

    const confScore = Number(res.confidence.score || 0);
    document.getElementById("confValue").textContent = `${(confScore * 100).toFixed(0)}% (${confScore.toFixed(2)})`;
    const bar = document.getElementById("confBarFill");
    bar.style.width = `${Math.round(confScore * 100)}%`;
    bar.style.background = res.confidence.should_escalate ? "var(--danger)" : "var(--success)";

    const piiBadge = document.getElementById("piiBadge");
    if (res.pii_redactions && res.pii_redactions.length) {
      piiBadge.textContent = `PII Redacted: ${res.pii_redactions.join(", ")}`;
      piiBadge.className = "pill warning";
    } else {
      piiBadge.textContent = "PII Guard: Clean";
      piiBadge.className = "pill success";
    }

    const traj = res.sentiment_trajectory;
    document.getElementById("sentimentValue").textContent = `${res.sentiment.label.toUpperCase()} (${res.sentiment.sentiment_score})`;
    document.getElementById("sentimentTrend").textContent = `Trend: ${traj.trajectory} | Avg: ${traj.avg_sentiment}`;
    renderSparkline(traj.scores || []);
    document.getElementById("angerValue").textContent = `${res.sentiment.anger_score} / ${res.sentiment.urgency_score}`;
    document.getElementById("normalizedPreview").textContent = res.intent.normalized_text;

    if (res.rag_docs && res.rag_docs.length) {
      const top = res.rag_docs[0];
      document.getElementById("ragPreview").textContent = `${top.doc_id} (${top.similarity})\n${top.title}`;
    }
    renderConfidenceBars(res.confidence.breakdown || {});

    document.getElementById("surveyCard").classList.toggle("hidden", !res.trigger_survey);
    await refreshBadges();
  } catch (err) {
    const typing = document.getElementById("typingIndicatorRow");
    if (typing) typing.remove();
    showToast(err.message || "Failed to send message", "error");
  } finally {
    state.isSending = false;
    if (sendBtn) sendBtn.disabled = false;
  }
}

function renderSparkline(scores) {
  const box = document.getElementById("sentimentSparkline");
  if (!scores || !scores.length) {
    box.innerHTML = `<div class="muted" style="text-align:center;padding:12px 0;">Awaiting turns</div>`;
    return;
  }
  const w = 240;
  const h = 48;
  const pad = 7;
  const pts = scores.length === 1 ? [scores[0], scores[0]] : scores;
  const coords = pts.map((s, idx) => {
    const x = pad + (idx / (pts.length - 1)) * (w - pad * 2);
    const y = pad + ((1 - Math.max(-1, Math.min(1, s))) / 2) * (h - pad * 2);
    return [x, y, s];
  });
  const path = coords.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const areaPath = `${path} L${coords[coords.length - 1][0].toFixed(1)},${h - pad} L${coords[0][0].toFixed(1)},${h - pad} Z`;
  const last = coords[coords.length - 1][2];
  const color = last >= 0.15 ? "#059669" : last <= -0.25 ? "#dc2626" : "#d97706";
  const dots = coords.map((p) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.2" fill="${color}" />`).join("");
  box.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="Sentiment trajectory sparkline">
      <defs>
        <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${color}" stop-opacity="0.22" />
          <stop offset="100%" stop-color="${color}" stop-opacity="0.01" />
        </linearGradient>
      </defs>
      <line x1="${pad}" y1="${h / 2}" x2="${w - pad}" y2="${h / 2}" stroke="var(--border-strong)" stroke-dasharray="3 3" />
      <path d="${areaPath}" fill="url(#sparkFill)" />
      <path d="${path}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
      ${dots}
    </svg>
  `;
}

function renderBarRow(label, value, pct, variant = "") {
  const safePct = Math.max(0, Math.min(100, Math.round(pct)));
  return `
    <div class="bar-row">
      <div class="bar-row-head"><span>${escapeHtml(label)}</span><strong class="mono-num">${escapeHtml(value)}</strong></div>
      <div class="bar-track"><div class="bar-fill ${variant}" style="width:${safePct}%"></div></div>
    </div>
  `;
}

function renderConfidenceBars(b) {
  const box = document.getElementById("confBreakdownBox");
  if (!b || Object.keys(b).length === 0) {
    box.innerHTML = `<div class="muted">No breakdown available.</div>`;
    return;
  }
  const rows = [
    renderBarRow("Intent Certainty", `${Math.round((b.intent_certainty || 0) * 100)}%`, (b.intent_certainty || 0) * 100, "success"),
    renderBarRow("RAG Policy Match", `${Math.round((b.rag_similarity || 0) * 100)}%`, (b.rag_similarity || 0) * 100),
    renderBarRow("Context Grounding", `${Math.round((b.context_grounding || 0) * 100)}%`, (b.context_grounding || 0) * 100),
    renderBarRow("Risk / Anger Penalty", `-${Math.round((b.penalty_applied || 0) * 100)}%`, (b.penalty_applied || 0) * 100, b.penalty_applied > 0 ? "danger" : ""),
  ];
  box.innerHTML = rows.join("");
}

document.getElementById("chatForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("chatInput");
  const msg = input.value.trim();
  if (!msg) return;
  input.value = "";
  await sendCustomerMessage(msg);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", async () => {
    if (!getApiKey()) {
      showToast("Connect with an API key first.", "error");
      return;
    }
    try {
      const targetCustomer = chip.dataset.customer;
      if (targetCustomer !== state.activeCustomerId) {
        state.activeCustomerId = targetCustomer;
        const select = document.getElementById("customerSelect");
        if (select && [...select.options].some((opt) => opt.value === targetCustomer)) {
          select.value = targetCustomer;
        }
        resetConversationView();
        await refreshActiveCustomerContext();
      } else if (state.activeConversationId) {
        resetConversationView();
      }
      await sendCustomerMessage(chip.dataset.msg);
    } catch (err) {
      showToast(err.message || "Failed to launch scenario", "error");
    }
  });
});

// --- CSAT Survey ---
document.querySelectorAll(".star-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.selectedStar = Number(btn.dataset.score);
    document.querySelectorAll(".star-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  });
});

const submitSurveyBtn = document.getElementById("submitSurveyBtn");
submitSurveyBtn?.addEventListener("click", async () => {
  if (!state.activeConversationId) return;
  const resolved = document.getElementById("resolvedConfirm").checked;
  const comment = document.getElementById("surveyComment").value.trim();
  submitSurveyBtn.disabled = true;
  try {
    await api("/api/v1/surveys", {
      method: "POST",
      body: JSON.stringify({
        conversation_id: state.activeConversationId,
        csat_score: state.selectedStar,
        resolved_confirmed: resolved,
        comment,
      }),
    });
    document.getElementById("surveyComment").value = "";
    document.getElementById("surveyCard").classList.add("hidden");
    showToast("Survey recorded and queued for model improvement.", "success");
  } catch (err) {
    showToast(err.message || "Failed to submit survey", "error");
  } finally {
    submitSurveyBtn.disabled = false;
  }
});

// --- Live Agent Handoff Workbench ---
async function loadHandoffs() {
  const list = document.getElementById("handoffList");
  if (!getApiKey()) {
    state.handoffs = [];
    if (list) {
      list.innerHTML = `<div class="empty-state"><p class="empty-sub">Connect with an agent or admin API key to view escalated conversations.</p></div>`;
    }
    document.getElementById("handoffDetailEmpty").classList.remove("hidden");
    document.getElementById("handoffDetailContent").classList.add("hidden");
    return;
  }
  try {
    const data = await api("/api/v1/handoffs?limit=100");
    state.handoffs = data.items || [];

    if (state.activeHandoffId && !state.handoffs.some((h) => h.handoff_id === state.activeHandoffId)) {
      state.activeHandoffId = null;
    }

    if (!state.handoffs.length) {
      list.innerHTML = `<div class="empty-state"><p class="empty-sub">No escalated conversations yet.</p></div>`;
      document.getElementById("handoffDetailEmpty").classList.remove("hidden");
      document.getElementById("handoffDetailContent").classList.add("hidden");
      return;
    }

    list.innerHTML = state.handoffs
      .map(
        (h) => `
      <div class="queue-item ${h.handoff_id === state.activeHandoffId ? "active" : ""}" data-action="select-handoff" data-handoff-id="${escapeHtml(h.handoff_id)}" tabindex="0" role="button">
        <div class="queue-item-head">
          <strong>${escapeHtml(h.customer_profile.name)}</strong>
          <span class="pill ${h.priority === "critical" ? "danger" : "warning"}">${escapeHtml(h.priority.toUpperCase())}</span>
        </div>
        <div class="muted" style="font-weight:600; color:var(--text);">${escapeHtml(h.issue_classification)}</div>
        <div class="muted mono-num">Conf: ${(h.confidence_score * 100).toFixed(0)}% • Status: <strong>${escapeHtml(h.status)}</strong></div>
      </div>
    `
      )
      .join("");

    if (!state.activeHandoffId && state.handoffs.length) {
      selectHandoff(state.handoffs[0].handoff_id);
    } else if (state.activeHandoffId) {
      const match = state.handoffs.find((h) => h.handoff_id === state.activeHandoffId);
      if (match) renderHandoffDetail(match);
    }
  } catch (err) {
    state.handoffs = [];
    state.activeHandoffId = null;
    document.getElementById("handoffDetailEmpty").classList.remove("hidden");
    document.getElementById("handoffDetailContent").classList.add("hidden");
    if (err.status === 403) {
      list.innerHTML = `<div class="empty-state"><p class="empty-title">Agent or Admin Key Required</p><p class="empty-sub">Live agent handoffs are restricted to agent and admin API keys.</p></div>`;
      return;
    }
    showToast(err.message || "Failed to load handoffs", "error");
  }
}

window.selectHandoff = function (handoffId) {
  const switched = state.activeHandoffId !== handoffId;
  state.activeHandoffId = handoffId;
  const ho = state.handoffs.find((h) => h.handoff_id === handoffId);
  if (ho) renderHandoffDetail(ho, switched);
  document.querySelectorAll(".queue-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.handoffId === handoffId);
  });
};

function renderHandoffDetail(h, forceResetDraft = false) {
  document.getElementById("handoffDetailEmpty").classList.add("hidden");
  document.getElementById("handoffDetailContent").classList.remove("hidden");
  document.getElementById("hoHeaderTitle").textContent = `Handoff ${h.handoff_id} (${h.status.toUpperCase()})`;
  document.getElementById("hoHeaderMeta").textContent = `Conversation: ${h.conversation_id} • Assigned: ${h.assigned_agent || "Unassigned"}`;

  const cp = h.customer_profile;
  document.getElementById("hoCustomerProfile").innerHTML = `
    <div><strong>${escapeHtml(cp.name)}</strong> (${escapeHtml(cp.tier)}, LTV ₹${Number(cp.lifetime_value).toLocaleString("en-IN")})</div>
    <div class="muted">Industry: ${escapeHtml(cp.industry)} • Email: ${escapeHtml(cp.email)}</div>
    <ul class="history-list" style="margin-top:8px;">
      ${(cp.records || []).map((r) => `<li>${escapeHtml(r.record_id)}: ${escapeHtml(r.title)} (${escapeHtml(r.status)})</li>`).join("")}
    </ul>
  `;

  document.getElementById("hoClassification").innerHTML = `
    <div><strong>Issue:</strong> ${escapeHtml(h.issue_classification)}</div>
    <div class="mono-num"><strong>Confidence:</strong> ${(h.confidence_score * 100).toFixed(0)}%</div>
    <div><strong>Sentiment Trend:</strong> ${escapeHtml(h.sentiment_summary.trajectory)} (Peak Anger: <span class="mono-num">${h.sentiment_summary.peak_anger}</span>)</div>
  `;

  document.getElementById("hoSuggestedResolution").textContent = h.suggested_resolution;
  document.getElementById("hoTranscript").innerHTML = h.transcript
    .map(
      (t) => `
      <div class="record-item">
        <strong>${escapeHtml(t.sender.toUpperCase())}</strong> <span class="muted">(${escapeHtml(t.language)})</span>: ${escapeHtml(t.text)}
      </div>`
    )
    .join("");

  const replyBox = document.getElementById("agentReplyInput");
  if (forceResetDraft || !replyBox.value.trim()) replyBox.value = h.draft_agent_reply || "";
}

document.getElementById("refreshHandoffsBtn").addEventListener("click", loadHandoffs);

const claimHandoffBtn = document.getElementById("claimHandoffBtn");
claimHandoffBtn?.addEventListener("click", async () => {
  if (!state.activeHandoffId) return;
  const agent = document.getElementById("agentNameInput").value.trim();
  claimHandoffBtn.disabled = true;
  try {
    await api(`/api/v1/handoffs/${encodeURIComponent(state.activeHandoffId)}/claim`, {
      method: "POST",
      body: JSON.stringify({ agent_name: agent }),
    });
    await loadHandoffs();
    await refreshBadges();
    showToast(`Ticket claimed by ${agent || "Senior Specialist"}.`, "success");
  } catch (err) {
    showToast(err.message || "Failed to claim handoff", "error");
  } finally {
    claimHandoffBtn.disabled = false;
  }
});

async function sendHumanReply(resolveTicket) {
  if (!state.activeHandoffId) return;
  const agent = document.getElementById("agentNameInput").value.trim();
  const reply = document.getElementById("agentReplyInput").value.trim();
  if (!reply) return;

  const sendBtn = document.getElementById("sendAgentReplyBtn");
  const resolveBtn = document.getElementById("resolveAgentTicketBtn");
  if (sendBtn) sendBtn.disabled = true;
  if (resolveBtn) resolveBtn.disabled = true;
  try {
    await api(`/api/v1/handoffs/${encodeURIComponent(state.activeHandoffId)}/reply`, {
      method: "POST",
      body: JSON.stringify({
        agent_name: agent,
        reply_text: reply,
        resolve_ticket: resolveTicket,
        resolution_notes: resolveTicket ? "Resolved by live specialist" : "",
      }),
    });
    document.getElementById("agentReplyInput").value = "";
    await loadHandoffs();
    await refreshBadges();
    showToast(resolveTicket ? "Reply sent & ticket resolved." : "Agent reply sent to customer.", "success");

    if (state.activeConversationId) {
      const convData = await api(`/api/v1/conversations/${encodeURIComponent(state.activeConversationId)}`);
      renderConversationMessages(convData.conversation.messages);
      const showSurvey = convData.conversation.messages.some((m) => m.metadata && m.metadata.trigger_survey);
      document.getElementById("surveyCard").classList.toggle("hidden", !showSurvey);
      document.getElementById("statusPill").textContent = `Status: ${convData.conversation.status}`;
    }
  } catch (err) {
    showToast(err.message || "Failed to send agent reply", "error");
  } finally {
    if (sendBtn) sendBtn.disabled = false;
    if (resolveBtn) resolveBtn.disabled = false;
  }
}

document.getElementById("sendAgentReplyBtn").addEventListener("click", () => sendHumanReply(false));
document.getElementById("resolveAgentTicketBtn").addEventListener("click", () => sendHumanReply(true));

// --- Proactive Outreach ---
async function loadProactiveAlerts() {
  const container = document.getElementById("proactiveAlertsList");
  if (!getApiKey()) {
    if (container) {
      container.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p class="empty-title">API Key Required</p><p class="empty-sub">Connect with an API key in the top bar to view proactive outreach alerts.</p></div>`;
    }
    return;
  }
  try {
    const data = await api("/api/v1/proactive/alerts?limit=100");
    const alerts = data.items || [];
    if (!alerts.length) {
      container.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p class="empty-title">No Proactive Alerts Yet</p><p class="empty-sub">Click "Scan Operational Telemetry" to detect delayed shipments, failed payments, and tower degradations.</p></div>`;
      return;
    }
    container.innerHTML = alerts
      .map(
        (a) => `
      <div class="subcard alert-card">
        <div>
          <div class="card-header" style="margin-bottom:8px;">
            <strong>${escapeHtml(a.customer_id)} • ${escapeHtml(a.issue_type)}</strong>
            <span class="pill ${a.severity === "high" ? "danger" : "warning"}">${escapeHtml(a.severity.toUpperCase())}</span>
          </div>
          <div class="muted mono-num">Record: ${escapeHtml(a.record_id)} • Lang: ${escapeHtml(a.language.toUpperCase())}</div>
          <p class="alert-message">${escapeHtml(a.outreach_message)}</p>
        </div>
        <div>
          <button type="button" class="btn small primary" data-action="open-conversation" data-conv-id="${escapeHtml(a.conversation_id)}">Open Customer Chat</button>
        </div>
      </div>`
      )
      .join("");
  } catch (err) {
    if (err.status === 401 || err.status === 403) {
      container.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p class="empty-title">Proactive Alerts Unavailable</p><p class="empty-sub">${escapeHtml(err.message)}</p></div>`;
      return;
    }
    showToast(err.message || "Failed to load proactive alerts", "error");
  }
}

const scanProactiveBtn = document.getElementById("scanProactiveBtn");
scanProactiveBtn?.addEventListener("click", async () => {
  scanProactiveBtn.disabled = true;
  try {
    const res = await api("/api/v1/proactive/scan", { method: "POST", body: JSON.stringify({}) });
    await loadProactiveAlerts();
    await refreshActiveCustomerContext();
    await refreshBadges();
    const count = (res.new_alerts || []).length;
    showToast(count > 0 ? `Detected ${count} new proactive outreach alert(s).` : "Telemetry scan complete — no new anomalies.", "success");
  } catch (err) {
    showToast(err.message || "Failed to scan operational telemetry", "error");
  } finally {
    scanProactiveBtn.disabled = false;
  }
});

// --- Analytics & Model Lab ---
async function loadAnalytics() {
  const kpiRow = document.getElementById("kpiRow");
  const modelStatsBox = document.getElementById("modelStatsBox");
  const distributionBox = document.getElementById("distributionBox");
  const fbBox = document.getElementById("feedbackTableBox");
  if (!getApiKey()) {
    if (kpiRow) kpiRow.innerHTML = "";
    if (modelStatsBox) modelStatsBox.innerHTML = `<div class="muted">Connect with an admin API key to view model stats.</div>`;
    if (distributionBox) distributionBox.innerHTML = `<div class="muted">Connect with an admin API key to view distribution metrics.</div>`;
    if (fbBox) fbBox.innerHTML = `<div class="empty-state"><p class="empty-sub">Admin API key required to view feedback records.</p></div>`;
    return;
  }
  try {
    const data = await api("/api/v1/analytics");
    const s = data.summary;
    kpiRow.innerHTML = `
      <div class="kpi-card">
        <div class="kpi-head">
          <span class="muted">Total Conversations</span>
          <span class="kpi-icon" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
          </span>
        </div>
        <div class="kpi-num mono-num">${s.total_conversations}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-head">
          <span class="muted">Autonomous Resolution</span>
          <span class="kpi-icon" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg>
          </span>
        </div>
        <div class="kpi-num mono-num">${s.autonomous_resolution_rate}%</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-head">
          <span class="muted">Pending Handoffs</span>
          <span class="kpi-icon" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>
          </span>
        </div>
        <div class="kpi-num mono-num">${s.pending_handoffs}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-head">
          <span class="muted">Proactive Alerts Sent</span>
          <span class="kpi-icon" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/></svg>
          </span>
        </div>
        <div class="kpi-num mono-num">${s.proactive_outreach_count}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-head">
          <span class="muted">Average CSAT</span>
          <span class="kpi-icon" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
          </span>
        </div>
        <div class="kpi-num mono-num">${s.avg_csat !== null ? s.avg_csat + " / 5" : "—"}</div>
      </div>
    `;

    const m = data.model_stats || {};
    modelStatsBox.innerHTML = [
      renderBarRow("Training Accuracy", `${((m.train_accuracy || 0) * 100).toFixed(1)}%`, (m.train_accuracy || 0) * 100, "success"),
      renderBarRow("Cross-Validation Accuracy", `${((m.cv_accuracy || 0) * 100).toFixed(1)}%`, (m.cv_accuracy || 0) * 100),
      renderBarRow("Total Historical + Feedback Samples", `${m.total_samples || 0} (${m.feedback_samples_incorporated || 0} from CSAT)`, Math.min(100, m.total_samples || 0)),
      renderBarRow("Active Escalation Threshold", `${((data.confidence_threshold || 0.65) * 100).toFixed(0)}%`, (data.confidence_threshold || 0.65) * 100, "warning"),
    ].join("");

    const totalConv = Math.max(1, s.total_conversations);
    const langBars = Object.entries(s.languages || {})
      .map(([lang, cnt]) => renderBarRow(`Lang: ${lang.toUpperCase()}`, `${cnt}`, (cnt / totalConv) * 100))
      .join("");
    const indBars = Object.entries(s.industries || {})
      .map(([ind, cnt]) => renderBarRow(`Industry: ${ind.toUpperCase()}`, `${cnt}`, (cnt / totalConv) * 100))
      .join("");

    distributionBox.innerHTML = [
      renderBarRow("Autonomous Resolution Rate", `${s.autonomous_resolution_rate}%`, s.autonomous_resolution_rate, "success"),
      langBars || `<div class="muted">No conversations recorded yet.</div>`,
      indBars,
    ].join("");

    if (!data.feedback_records.length) {
      fbBox.innerHTML = `<div class="empty-state"><p class="empty-sub">Complete a chat and submit a CSAT survey to populate the continuous learning queue.</p></div>`;
    } else {
      fbBox.innerHTML = data.feedback_records
        .map(
          (f) => `
          <div class="record-item">
            <div><strong>"${escapeHtml(f.user_text)}"</strong></div>
            <div class="muted">Predicted: ${escapeHtml(f.predicted_intent)} → Target: ${escapeHtml(f.corrected_intent)} | CSAT: ${f.csat_score}/5 | Trained: ${f.used_in_training ? "Yes" : "Pending"}</div>
          </div>`
        )
        .join("");
    }
  } catch (err) {
    if (err.status === 403) {
      if (kpiRow) kpiRow.innerHTML = "";
      if (modelStatsBox) modelStatsBox.innerHTML = `<div class="muted">Admin API key required to view analytics and model metrics.</div>`;
      if (distributionBox) distributionBox.innerHTML = `<div class="muted">Restricted to admin scope (analytics:read).</div>`;
      if (fbBox) fbBox.innerHTML = `<div class="empty-state"><p class="empty-title">Admin Key Required</p><p class="empty-sub">Analytics &amp; Model Lab requires an admin API key.</p></div>`;
      return;
    }
    showToast(err.message || "Failed to load analytics", "error");
  }
}

async function pollJobUntilDone(jobId, intervalMs = 250, maxAttempts = 120) {
  for (let i = 0; i < maxAttempts; i++) {
    const job = await api(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
    if (job.status === "succeeded" || job.status === "failed") {
      return job;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new Error("Retraining job timed out while polling status");
}

const retrainModelBtn = document.getElementById("retrainModelBtn");
retrainModelBtn?.addEventListener("click", async () => {
  retrainModelBtn.disabled = true;
  const notice = document.getElementById("retrainNotice");
  try {
    if (notice) notice.textContent = "Enqueuing retraining job...";
    const queued = await api("/api/v1/model/retrain", { method: "POST", body: JSON.stringify({}) });
    if (notice) notice.textContent = `Job ${queued.job_id} queued — polling status...`;
    const job = await pollJobUntilDone(queued.job_id);
    if (job.status === "failed") {
      throw new Error(job.error_message || "Retraining job failed");
    }
    const result = job.result || {};
    const cvAcc = Number(result.model_stats?.cv_accuracy || 0) * 100;
    if (notice) {
      notice.textContent = `Retrained! Incorporated ${result.newly_incorporated ?? 0} new feedback samples. CV Accuracy: ${cvAcc.toFixed(1)}%`;
    }
    await loadAnalytics();
    showToast("Intent model retrained successfully.", "success");
  } catch (err) {
    if (notice) notice.textContent = err.message || "Retraining failed.";
    showToast(err.message || "Failed to retrain intent model", "error");
  } finally {
    retrainModelBtn.disabled = false;
  }
});

function updateBadge(badgeId, count) {
  const badge = document.getElementById(badgeId);
  if (!badge) return;
  if (count > 0) {
    badge.textContent = count;
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }
}

async function refreshBadges() {
  if (!getApiKey()) {
    hideBadges();
    return;
  }
  try {
    const data = await api("/api/v1/analytics");
    updateBadge("handoffBadge", Number(data?.summary?.pending_handoffs || 0));
    updateBadge("proactiveBadge", Number(data?.summary?.proactive_outreach_count || 0));
  } catch (err) {
    if (err.status !== 403) return;
    try {
      const [hoData, prData] = await Promise.all([
        api("/api/v1/handoffs?status=pending&limit=1"),
        api("/api/v1/proactive/alerts?limit=1"),
      ]);
      updateBadge("handoffBadge", Number(hoData?.total || 0));
      updateBadge("proactiveBadge", Number(prData?.total || 0));
    } catch (_) {
      hideBadges();
    }
  }
}

// --- Threshold Slider & Demo Reset ---
function syncThresholdUI(val) {
  const num = Number(val).toFixed(2);
  document.getElementById("thresholdSlider").value = num;
  document.getElementById("thresholdSliderVal").textContent = num;
  document.getElementById("confThresholdText").textContent = num;
  document.getElementById("confThresholdMarker").style.left = `${Math.round(Number(num) * 100)}%`;
}

const thresholdSliderEl = document.getElementById("thresholdSlider");
thresholdSliderEl?.addEventListener("input", (e) => {
  syncThresholdUI(e.target.value);
});

thresholdSliderEl?.addEventListener("change", async (e) => {
  thresholdSliderEl.disabled = true;
  try {
    const res = await api("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify({ confidence_threshold: Number(e.target.value) }),
    });
    syncThresholdUI(res.confidence_threshold);
    showToast(`Escalation threshold updated to ${Number(res.confidence_threshold).toFixed(2)}.`, "info");
  } catch (err) {
    showToast(err.message || "Failed to update escalation threshold", "error");
    await syncHealthSettings();
  } finally {
    thresholdSliderEl.disabled = false;
  }
});

const resetDemoBtn = document.getElementById("resetDemoBtn");
resetDemoBtn?.addEventListener("click", async () => {
  resetDemoBtn.disabled = true;
  try {
    await api("/api/v1/demo/reset", { method: "POST", body: JSON.stringify({}) });
    state.activeHandoffId = null;
    resetConversationView();
    await loadCustomers();
    await loadHandoffs();
    await loadProactiveAlerts();
    await refreshBadges();
    showToast("Demo data reset to clean initial state.", "info");
  } catch (err) {
    showToast(err.message || "Failed to reset demo data", "error");
  } finally {
    resetDemoBtn.disabled = false;
    await syncAdminSettings();
  }
});

// --- Real-Time SSE Stream (fetch + ReadableStream) ---
function setSSEStatus(label, variant) {
  const pill = document.getElementById("sseStatusPill");
  if (!pill) return;
  pill.className = `pill ${variant} status-live`;
  const span = pill.querySelector(".sse-label");
  if (span) span.textContent = label;
}

function hideBadges() {
  const hoBadge = document.getElementById("handoffBadge");
  const prBadge = document.getElementById("proactiveBadge");
  if (hoBadge) hoBadge.classList.add("hidden");
  if (prBadge) prBadge.classList.add("hidden");
}

function renderUnauthenticatedState() {
  const select = document.getElementById("customerSelect");
  if (select) {
    select.innerHTML = `<option value="">Connect with an API key first</option>`;
    select.value = "";
  }
  const profileBox = document.getElementById("customerProfileBox");
  if (profileBox) {
    profileBox.innerHTML = `<div class="muted" style="padding:6px 2px;">Enter your API key in the top bar and click <strong>Connect</strong> to load customer context.</div>`;
  }
  const recordsBox = document.getElementById("customerRecordsBox");
  if (recordsBox) {
    recordsBox.innerHTML = `<div class="muted" style="padding:6px 2px;">Records require an authenticated session.</div>`;
  }
  const convList = document.getElementById("customerConversationsList");
  if (convList) {
    convList.innerHTML = `<div class="muted" style="padding:6px 2px;">Connect with an API key to view conversations.</div>`;
  }
  const prevList = document.getElementById("prevInteractionsList");
  if (prevList) prevList.innerHTML = "";
  const banner = document.getElementById("proactiveBanner");
  if (banner) banner.classList.add("hidden");
  hideBadges();
}

function disconnectSSE() {
  if (sseReconnectTimer) {
    clearTimeout(sseReconnectTimer);
    sseReconnectTimer = null;
  }
  if (sseController) {
    sseController.abort();
    sseController = null;
  }
}

function scheduleSSEReconnect() {
  if (!getApiKey()) {
    setSSEStatus("API Key Needed", "warning");
    return;
  }
  setSSEStatus("Reconnecting SSE", "warning");
  if (sseReconnectTimer) clearTimeout(sseReconnectTimer);
  sseReconnectTimer = setTimeout(() => {
    sseReconnectTimer = null;
    connectSSE();
  }, 3000);
}

async function dispatchSSEEvent(eventName, dataText) {
  if (eventName === "connected") {
    setSSEStatus("Live SSE", "success");
    return;
  }
  let payload = {};
  if (dataText) {
    try {
      payload = JSON.parse(dataText);
    } catch (_) {
      payload = {};
    }
  }
  if (eventName === "chat_message") {
    try {
      if (state.activeConversationId && payload.conversation_id === state.activeConversationId) {
        const convData = await api(`/api/v1/conversations/${encodeURIComponent(state.activeConversationId)}`);
        renderConversationMessages(convData.conversation.messages);
        const showSurvey = convData.conversation.messages.some((m) => m.metadata && m.metadata.trigger_survey);
        document.getElementById("surveyCard").classList.toggle("hidden", !showSurvey);
        document.getElementById("statusPill").textContent = `Status: ${convData.conversation.status}`;
      }
      await refreshBadges();
    } catch (err) {
      showToast(err.message || "Failed to refresh conversation from stream", "error");
    }
    return;
  }
  if (eventName === "handoff_updated") {
    try {
      await loadHandoffs();
      await refreshBadges();
    } catch (err) {
      showToast(err.message || "Failed to refresh handoffs from stream", "error");
    }
    return;
  }
  if (eventName === "proactive_alert") {
    try {
      await loadProactiveAlerts();
      await refreshActiveCustomerContext();
      await refreshBadges();
    } catch (err) {
      showToast(err.message || "Failed to refresh proactive alerts from stream", "error");
    }
    return;
  }
  if (eventName === "threshold_updated") {
    if (payload.confidence_threshold !== undefined && payload.confidence_threshold !== null) {
      syncThresholdUI(payload.confidence_threshold);
    }
  }
}

function parseAndDispatchSSEFrame(rawFrame) {
  if (!rawFrame) return;
  const lines = rawFrame.replaceAll("\r\n", "\n").split("\n");
  let eventName = "message";
  const dataLines = [];
  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim() || "message";
    } else if (line.startsWith("data:")) {
      const val = line.slice(5);
      dataLines.push(val.startsWith(" ") ? val.slice(1) : val);
    }
  }
  if (!dataLines.length) return;
  dispatchSSEEvent(eventName, dataLines.join("\n"));
}

async function connectSSE() {
  disconnectSSE();
  const apiKey = getApiKey();
  if (!apiKey) {
    setSSEStatus("API Key Needed", "warning");
    return;
  }
  const controller = new AbortController();
  sseController = controller;
  try {
    const res = await fetch("/api/v1/stream", {
      headers: { "X-API-Key": apiKey, Accept: "text/event-stream" },
      signal: controller.signal,
    });
    if (!res.ok || !res.body) {
      if (res.status === 401 || res.status === 403) {
        setSSEStatus("SSE Auth Error", "danger");
        return;
      }
      throw new Error(`SSE HTTP ${res.status}`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode().replaceAll("\r\n", "\n");
        if (buffer.trim()) parseAndDispatchSSEFrame(buffer);
        break;
      }
      buffer += decoder.decode(value, { stream: true }).replaceAll("\r\n", "\n");
      let sepIdx = buffer.indexOf("\n\n");
      while (sepIdx !== -1) {
        const rawFrame = buffer.slice(0, sepIdx);
        buffer = buffer.slice(sepIdx + 2);
        parseAndDispatchSSEFrame(rawFrame);
        sepIdx = buffer.indexOf("\n\n");
      }
    }
    if (!controller.signal.aborted) {
      scheduleSSEReconnect();
    }
  } catch (err) {
    if (err.name !== "AbortError" && !controller.signal.aborted) {
      scheduleSSEReconnect();
    }
  }
}

async function syncHealthSettings() {
  try {
    const health = await api("/api/v1/health", { skipAuth: true });
    if (health && health.confidence_threshold !== undefined && health.confidence_threshold !== null) {
      syncThresholdUI(health.confidence_threshold);
    }
    return health;
  } catch (_) {
    return null;
  }
}

async function syncAdminSettings() {
  if (!getApiKey()) return;
  const resetBtn = document.getElementById("resetDemoBtn");
  try {
    const settingsData = await api("/api/v1/settings");
    if (settingsData.confidence_threshold !== undefined && settingsData.confidence_threshold !== null) {
      syncThresholdUI(settingsData.confidence_threshold);
    }
    if (resetBtn) {
      const enabled = Boolean(settingsData.enable_demo_endpoints);
      resetBtn.disabled = !enabled;
      resetBtn.title = enabled
        ? "Reset demo conversations, handoffs, and alerts"
        : "Demo endpoints are disabled (ENABLE_DEMO_ENDPOINTS=false)";
    }
  } catch (_) {
    if (resetBtn) {
      resetBtn.disabled = false;
      resetBtn.title = "Admin key required to reset demo data";
    }
  }
}

async function bootstrapAuthenticatedDashboard() {
  if (!getApiKey()) {
    setSSEStatus("API Key Needed", "warning");
    renderUnauthenticatedState();
    return false;
  }
  const loaded = await loadCustomers();
  await refreshBadges();
  await syncAdminSettings();
  connectSSE();
  return loaded;
}

async function handleSaveApiKey() {
  const input = document.getElementById("apiKeyInput");
  const key = (input?.value || "").trim();
  if (!key) {
    showToast("Please enter an API key first.", "error");
    return;
  }
  setApiKey(key);
  state.activeCustomerId = null;
  state.activeHandoffId = null;
  resetConversationView();
  const ok = await bootstrapAuthenticatedDashboard();
  if (ok) {
    showToast("API key connected.", "success");
  }
}

document.getElementById("saveApiKeyBtn")?.addEventListener("click", handleSaveApiKey);
document.getElementById("apiKeyInput")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    handleSaveApiKey();
  }
});
document.getElementById("clearApiKeyBtn")?.addEventListener("click", () => {
  clearApiKey();
  disconnectSSE();
  state.customers = [];
  state.handoffs = [];
  state.activeCustomerId = null;
  state.activeHandoffId = null;
  resetConversationView();
  renderUnauthenticatedState();
  setSSEStatus("API Key Needed", "warning");
  const resetBtn = document.getElementById("resetDemoBtn");
  if (resetBtn) {
    resetBtn.disabled = false;
    resetBtn.title = "";
  }
  showToast("API key cleared.", "info");
});

// --- Delegated Event Listeners (XSS-safe data-* dispatch) ---
["proactiveBanner", "customerConversationsList", "proactiveAlertsList"].forEach((id) => {
  document.getElementById(id)?.addEventListener("click", (e) => {
    const btn = e.target.closest('[data-action="open-conversation"]');
    if (btn?.dataset.convId) {
      openConversation(btn.dataset.convId);
    }
  });
});

const handoffListEl = document.getElementById("handoffList");
handoffListEl?.addEventListener("click", (e) => {
  const item = e.target.closest('[data-action="select-handoff"]');
  if (item?.dataset.handoffId) {
    selectHandoff(item.dataset.handoffId);
  }
});
handoffListEl?.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const item = e.target.closest('[data-action="select-handoff"]');
  if (item?.dataset.handoffId) {
    e.preventDefault();
    selectHandoff(item.dataset.handoffId);
  }
});

// Init
(async function init() {
  syncApiKeyInput();
  await syncHealthSettings();
  if (getApiKey()) {
    await bootstrapAuthenticatedDashboard();
  } else {
    setSSEStatus("API Key Needed", "warning");
    renderUnauthenticatedState();
  }
  const initialHash = window.location.hash.replace("#", "");
  if (["chat", "handoff", "proactive", "analytics"].includes(initialHash)) {
    activateTab(initialHash, false);
  }
})();

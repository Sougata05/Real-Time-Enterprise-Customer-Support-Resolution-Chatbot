const state = {
  customers: [],
  activeCustomerId: null,
  activeConversationId: null,
  selectedStar: 5,
  handoffs: [],
  activeHandoffId: null,
  pollTimer: null,
};

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "API request failed");
  return data;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

// --- Tabs ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");

    if (btn.dataset.tab === "handoff") loadHandoffs();
    if (btn.dataset.tab === "proactive") loadProactiveAlerts();
    if (btn.dataset.tab === "analytics") loadAnalytics();
  });
});

// --- Customer Context ---
async function loadCustomers() {
  const data = await api("/api/customers");
  state.customers = data.customers;
  const select = document.getElementById("customerSelect");
  select.innerHTML = state.customers
    .map(
      (c) =>
        `<option value="${c.customer_id}">${escapeHtml(c.name)} (${escapeHtml(c.industry.toUpperCase())} • ${escapeHtml(c.tier)})</option>`
    )
    .join("");

  if (!state.activeCustomerId && state.customers.length) {
    state.activeCustomerId = state.customers[0].customer_id;
  }
  select.value = state.activeCustomerId;
  await refreshActiveCustomerContext();
}

function formatINR(amount) {
  return "₹" + Number(amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

async function refreshActiveCustomerContext() {
  if (!state.activeCustomerId) return;
  const data = await api(`/api/customers/${state.activeCustomerId}`);
  const c = data.customer;

  document.getElementById("industryPill").textContent = c.industry.toUpperCase();
  document.getElementById("customerProfileBox").innerHTML = `
    <div><strong>${escapeHtml(c.name)}</strong> • <span class="muted">${escapeHtml(c.email)}</span></div>
    <div class="muted">Tier: ${escapeHtml(c.tier)} | LTV: ₹${Number(c.lifetime_value).toLocaleString("en-IN")} | Pref Lang: ${escapeHtml(c.preferred_language.toUpperCase())}</div>
  `;

  document.getElementById("customerRecordsBox").innerHTML = c.records
    .map(
      (r) => `
      <div class="record-item">
        <div><strong>${escapeHtml(r.record_id)}</strong> — ${escapeHtml(r.title)}</div>
        <div class="muted">Status: <strong>${escapeHtml(r.status)}</strong> | ${formatINR(r.amount)}</div>
        <div class="muted">${escapeHtml(r.eta)}</div>
      </div>`
    )
    .join("");

  document.getElementById("prevInteractionsList").innerHTML = c.previous_interactions
    .map((item) => `<li>${escapeHtml(item)}</li>`)
    .join("");

  // Show proactive banner if customer has proactive alerts
  const banner = document.getElementById("proactiveBanner");
  if (data.proactive_alerts && data.proactive_alerts.length > 0) {
    const latest = data.proactive_alerts[0];
    banner.classList.remove("hidden");
    banner.innerHTML = `
      <div><strong>Proactive Alert (${escapeHtml(latest.issue_type)}):</strong> ${escapeHtml(latest.outreach_message)}</div>
      <button class="btn small primary" onclick="openConversation('${latest.conversation_id}')">Open Proactive Chat</button>
    `;
  } else {
    banner.classList.add("hidden");
  }
}

document.getElementById("customerSelect").addEventListener("change", async (e) => {
  state.activeCustomerId = e.target.value;
  resetConversationView();
  await refreshActiveCustomerContext();
});

function resetConversationView() {
  state.activeConversationId = null;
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
  document.getElementById("chatMessages").innerHTML = `
    <div class="empty-state">
      Select a customer or click a test scenario above, or type in any supported language (EN, HI, BN, ES, FR, DE, PT).
    </div>`;
}

document.getElementById("newConvBtn").addEventListener("click", resetConversationView);

window.openConversation = async function (conversationId) {
  // Switch back to chat tab if called from Proactive tab
  document.querySelector('.tab-btn[data-tab="chat"]').click();
  const data = await api(`/api/conversations/${conversationId}`);
  const conv = data.conversation;
  state.activeCustomerId = conv.customer_id;
  document.getElementById("customerSelect").value = conv.customer_id;
  await refreshActiveCustomerContext();

  state.activeConversationId = conv.conversation_id;
  renderConversationMessages(conv.messages);
  document.getElementById("chatTitle").textContent = `Session ${conv.conversation_id}`;
  document.getElementById("langPill").textContent = `Lang: ${conv.detected_language.toUpperCase()}`;
  document.getElementById("statusPill").textContent = `Status: ${conv.status}`;

  const showSurvey = conv.messages.some((m) => m.metadata && m.metadata.trigger_survey);
  document.getElementById("surveyCard").classList.toggle("hidden", !showSurvey);
};

function renderConversationMessages(messages) {
  const container = document.getElementById("chatMessages");
  if (!messages || !messages.length) {
    container.innerHTML = `<div class="empty-state">No messages yet.</div>`;
    return;
  }
  container.innerHTML = messages
    .map((m) => {
      const label =
        m.sender === "customer"
          ? "Customer"
          : m.sender === "human_agent"
          ? `Human Agent (${escapeHtml((m.metadata && m.metadata.agent_name) || "Specialist")})`
          : "ResolveAI Bot";
      const meta = `${label} • ${escapeHtml(m.language.toUpperCase())}${
        m.tone_used ? ` • tone: ${escapeHtml(m.tone_used)}` : ""
      }`;
      return `
        <div class="msg-bubble ${escapeHtml(m.sender)}">
          <div class="msg-meta">${meta}</div>
          <div>${escapeHtml(m.text)}</div>
        </div>
      `;
    })
    .join("");
  container.scrollTop = container.scrollHeight;
}

async function sendCustomerMessage(text) {
  if (!text.trim()) return;
  const res = await api("/api/chat", {
    method: "POST",
    body: JSON.stringify({
      customer_id: state.activeCustomerId,
      conversation_id: state.activeConversationId,
      message: text,
    }),
  });

  state.activeConversationId = res.conversation_id;
  const convData = await api(`/api/conversations/${res.conversation_id}`);
  renderConversationMessages(convData.conversation.messages);
  await refreshActiveCustomerContext();

  // Update header pills & confidence meter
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

  // Telemetry panel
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

  // Survey prompt
  document.getElementById("surveyCard").classList.toggle("hidden", !res.trigger_survey);

  await refreshBadges();
}

function renderSparkline(scores) {
  const box = document.getElementById("sentimentSparkline");
  if (!scores || !scores.length) {
    box.innerHTML = `<div class="muted" style="text-align:center;padding:12px 0;">Awaiting turns</div>`;
    return;
  }
  const w = 240;
  const h = 44;
  const pad = 6;
  const pts = scores.length === 1 ? [scores[0], scores[0]] : scores;
  const coords = pts.map((s, idx) => {
    const x = pad + (idx / (pts.length - 1)) * (w - pad * 2);
    const y = pad + ((1 - Math.max(-1, Math.min(1, s))) / 2) * (h - pad * 2);
    return [x, y, s];
  });
  const path = coords.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const last = coords[coords.length - 1][2];
  const color = last >= 0.15 ? "#2dd4bf" : last <= -0.25 ? "#f87171" : "#fbbf24";
  const dots = coords.map((p) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.2" fill="${color}" />`).join("");
  box.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}">
      <line x1="${pad}" y1="${h / 2}" x2="${w - pad}" y2="${h / 2}" stroke="#283558" stroke-dasharray="3 3" />
      <path d="${path}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" />
      ${dots}
    </svg>
  `;
}

function renderBarRow(label, value, pct, variant = "") {
  const safePct = Math.max(0, Math.min(100, Math.round(pct)));
  return `
    <div class="bar-row">
      <div class="bar-row-head"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>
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
    renderBarRow("Intent Certainty", `${Math.round((b.intent_certainty || 0) * 100)}%`, (b.intent_certainty || 0) * 100),
    renderBarRow("RAG Policy Match", `${Math.round((b.rag_similarity || 0) * 100)}%`, (b.rag_similarity || 0) * 100),
    renderBarRow("Context Grounding", `${Math.round((b.context_grounding || 0) * 100)}%`, (b.context_grounding || 0) * 100),
    renderBarRow("Risk/Anger Penalty", `-${Math.round((b.penalty_applied || 0) * 100)}%`, (b.penalty_applied || 0) * 100, b.penalty_applied > 0 ? "danger" : ""),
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
    const targetCustomer = chip.dataset.customer;
    if (targetCustomer !== state.activeCustomerId) {
      state.activeCustomerId = targetCustomer;
      document.getElementById("customerSelect").value = targetCustomer;
      resetConversationView();
      await refreshActiveCustomerContext();
    } else if (state.activeConversationId) {
      resetConversationView();
    }
    await sendCustomerMessage(chip.dataset.msg);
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

document.getElementById("submitSurveyBtn").addEventListener("click", async () => {
  if (!state.activeConversationId) return;
  const resolved = document.getElementById("resolvedConfirm").checked;
  const comment = document.getElementById("surveyComment").value.trim();
  await api("/api/surveys", {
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
  alert("Thank you! Survey recorded and queued for model improvement.");
});

// --- Live Agent Handoff Workbench ---
async function loadHandoffs() {
  const data = await api("/api/handoffs");
  state.handoffs = data.handoffs;
  const list = document.getElementById("handoffList");

  if (!state.handoffs.length) {
    list.innerHTML = `<div class="empty-state">No escalated conversations yet.</div>`;
    document.getElementById("handoffDetailEmpty").classList.remove("hidden");
    document.getElementById("handoffDetailContent").classList.add("hidden");
    return;
  }

  list.innerHTML = state.handoffs
    .map(
      (h) => `
      <div class="queue-item ${h.handoff_id === state.activeHandoffId ? "active" : ""}" data-handoff-id="${h.handoff_id}" onclick="selectHandoff('${h.handoff_id}')">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong>${escapeHtml(h.customer_profile.name)}</strong>
          <span class="pill ${h.priority === "critical" ? "danger" : "warning"}">${escapeHtml(h.priority.toUpperCase())}</span>
        </div>
        <div class="muted">${escapeHtml(h.issue_classification)}</div>
        <div class="muted">Conf: ${(h.confidence_score * 100).toFixed(0)}% • Status: <strong>${escapeHtml(h.status)}</strong></div>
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
    <ul class="history-list" style="margin-top:6px;">
      ${(cp.records || []).map((r) => `<li>${escapeHtml(r.record_id)}: ${escapeHtml(r.title)} (${escapeHtml(r.status)})</li>`).join("")}
    </ul>
  `;

  document.getElementById("hoClassification").innerHTML = `
    <div><strong>Issue:</strong> ${escapeHtml(h.issue_classification)}</div>
    <div><strong>Confidence:</strong> ${(h.confidence_score * 100).toFixed(0)}%</div>
    <div><strong>Sentiment Trend:</strong> ${escapeHtml(h.sentiment_summary.trajectory)} (Peak Anger: ${h.sentiment_summary.peak_anger})</div>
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

document.getElementById("claimHandoffBtn").addEventListener("click", async () => {
  if (!state.activeHandoffId) return;
  const agent = document.getElementById("agentNameInput").value.trim();
  await api(`/api/handoffs/${state.activeHandoffId}/claim`, {
    method: "POST",
    body: JSON.stringify({ agent_name: agent }),
  });
  await loadHandoffs();
  await refreshBadges();
});

async function sendHumanReply(resolveTicket) {
  if (!state.activeHandoffId) return;
  const agent = document.getElementById("agentNameInput").value.trim();
  const reply = document.getElementById("agentReplyInput").value.trim();
  if (!reply) return;

  await api(`/api/handoffs/${state.activeHandoffId}/reply`, {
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

  // If the customer chat is currently viewing this conversation, refresh it too
  if (state.activeConversationId) {
    const convData = await api(`/api/conversations/${state.activeConversationId}`);
    renderConversationMessages(convData.conversation.messages);
    const showSurvey = convData.conversation.messages.some((m) => m.metadata && m.metadata.trigger_survey);
    document.getElementById("surveyCard").classList.toggle("hidden", !showSurvey);
    document.getElementById("statusPill").textContent = `Status: ${convData.conversation.status}`;
  }
}

document.getElementById("sendAgentReplyBtn").addEventListener("click", () => sendHumanReply(false));
document.getElementById("resolveAgentTicketBtn").addEventListener("click", () => sendHumanReply(true));

// --- Proactive Outreach ---
async function loadProactiveAlerts() {
  const data = await api("/api/proactive/alerts");
  const container = document.getElementById("proactiveAlertsList");
  if (!data.alerts.length) {
    container.innerHTML = `<div class="empty-state">No proactive outreach alerts yet. Click "Scan Operational Telemetry" to detect delayed shipments, failed payments, and tower degradations.</div>`;
    return;
  }
  container.innerHTML = data.alerts
    .map(
      (a) => `
      <div class="subcard">
        <div class="card-header">
          <strong>${escapeHtml(a.customer_id)} • ${escapeHtml(a.issue_type)}</strong>
          <span class="pill ${a.severity === "high" ? "danger" : "warning"}">${escapeHtml(a.severity.toUpperCase())}</span>
        </div>
        <div class="muted">Record: ${escapeHtml(a.record_id)} • Lang: ${escapeHtml(a.language.toUpperCase())}</div>
        <p style="font-size:13px; margin:8px 0;">${escapeHtml(a.outreach_message)}</p>
        <button class="btn small primary" onclick="openConversation('${a.conversation_id}')">Open Customer Chat</button>
      </div>`
    )
    .join("");
}

document.getElementById("scanProactiveBtn").addEventListener("click", async () => {
  await api("/api/proactive/scan", { method: "POST", body: JSON.stringify({}) });
  await loadProactiveAlerts();
  await refreshActiveCustomerContext();
  await refreshBadges();
});

// --- Analytics & Model Lab ---
async function loadAnalytics() {
  const data = await api("/api/analytics");
  const s = data.summary;
  document.getElementById("kpiRow").innerHTML = `
    <div class="kpi-card"><div class="muted">Total Conversations</div><div class="kpi-num">${s.total_conversations}</div></div>
    <div class="kpi-card"><div class="muted">Autonomous Resolution Rate</div><div class="kpi-num">${s.autonomous_resolution_rate}%</div></div>
    <div class="kpi-card"><div class="muted">Pending Agent Handoffs</div><div class="kpi-num">${s.pending_handoffs}</div></div>
    <div class="kpi-card"><div class="muted">Proactive Alerts Sent</div><div class="kpi-num">${s.proactive_outreach_count}</div></div>
    <div class="kpi-card"><div class="muted">Average CSAT</div><div class="kpi-num">${s.avg_csat !== null ? s.avg_csat + " / 5" : "—"}</div></div>
  `;

  const m = data.model_stats || {};
  document.getElementById("modelStatsBox").innerHTML = [
    renderBarRow("Training Accuracy", `${((m.train_accuracy || 0) * 100).toFixed(1)}%`, (m.train_accuracy || 0) * 100),
    renderBarRow("Cross-Validation Accuracy", `${((m.cv_accuracy || 0) * 100).toFixed(1)}%`, (m.cv_accuracy || 0) * 100),
    renderBarRow("Total Historical + Feedback Samples", `${m.total_samples || 0} (${m.feedback_samples_incorporated || 0} from CSAT)`, Math.min(100, (m.total_samples || 0))),
    renderBarRow("Active Escalation Threshold", `${((data.confidence_threshold || 0.65) * 100).toFixed(0)}%`, (data.confidence_threshold || 0.65) * 100, "warning"),
  ].join("");

  const totalConv = Math.max(1, s.total_conversations);
  const langBars = Object.entries(s.languages || {})
    .map(([lang, cnt]) => renderBarRow(`Lang: ${lang.toUpperCase()}`, `${cnt}`, (cnt / totalConv) * 100))
    .join("");
  const indBars = Object.entries(s.industries || {})
    .map(([ind, cnt]) => renderBarRow(`Industry: ${ind.toUpperCase()}`, `${cnt}`, (cnt / totalConv) * 100))
    .join("");

  document.getElementById("distributionBox").innerHTML = [
    renderBarRow("Autonomous Resolution Rate", `${s.autonomous_resolution_rate}%`, s.autonomous_resolution_rate),
    langBars || `<div class="muted">No conversations recorded yet.</div>`,
    indBars,
  ].join("");

  const fbBox = document.getElementById("feedbackTableBox");
  if (!data.feedback_records.length) {
    fbBox.innerHTML = `<div class="empty-state">Complete a chat and submit a CSAT survey to populate the continuous learning queue.</div>`;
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
}

document.getElementById("retrainModelBtn").addEventListener("click", async () => {
  const res = await api("/api/model/retrain", { method: "POST", body: JSON.stringify({}) });
  document.getElementById("retrainNotice").textContent = `Retrained! Incorporated ${res.newly_incorporated} new feedback samples. CV Accuracy: ${(res.model_stats.cv_accuracy * 100).toFixed(1)}%`;
  await loadAnalytics();
});

async function refreshBadges() {
  try {
    const data = await api("/api/analytics");
    const hoBadge = document.getElementById("handoffBadge");
    const prBadge = document.getElementById("proactiveBadge");
    if (data.summary.pending_handoffs > 0) {
      hoBadge.textContent = data.summary.pending_handoffs;
      hoBadge.classList.remove("hidden");
    } else {
      hoBadge.classList.add("hidden");
    }
    if (data.summary.proactive_outreach_count > 0) {
      prBadge.textContent = data.summary.proactive_outreach_count;
      prBadge.classList.remove("hidden");
    } else {
      prBadge.classList.add("hidden");
    }
  } catch (_) {}
}

// --- Threshold Slider & Demo Reset ---
function syncThresholdUI(val) {
  const num = Number(val).toFixed(2);
  document.getElementById("thresholdSlider").value = num;
  document.getElementById("thresholdSliderVal").textContent = num;
  document.getElementById("confThresholdText").textContent = num;
  document.getElementById("confThresholdMarker").style.left = `${Math.round(Number(num) * 100)}%`;
}

document.getElementById("thresholdSlider").addEventListener("input", (e) => {
  syncThresholdUI(e.target.value);
});

document.getElementById("thresholdSlider").addEventListener("change", async (e) => {
  const res = await api("/api/settings/threshold", {
    method: "POST",
    body: JSON.stringify({ confidence_threshold: Number(e.target.value) }),
  });
  syncThresholdUI(res.confidence_threshold);
});

document.getElementById("resetDemoBtn").addEventListener("click", async () => {
  await api("/api/demo/reset", { method: "POST", body: JSON.stringify({}) });
  state.activeHandoffId = null;
  resetConversationView();
  await loadCustomers();
  await loadHandoffs();
  await loadProactiveAlerts();
  await refreshBadges();
});

// --- Real-Time SSE Stream ---
function connectSSE() {
  const pill = document.getElementById("sseStatusPill");
  const evt = new EventSource("/api/stream");

  evt.addEventListener("connected", () => {
    pill.textContent = "● Live SSE";
    pill.className = "pill success";
  });

  evt.addEventListener("chat_message", async (e) => {
    const payload = JSON.parse(e.data);
    if (state.activeConversationId && payload.conversation_id === state.activeConversationId) {
      const convData = await api(`/api/conversations/${state.activeConversationId}`);
      renderConversationMessages(convData.conversation.messages);
      const showSurvey = convData.conversation.messages.some((m) => m.metadata && m.metadata.trigger_survey);
      document.getElementById("surveyCard").classList.toggle("hidden", !showSurvey);
      document.getElementById("statusPill").textContent = `Status: ${convData.conversation.status}`;
    }
    await refreshBadges();
  });

  evt.addEventListener("handoff_updated", async () => {
    await loadHandoffs();
    await refreshBadges();
  });

  evt.addEventListener("proactive_alert", async () => {
    await loadProactiveAlerts();
    await refreshActiveCustomerContext();
    await refreshBadges();
  });

  evt.addEventListener("threshold_updated", (e) => {
    const payload = JSON.parse(e.data);
    syncThresholdUI(payload.confidence_threshold);
  });

  evt.onerror = () => {
    pill.textContent = "○ Reconnecting SSE";
    pill.className = "pill warning";
  };
}

// Init
(async function init() {
  await loadCustomers();
  await refreshBadges();
  connectSSE();
})();

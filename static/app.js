const state = { opportunities: [], current: null, partnerSessionId: null };
const $ = (selector) => document.querySelector(selector);

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`);
  return payload;
}

function money(value) {
  if (!value) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", maximumFractionDigits: 0,
  }).format(value);
}

function initials(name) {
  return name.split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase();
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function renderRows() {
  const rows = $("#opportunityRows");
  rows.replaceChildren();
  state.opportunities.forEach((opportunity) => {
    const score = opportunity.analysis.score;
    const low = score < 70;
    const row = document.createElement("tr");
    row.innerHTML = `
      <td><div class="opp-name"><span class="opp-avatar">${escapeHtml(initials(opportunity.customerName))}</span><span class="opp-copy"><strong>${escapeHtml(opportunity.customerName)}</strong><small>${escapeHtml(opportunity.title)}</small></span></div></td>
      <td><span class="stage-pill">${escapeHtml(opportunity.stage || "Unspecified")}</span></td>
      <td class="money">${money(opportunity.estimatedMonthlyRevenue)}</td>
      <td><div class="readiness ${low ? "low" : ""}"><span class="readiness-bar"><i style="width:${score}%"></i></span>${score}</div></td>
      <td><button class="open-deal" type="button" data-open="${escapeHtml(opportunity.id)}">Review</button></td>`;
    rows.append(row);
  });
  rows.querySelectorAll("[data-open]").forEach((button) => {
    button.addEventListener("click", () => openDeal(button.dataset.open));
  });
}

function renderMetrics() {
  const total = state.opportunities.length;
  const average = total
    ? Math.round(state.opportunities.reduce((sum, item) => sum + item.analysis.score, 0) / total)
    : 0;
  const attention = state.opportunities.filter((item) => item.analysis.score < 80).length;
  const value = state.opportunities.reduce((sum, item) => sum + Number(item.estimatedMonthlyRevenue || 0), 0);
  $("#metricTotal").textContent = total;
  $("#metricAverage").textContent = average;
  $("#metricAttention").textContent = attention;
  $("#metricValue").textContent = money(value);
  $("#recordCount").textContent = `${total} ${total === 1 ? "deal" : "deals"}`;
}

function openDeal(id) {
  const deal = state.opportunities.find((item) => item.id === id);
  if (!deal) return;
  state.current = deal;
  state.partnerSessionId = null;
  $("#dialogTitle").textContent = deal.title;
  $("#dealSummary").textContent = `${deal.customerName} · ${deal.stage || "Stage not set"} · ${money(deal.estimatedMonthlyRevenue)} estimated monthly value`;
  $("#scoreCard").innerHTML = `
    <div class="score-number">${deal.analysis.score}<span> / 100</span></div>
    <div class="score-copy"><strong>${escapeHtml(deal.analysis.status)}</strong><span>${deal.analysis.gaps.length ? `${deal.analysis.gaps.length} gap${deal.analysis.gaps.length === 1 ? "" : "s"} to discuss` : "All readiness checks passed"}</span></div>`;
  $("#checksList").replaceChildren();
  deal.analysis.checks.forEach((check) => {
    const element = document.createElement("div");
    element.className = `check-item ${check.passed ? "" : "missing"}`;
    element.innerHTML = `<span class="check-icon">${check.passed ? "✓" : "!"}</span><span class="check-copy"><strong>${escapeHtml(check.label)} <span style="color:#929b9f;font-weight:500">+${check.weight}</span></strong>${check.suggestion ? `<small>${escapeHtml(check.suggestion)}</small>` : ""}</span>`;
    $("#checksList").append(element);
  });
  $("#agentPrompt").value = `Review Partner Central opportunity ${deal.id} for co-sell readiness. Summarize the opportunity, identify any missing or weak information, and recommend the next best actions. Do not create or update records; return recommendations only.`;
  $("#agentResponse").hidden = true;
  $("#agentResponse").textContent = "";
  $("#agentStatus").textContent = "";
  $("#dealDialog").showModal();
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.setTimeout(() => toast.classList.remove("show"), 2500);
}

async function askAgent() {
  const button = $("#askAgentButton");
  const status = $("#agentStatus");
  const output = $("#agentResponse");
  button.disabled = true;
  status.textContent = "Connecting to AWS Partner Central…";
  output.hidden = true;
  try {
    const result = await request("/api/live", {
      method: "POST",
      body: JSON.stringify({
        message: $("#agentPrompt").value.trim(),
        catalog: $("#catalogSelect").value,
        sessionId: state.partnerSessionId,
      }),
    });
    if (result.sessionId) state.partnerSessionId = result.sessionId;
    output.textContent = result.text || "The Agent returned no text.";
    output.hidden = false;
    status.textContent = result.isError ? "The Agent reported an error." : "Response received from Partner Central Agent.";
  } catch (error) {
    status.textContent = "Could not reach the Partner Central Agent.";
    output.textContent = error.message;
    output.hidden = false;
  } finally {
    button.disabled = false;
  }
}

async function checkConnection() {
  $("#connectionButton").disabled = true;
  $("#connectionCopy").textContent = "Checking credentials and MCP access…";
  try {
    const result = await request("/api/live", {
      method: "POST",
      body: JSON.stringify({
        catalog: "Sandbox",
        message: "Reply with a brief greeting and confirm that the Partner Central Agent is reachable. Do not read or change any records.",
      }),
    });
    $("#connectionCopy").textContent = "Partner Central Agent is reachable. Sandbox test completed.";
    showToast("Partner Central Agent connection succeeded.");
  } catch (error) {
    $("#connectionCopy").textContent = error.message;
    showToast("Could not connect. Check the setup instructions.");
  } finally {
    $("#connectionButton").disabled = false;
  }
}

async function load() {
  try {
    state.opportunities = await request("/api/opportunities");
    renderRows();
    renderMetrics();
  } catch (error) {
    showToast(error.message);
  }
}

document.querySelectorAll("[data-close]").forEach((button) => {
  button.addEventListener("click", () => button.closest("dialog").close());
});
$("#askAgentButton").addEventListener("click", askAgent);
$("#connectionButton").addEventListener("click", checkConnection);
$("#howScoreWorks").addEventListener("click", () => $("#infoDialog").showModal());
$("#reviewAllButton").addEventListener("click", () => {
  const lowest = [...state.opportunities].sort((a, b) => a.analysis.score - b.analysis.score)[0];
  if (lowest) openDeal(lowest.id);
});
$("#dealDialog").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) event.currentTarget.close();
});
$("#infoDialog").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) event.currentTarget.close();
});

load();

const state = {
  cy: null,
  renderedNodeIds: new Set(),
  renderedEdgeIds: new Set(),
};

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function addChatMessage(text, kind = "assistant") {
  const log = document.getElementById("chatLog");
  const el = document.createElement("div");
  el.className = `msg msg-${kind}`;
  el.textContent = text;
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    const txt = await response.text();
    throw new Error(txt || `Request failed: ${response.status}`);
  }
  return response.json();
}

function initGraph() {
  state.cy = cytoscape({
    container: document.getElementById("graph"),
    elements: [],
    style: [
      {
        selector: "node",
        style: {
          label: "data(label)",
          "font-size": 10,
          "text-wrap": "wrap",
          "text-max-width": 100,
          "background-color": "#0ea5e9",
          color: "#0f172a",
          "text-valign": "center",
          "text-halign": "center",
          width: 36,
          height: 36,
          "border-width": 1,
          "border-color": "#e2e8f0",
        },
      },
      { selector: 'node[type="Customer"]', style: { "background-color": "#06b6d4" } },
      { selector: 'node[type="SalesOrder"]', style: { "background-color": "#22c55e" } },
      { selector: 'node[type="Delivery"]', style: { "background-color": "#f59e0b" } },
      { selector: 'node[type="Billing"]', style: { "background-color": "#f97316" } },
      { selector: 'node[type="Payment"]', style: { "background-color": "#ef4444" } },
      { selector: 'node[type="Product"]', style: { "background-color": "#8b5cf6" } },
      { selector: 'node[type="Plant"]', style: { "background-color": "#14b8a6" } },
      {
        selector: "edge",
        style: {
          width: 1.3,
          "line-color": "#94a3b8",
          "target-arrow-color": "#94a3b8",
          "target-arrow-shape": "triangle",
          "curve-style": "bezier",
          label: "data(relationship)",
          "font-size": 8,
          color: "#475569",
        },
      },
      {
        selector: ".highlight",
        style: {
          "border-width": 3,
          "border-color": "#111827",
        },
      },
    ],
    layout: { name: "cose", animate: false, fit: true, padding: 28 },
  });

  state.cy.on("tap", "node", async (evt) => {
    const nodeId = evt.target.id();
    highlightNode(nodeId);
    await showNodeDetail(nodeId);
  });

  state.cy.on("cxttap", "node", async (evt) => {
    const nodeId = evt.target.id();
    await expandNode(nodeId);
  });
}

function highlightNode(nodeId) {
  state.cy.elements().removeClass("highlight");
  const node = state.cy.getElementById(nodeId);
  node.addClass("highlight");
  node.connectedEdges().addClass("highlight");
}

function mergeElements(elements) {
  const toAdd = [];

  for (const el of elements) {
    if (el.group === "nodes") {
      if (!state.renderedNodeIds.has(el.data.id)) {
        state.renderedNodeIds.add(el.data.id);
        toAdd.push(el);
      }
    } else if (el.group === "edges") {
      if (!state.renderedEdgeIds.has(el.data.id)) {
        state.renderedEdgeIds.add(el.data.id);
        toAdd.push(el);
      }
    }
  }

  state.cy.add(toAdd);
  state.cy.layout({ name: "cose", animate: true, fit: true, padding: 28 }).run();
}

function renderNodeDetail(detail) {
  const node = detail.node;
  const incoming = detail.incoming || [];
  const outgoing = detail.outgoing || [];

  const lines = [];
  lines.push(`ID: ${node.id}`);
  lines.push(`Type: ${node.type || "Unknown"}`);
  lines.push(`Label: ${node.label || node.id}`);

  const metadata = Object.entries(node)
    .filter(([k]) => !["id", "type", "label"].includes(k))
    .slice(0, 14)
    .map(([k, v]) => `${k}: ${v}`);

  if (metadata.length) {
    lines.push("\nMetadata:");
    for (const m of metadata) {
      lines.push(`- ${m}`);
    }
  }

  lines.push(`\nIncoming relationships: ${incoming.length}`);
  for (const rel of incoming.slice(0, 8)) {
    lines.push(`- ${rel.fromType} ${rel.from} -> (${rel.relationship || "REL"})`);
  }

  lines.push(`\nOutgoing relationships: ${outgoing.length}`);
  for (const rel of outgoing.slice(0, 8)) {
    lines.push(`- (${rel.relationship || "REL"}) -> ${rel.toType} ${rel.to}`);
  }

  document.getElementById("nodeDetail").textContent = lines.join("\n");
}

async function showNodeDetail(nodeId) {
  const detail = await api(`/api/graph/node/${encodeURIComponent(nodeId)}`);
  renderNodeDetail(detail);
}

async function expandNode(nodeId) {
  const result = await api(`/api/graph/expand/${encodeURIComponent(nodeId)}`);
  mergeElements(result.elements || []);
}

async function loadOverview() {
  const result = await api("/api/graph/overview?max_customers=8");
  state.cy.elements().remove();
  state.renderedNodeIds.clear();
  state.renderedEdgeIds.clear();
  mergeElements(result.elements || []);
}

async function loadStats() {
  const stats = await api("/api/graph/stats");
  const statsEl = document.getElementById("stats");
  statsEl.textContent = `nodes: ${stats.totalNodes} | edges: ${stats.totalEdges}`;
}

async function runSearch() {
  const q = document.getElementById("searchInput").value.trim();
  if (!q) return;
  const result = await api("/api/graph/search", {
    method: "POST",
    body: JSON.stringify({ query: q, limit: 20 }),
  });

  const box = document.getElementById("searchResults");
  box.innerHTML = "";
  if (!result.results?.length) {
    box.textContent = "No nodes found.";
    return;
  }

  for (const item of result.results) {
    const row = document.createElement("div");
    row.className = "search-item";
    row.innerHTML = `<strong>${escapeHtml(item.label)}</strong> <span>(${escapeHtml(item.type)})</span><br /><small>${escapeHtml(item.id)}</small>`;
    row.addEventListener("click", async () => {
      await expandNode(item.id);
      await showNodeDetail(item.id);
      highlightNode(item.id);
    });
    box.appendChild(row);
  }
}

async function submitChat(queryText) {
  const query = queryText.trim();
  if (!query) return;

  addChatMessage(query, "user");

  try {
    const result = await api("/api/query", {
      method: "POST",
      body: JSON.stringify({ query }),
    });

    addChatMessage(result.answer || "No answer produced.", result.error ? "error" : "assistant");

    if (result.sql) {
      addChatMessage(`SQL: ${result.sql}`, "assistant");
    }
  } catch (err) {
    addChatMessage(`Request failed: ${err.message}`, "error");
  }
}

async function loadExampleQueries() {
  try {
    const data = await api("/api/query/examples");
    const wrap = document.getElementById("exampleQueries");
    for (const q of data.queries || []) {
      const pill = document.createElement("button");
      pill.className = "pill";
      pill.textContent = q;
      pill.type = "button";
      pill.addEventListener("click", () => submitChat(q));
      wrap.appendChild(pill);
    }
  } catch (_) {
    // Keep UI usable if examples are unavailable.
  }
}

function wireEvents() {
  document.getElementById("searchBtn").addEventListener("click", runSearch);
  document.getElementById("searchInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      runSearch();
    }
  });

  document.getElementById("overviewBtn").addEventListener("click", loadOverview);
  document.getElementById("resetBtn").addEventListener("click", () => {
    state.cy.fit(state.cy.elements(), 30);
  });

  document.getElementById("chatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("chatInput");
    const value = input.value;
    input.value = "";
    submitChat(value);
  });
}

async function init() {
  initGraph();
  wireEvents();
  await Promise.all([loadStats(), loadOverview(), loadExampleQueries()]);
  addChatMessage("Ask questions about SAP O2C entities. Right-click a node in the graph to expand its neighbors.", "assistant");
}

init().catch((err) => {
  addChatMessage(`Initialization failed: ${err.message}`, "error");
});

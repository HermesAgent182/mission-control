// ── Mission Control Dashboard ──────────────────────────────────────

let tasks = [];
let activityLog = [];
let briefingData = null;
let marketData = null;

// ── Tab Switching ───────────────────────────────────────────────────

document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
        document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
        
        // Load briefing data when switching to that tab
        if (btn.dataset.tab === "briefing") {
            loadBriefing();
        }
    });
});

// ── Briefing & Market Data ─────────────────────────────────────────

async function loadBriefing() {
    briefingData = await api("/api/briefing");
    renderBriefing();
    loadMarket();
    loadWeather();
    loadNews();
    loadStocktwits();
    loadCalendar();
}

async function loadMarket() {
    marketData = await api("/api/market");
    renderMarket();
}

function renderBriefing() {
    if (!briefingData) return;
    
    // Date
    document.getElementById("briefing-date").textContent = briefingData.date;
    
    // Agent status
    const agentEl = document.getElementById("briefing-agent-status");
    const dotEl = agentEl.querySelector(".status-dot");
    const msgEl = document.getElementById("briefing-agent-msg");
    const status = briefingData.agent_status;
    dotEl.className = "status-dot " + (status.status === "busy" ? "busy" : status.status === "thinking" ? "thinking" : "idle");
    msgEl.textContent = status.message || "No active tasks";
    
    // Tasks
    const tasks = briefingData.tasks;
    const inProgressEl = document.getElementById("briefing-in-progress");
    const todoEl = document.getElementById("briefing-todo");
    const doneEl = document.getElementById("briefing-done");
    
    inProgressEl.innerHTML = tasks.in_progress.map(t =>
        `<div class="briefing-task-item ${t.priority}">${escapeHtml(t.title)}</div>`
    ).join("") || '<div style="color:var(--text-muted);font-size:0.78rem;padding:4px 0;">None</div>';
    
    todoEl.innerHTML = tasks.todo.map(t =>
        `<div class="briefing-task-item ${t.priority}">${escapeHtml(t.title)}</div>`
    ).join("") || '<div style="color:var(--text-muted);font-size:0.78rem;padding:4px 0;">None</div>';
    
    doneEl.innerHTML = tasks.done_today.map(t =>
        `<div class="briefing-task-item done">${escapeHtml(t.title)}</div>`
    ).join("") || '<div style="color:var(--text-muted);font-size:0.78rem;padding:4px 0;">None yet</div>';
    
    // Activity
    const activityEl = document.getElementById("briefing-activity");
    if (!briefingData.activity.length) {
        activityEl.innerHTML = '<div style="color:var(--text-muted);font-size:0.78rem;padding:8px 0;">No activity today</div>';
    } else {
        activityEl.innerHTML = briefingData.activity.map(a =>
            `<div class="briefing-activity-item">
                <span class="activity-time">${formatTime(a.timestamp)}</span>
                <span class="activity-msg">${escapeHtml(a.phase)}: ${escapeHtml(a.message)}</span>
            </div>`
        ).join("");
    }
}

function renderMarket() {
    if (!marketData) return;
    const grid = document.getElementById("market-grid");
    grid.innerHTML = marketData.map(m => {
        if (m.error) return `<div class="market-item"><div class="market-symbol">${m.symbol}</div><div class="market-price" style="color:var(--text-muted)">N/A</div></div>`;
        const changeClass = m.change > 0 ? "positive" : m.change < 0 ? "negative" : "neutral";
        const sign = m.change > 0 ? "+" : "";
        return `<div class="market-item">
            <div class="market-symbol">${m.symbol}</div>
            <div class="market-price">$${m.price.toLocaleString()}</div>
            <div class="market-change ${changeClass}">${sign}${m.change} (${sign}${m.change_pct}%)</div>
        </div>`;
    }).join("");
}

// ── API helpers ────────────────────────────────────────────────────

async function api(path, options = {}) {
    const res = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...options,
        body: options.body ? JSON.stringify(options.body) : undefined,
    });
    return res.json();
}

// ── Task CRUD ──────────────────────────────────────────────────────

async function loadTasks() {
    tasks = await api("/api/tasks");
    renderTasks();
}

async function loadActivity() {
    activityLog = await api("/api/activity");
    renderActivity();
}

async function createTask(e) {
    e.preventDefault();
    const data = {
        title: document.getElementById("task-title").value.trim(),
        description: document.getElementById("task-desc").value.trim(),
        assignee: document.getElementById("task-assignee").value,
        priority: document.getElementById("task-priority").value,
        tags: document.getElementById("task-tags").value,
        status: "todo",
        progress: 0,
    };
    await api("/api/tasks", { method: "POST", body: data });
    closeModal();
    loadTasks();
    loadActivity();
}

async function updateTaskStatus(id, status) {
    await api(`/api/tasks/${id}`, {
        method: "PUT",
        body: { status, progress: status === "done" ? 100 : 0 },
    });
    loadTasks();
    loadActivity();
}

async function updateTaskProgress(id, progress) {
    await api(`/api/tasks/${id}`, {
        method: "PUT",
        body: { progress: parseInt(progress) },
    });
    loadTasks();
}

async function deleteTask(id) {
    if (!confirm("Delete this task?")) return;
    await api(`/api/tasks/${id}`, { method: "DELETE" });
    loadTasks();
}

// ── Rendering ──────────────────────────────────────────────────────

function renderTasks() {
    const columns = { todo: [], "in-progress": [], done: [] };
    tasks.forEach(t => { if (columns[t.status]) columns[t.status].push(t); });

    for (const [status, list] of Object.entries(columns)) {
        const container = document.querySelector(`.column-body[data-status="${status}"]`);
        const countEl = document.getElementById(`count-${status === "in-progress" ? "progress" : status}`);
        countEl.textContent = list.length;

        container.innerHTML = list.map(t => `
            <div class="task-card" draggable="true" data-id="${t.id}"
                 ondragstart="onDragStart(event)" ondragend="onDragEnd(event)">
                <div class="priority-bar ${t.priority}"></div>
                <div class="task-actions">
                    <button onclick="updateTaskProgress('${t.id}', 0)" title="Reset">↺</button>
                    <button class="delete" onclick="deleteTask('${t.id}')" title="Delete">✕</button>
                </div>
                <h3>${escapeHtml(t.title)}</h3>
                ${t.description ? `<div class="task-desc">${escapeHtml(t.description)}</div>` : ""}
                <div class="task-meta">
                    ${t.tags && t.tags !== '[]' ? `<span class="task-tag">${escapeHtml(JSON.parse(t.tags).join(", "))}</span>` : ""}
                    <span class="task-assignee">${t.assignee === "agent" ? "🤖 Agent" : t.assignee === "user" ? "👤 Demir" : "📌 Unassigned"}</span>
                </div>
                <div class="task-progress">
                    <div class="progress-bar-bg">
                        <div class="progress-bar-fill" style="width:${t.progress || 0}%"></div>
                    </div>
                    <div class="progress-label">${t.progress || 0}% complete</div>
                </div>
            </div>
        `).join("");
    }
}

function renderActivity() {
    const list = document.getElementById("activity-list");
    if (!activityLog.length) {
        list.innerHTML = '<div style="padding:20px;text-align:center;color:var(--text-muted);font-size:0.85rem;">No activity yet</div>';
        return;
    }
    list.innerHTML = activityLog.map(a => `
        <div class="activity-item">
            <div class="activity-dot phase-${a.phase === "coding" ? "code" : a.phase === "researching" ? "research" : a.phase === "reviewing" ? "review" : "default"}"></div>
            <div class="activity-content">
                <div class="activity-phase">${escapeHtml(a.phase)}</div>
                <div class="activity-msg">${escapeHtml(a.message)}</div>
                <div class="activity-time">${formatTime(a.timestamp)}</div>
            </div>
        </div>
    `).join("");
}

// ── Drag & Drop ────────────────────────────────────────────────────

let draggedId = null;

function onDragStart(e) {
    draggedId = e.target.dataset.id;
    e.target.classList.add("dragging");
    e.dataTransfer.effectAllowed = "move";
}

function onDragEnd(e) {
    e.target.classList.remove("dragging");
    document.querySelectorAll(".kanban-column").forEach(c => c.classList.remove("drag-over"));
    document.querySelectorAll(".column-body").forEach(c => c.classList.remove("drag-target"));
}

document.querySelectorAll(".column-body").forEach(col => {
    col.addEventListener("dragover", e => {
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        col.closest(".kanban-column").classList.add("drag-over");
        col.classList.add("drag-target");
    });

    col.addEventListener("dragleave", e => {
        if (!col.contains(e.relatedTarget)) {
            col.closest(".kanban-column").classList.remove("drag-over");
            col.classList.remove("drag-target");
        }
    });

    col.addEventListener("drop", e => {
        e.preventDefault();
        const status = col.dataset.status;
        col.closest(".kanban-column").classList.remove("drag-over");
        col.classList.remove("drag-target");
        if (draggedId && status) updateTaskStatus(draggedId, status);
    });
});

// ── Modal ──────────────────────────────────────────────────────────

function openModal() {
    document.getElementById("modal").classList.remove("hidden");
    document.getElementById("task-title").focus();
}

function closeModal() {
    document.getElementById("modal").classList.add("hidden");
    document.getElementById("task-form").reset();
}

document.getElementById("add-task-btn").addEventListener("click", openModal);
document.getElementById("modal").addEventListener("click", e => {
    if (e.target === e.currentTarget) closeModal();
});
document.addEventListener("keydown", e => {
    if (e.key === "Escape") closeModal();
});

// ── Agent Status ───────────────────────────────────────────────────

function updateAgentStatus(status) {
    const badge = document.getElementById("status-indicator");
    const text = document.getElementById("status-text");
    const phase = document.getElementById("agent-phase");
    const msg = document.getElementById("agent-message");
    const updated = document.getElementById("agent-updated");

    badge.className = "status-badge " + (status.status === "busy" ? "busy" : status.status === "thinking" ? "thinking" : "idle");
    text.textContent = status.status === "busy" ? "Working" : status.status === "thinking" ? "Thinking" : "Idle";

    phase.textContent = status.phase || "Waiting";
    msg.textContent = status.message || "No active tasks";

    if (status.updated_at) {
        updated.textContent = "Updated " + formatTime(status.updated_at);
    }
}

// ── SSE (Server-Sent Events) ───────────────────────────────────────

function connectSSE() {
    const es = new EventSource("/api/events");

    es.addEventListener("task_updated", e => {
        const data = JSON.parse(e.data);
        const idx = tasks.findIndex(t => t.id === data.id);
        if (idx >= 0) tasks[idx] = data; else tasks.push(data);
        renderTasks();
    });

    es.addEventListener("new_task", e => {
        const data = JSON.parse(e.data);
        // Check if task is already in our list
        const idx = tasks.findIndex(t => t.id === data.id);
        if (idx < 0) {
            tasks.push(data);
            renderTasks();
        }

        // If assigned to agent, show notification
        if (data.assignee === 'agent') {
            showNewTaskNotification(data);
        }
    });

    es.addEventListener("activity_updated", e => {
        const data = JSON.parse(e.data);
        activityLog.unshift(data);
        if (activityLog.length > 50) activityLog.pop();
        renderActivity();
    });

    es.addEventListener("status_updated", e => {
        updateAgentStatus(JSON.parse(e.data));
    });

    es.addEventListener("error", () => {
        console.warn("SSE disconnected, reconnecting...");
    });
}

function showNewTaskNotification(task) {
    // Create a toast notification
    const toast = document.createElement("div");
    toast.className = "toast-notification";
    toast.innerHTML = `
        <div class="toast-content">
            <strong>📋 New task assigned to agent:</strong>
            <div>${escapeHtml(task.title)}</div>
            <button onclick="this.parentElement.parentElement.remove()">Dismiss</button>
        </div>
    `;
    document.body.appendChild(toast);

    // Auto-remove after 10 seconds
    setTimeout(() => {
        if (toast.parentElement) toast.remove();
    }, 10000);
}

// ── Weather Widget ─────────────────────────────────────────────────

async function loadWeather() {
    const el = document.getElementById("weather-widget");
    try {
        const data = await api("/api/weather");
        if (data.error) {
            el.innerHTML = `<div class="weather-error">Error: ${escapeHtml(data.error)}</div>`;
            return;
        }
        const isF = true; // Show Fahrenheit
        const temp = isF ? data.temperature.f : data.temperature.c;
        const feels = isF ? data.feels_like.f : data.feels_like.c;
        const wind = isF ? data.wind.mph : data.wind.kmh;
        el.innerHTML = `
            <div class="weather-main">
                <div class="weather-icon">${data.icon}</div>
                <div>
                    <div class="weather-temp">${temp}°${isF ? 'F' : 'C'}</div>
                    <div class="weather-details">
                        <span>Feels like ${feels}°${isF ? 'F' : 'C'}</span>
                        <span>💧 ${data.humidity}</span>
                        <span>💨 ${wind} mph</span>
                    </div>
                </div>
            </div>
            <div class="weather-city">${data.condition} — ${data.city}</div>
        `;
    } catch (err) {
        el.innerHTML = `<div class="weather-error">Failed to load weather</div>`;
    }
}

// ── News Widget ────────────────────────────────────────────────────

async function loadNews() {
    const el = document.getElementById("news-widget");
    try {
        const feeds = await api("/api/news");
        if (!feeds || feeds.length === 0) {
            el.innerHTML = `<div class="news-error">No news sources available</div>`;
            return;
        }
        el.innerHTML = feeds.map(feed => {
            if (feed.error) {
                return `<div class="news-source">
                    <div class="news-source-header">${escapeHtml(feed.source)} <span class="error">Failed to load</span></div>
                </div>`;
            }
            if (!feed.items || feed.items.length === 0) {
                return `<div class="news-source">
                    <div class="news-source-header">${escapeHtml(feed.source)} <span class="error">No items</span></div>
                </div>`;
            }
            return `<div class="news-source">
                <div class="news-source-header">${escapeHtml(feed.source)}</div>
                ${feed.items.slice(0, 5).map(item => `
                    <div class="news-item">
                        <a href="${escapeHtml(item.link)}" target="_blank" rel="noopener">${escapeHtml(item.title)}</a>
                        ${item.summary ? `<div class="news-summary">${escapeHtml(item.summary)}</div>` : ''}
                        <div class="news-time">${escapeHtml(item.published)}</div>
                    </div>
                `).join('')}
            </div>`;
        }).join('');
    } catch (err) {
        el.innerHTML = `<div class="news-error">Failed to load news</div>`;
    }
}

// ── StockTwits Widget ──────────────────────────────────────────────

async function loadStocktwits() {
    const el = document.getElementById("stocktwits-widget");
    try {
        const data = await api("/api/stocktwits");
        if (!data || typeof data !== 'object') {
            el.innerHTML = `<div class="stocktwits-error">No sentiment data</div>`;
            return;
        }
        const symbols = Object.keys(data).sort();
        el.innerHTML = symbols.map(sym => {
            const d = data[sym];
            if (d.error) {
                return `<div class="st-symbol-row">
                    <span class="st-symbol">${sym}</span>
                    <span class="st-sentiment neutral">N/A</span>
                    <span class="st-counts"><span class="error">Error</span></span>
                </div>`;
            }
            const total = d.positive + d.negative;
            const bullPct = total > 0 ? Math.round((d.positive / total) * 100) : 50;
            const bearPct = 100 - bullPct;
            const sentClass = d.sentiment;
            return `<div class="st-symbol-row">
                <span class="st-symbol">${sym}</span>
                <span class="st-sentiment ${sentClass}">${d.sentiment === 'bullish' ? '🐂' : d.sentiment === 'bearish' ? '🐻' : '➡️'} ${d.sentiment}</span>
                <div class="st-bar">
                    <div class="st-bar-fill bullish" style="width:${bullPct}%"></div>
                    <div class="st-bar-fill bearish" style="width:${bearPct}%"></div>
                </div>
                <span class="st-counts"><span class="bull">${d.positive} B</span> / <span class="bear">${d.negative} Bear</span></span>
            </div>
            ${d.messages && d.messages.length > 0 ? `
                <div class="st-messages">
                    ${d.messages.map(m => `
                        <div class="st-message">
                            <span class="st-user">${escapeHtml(m.username)}</span>
                            ${escapeHtml(m.body)}
                            <span class="st-time">${escapeHtml(m.created_at)}</span>
                        </div>
                    `).join('')}
                </div>
            ` : ''}`;
        }).join('');
    } catch (err) {
        el.innerHTML = `<div class="stocktwits-error">Failed to load sentiment</div>`;
    }
}

// ── Economic Calendar Widget ───────────────────────────────────────

async function loadCalendar() {
    const el = document.getElementById("calendar-widget");
    try {
        const data = await api("/api/calendar");
        if (data.error) {
            el.innerHTML = `<div class="calendar-error">Error: ${escapeHtml(data.error)}</div>`;
            return;
        }
        if (!data.events || data.events.length === 0) {
            el.innerHTML = `<div class="calendar-loading">No upcoming events</div>`;
            return;
        }
        el.innerHTML = data.events.map(ev => {
            const impactClass = ev.impact === 'high' ? 'high' : ev.impact === 'medium' ? 'medium' : 'low';
            const impactLabel = ev.impact === 'high' ? 'High' : ev.impact === 'medium' ? 'Medium' : 'Low';
            const evDate = ev.date ? new Date(ev.date + 'T00:00:00') : null;
            const dateStr = evDate ? evDate.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : '';
            return `<div class="cal-event impact-${impactClass}">
                <span class="cal-impact ${impactClass}">${impactLabel}</span>
                <span class="cal-event-name">${dateStr ? escapeHtml(dateStr) + ' — ' : ''}${ev.event || 'Unknown event'}</span>
                ${ev.forecast && ev.forecast !== '—' ? `<span class="cal-forecast">Forecast: ${escapeHtml(ev.forecast)}</span>` : ''}
                ${ev.previous && ev.previous !== '—' ? `<span class="cal-previous">Prev: ${escapeHtml(ev.previous)}</span>` : ''}
                ${ev.link ? `<a href="${escapeHtml(ev.link)}" target="_blank" rel="noopener" class="cal-link">Details →</a>` : ''}
            </div>`;
        }).join('');
    } catch (err) {
        el.innerHTML = `<div class="calendar-error">Failed to load calendar</div>`;
    }
}

// ── Periodic polling (fallback) ────────────────────────────────────

function poll() {
    loadTasks();
    loadActivity();
    api("/api/status").then(updateAgentStatus);
}

// ── Utilities ──────────────────────────────────────────────────────

function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
}

function formatTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    const now = new Date();
    const diff = Math.floor((now - d) / 1000);
    if (diff < 60) return "just now";
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    return d.toLocaleDateString();
}

// ── Init ───────────────────────────────────────────────────────────

loadTasks();
loadActivity();
api("/api/status").then(updateAgentStatus);
connectSSE();

// Poll every 5 seconds as fallback
setInterval(poll, 5000);

// Refresh market data every 30 seconds
setInterval(() => {
    if (document.getElementById("tab-briefing").classList.contains("active")) {
        loadMarket();
    }
}, 30000);

// ── Periodic widget refresh ────────────────────────────────────────

setInterval(() => {
    if (document.getElementById("tab-briefing").classList.contains("active")) {
        loadWeather();
        loadNews();
        loadStocktwits();
        loadCalendar();
    }
}, 300000); // 5 minutes

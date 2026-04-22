/**
 * Parallel Query Optimizer — Dashboard Application
 *
 * Handles all UI interactions, API calls, chart rendering,
 * and execution plan tree visualization.
 */

// ══════════════════════════════════════════════════════════════
// State & Chart instances
// ══════════════════════════════════════════════════════════════

let comparisonChart = null;
let costChart = null;
let benchmarkChart = null;
let scalabilityChart = null;
let lastExecutionData = null;

const API = '';

// ══════════════════════════════════════════════════════════════
// Initialization
// ══════════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
    loadSystemInfo();
    loadSchema();
    loadDemoQueries();
    setupEventListeners();
    setupTabs();
});

function setupEventListeners() {
    document.getElementById('btn-execute').addEventListener('click', executeQuery);
    document.getElementById('btn-explain').addEventListener('click', explainQuery);
    document.getElementById('btn-benchmark').addEventListener('click', runBenchmark);
    document.getElementById('btn-scalability').addEventListener('click', runScalability);

    const slider = document.getElementById('worker-slider');
    const workerCount = document.getElementById('worker-count');
    slider.addEventListener('input', () => {
        workerCount.textContent = slider.value;
    });

    document.getElementById('demo-query-select').addEventListener('change', (e) => {
        if (e.target.value) {
            document.getElementById('sql-editor').value = e.target.value;
        }
    });

    // Keyboard shortcut: Ctrl+Enter to execute
    document.getElementById('sql-editor').addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
            e.preventDefault();
            executeQuery();
        }
    });
}

function setupTabs() {
    document.querySelectorAll('.tab').forEach(tab => {
        tab.addEventListener('click', () => {
            const targetId = tab.dataset.tab;

            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

            tab.classList.add('active');
            document.getElementById(targetId).classList.add('active');
        });
    });
}

// ══════════════════════════════════════════════════════════════
// Loading Overlay
// ══════════════════════════════════════════════════════════════

function showLoading(text = 'Processing...') {
    document.getElementById('loading-text').textContent = text;
    document.getElementById('loading-overlay').style.display = 'flex';
    setStatus('Running', true);
}

function hideLoading() {
    document.getElementById('loading-overlay').style.display = 'none';
    setStatus('Ready', false);
}

function setStatus(text, running) {
    const badge = document.getElementById('sys-status');
    document.getElementById('status-text').textContent = text;
    if (running) {
        badge.classList.add('running');
    } else {
        badge.classList.remove('running');
    }
}

// ══════════════════════════════════════════════════════════════
// API Calls
// ══════════════════════════════════════════════════════════════

async function loadSystemInfo() {
    try {
        const res = await fetch(`${API}/api/system`);
        const data = await res.json();
        document.getElementById('cpu-count').textContent = data.cpu_count;

        let totalRows = 0;
        for (const [name, info] of Object.entries(data.db_stats)) {
            totalRows += info.rows;
        }
        document.getElementById('total-rows').textContent = formatNumber(totalRows);

        // Set max workers on slider
        const slider = document.getElementById('worker-slider');
        slider.max = Math.min(data.cpu_count * 2, 16);
        slider.value = Math.min(data.cpu_count, 8);
        document.getElementById('worker-count').textContent = slider.value;
    } catch (e) {
        console.error('Failed to load system info:', e);
    }
}

async function loadSchema() {
    try {
        const res = await fetch(`${API}/api/schema`);
        const schema = await res.json();
        renderSchema(schema);
    } catch (e) {
        console.error('Failed to load schema:', e);
    }
}

async function loadDemoQueries() {
    try {
        const res = await fetch(`${API}/api/queries`);
        const queries = await res.json();
        const select = document.getElementById('demo-query-select');

        for (const [id, q] of Object.entries(queries)) {
            const opt = document.createElement('option');
            opt.value = q.sql;
            opt.textContent = `${q.name} [${q.complexity}]`;
            select.appendChild(opt);
        }
    } catch (e) {
        console.error('Failed to load demo queries:', e);
    }
}

async function executeQuery() {
    const sql = document.getElementById('sql-editor').value.trim();
    if (!sql) return alert('Please enter a SQL query.');

    const numWorkers = parseInt(document.getElementById('worker-slider').value);

    showLoading('Executing query (sequential + parallel)...');

    try {
        const res = await fetch(`${API}/api/execute`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ sql, num_workers: numWorkers }),
        });

        const data = await res.json();

        if (!data.success) {
            alert(`Error: ${data.error}`);
            hideLoading();
            return;
        }

        lastExecutionData = data;
        renderResults(data);
        renderPlans(data);

        // Switch to results tab
        document.querySelector('[data-tab="results-tab"]').click();
    } catch (e) {
        alert(`Request failed: ${e.message}`);
    } finally {
        hideLoading();
    }
}

async function explainQuery() {
    const sql = document.getElementById('sql-editor').value.trim();
    if (!sql) return alert('Please enter a SQL query.');

    const numWorkers = parseInt(document.getElementById('worker-slider').value);

    showLoading('Analyzing query plan...');

    try {
        const res = await fetch(`${API}/api/explain`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ sql, num_workers: numWorkers }),
        });

        const data = await res.json();

        if (!data.success) {
            alert(`Error: ${data.error}`);
            hideLoading();
            return;
        }

        renderExplainPlans(data);

        // Switch to plan tab
        document.querySelector('[data-tab="plan-tab"]').click();
    } catch (e) {
        alert(`Request failed: ${e.message}`);
    } finally {
        hideLoading();
    }
}

async function runBenchmark() {
    const numWorkers = parseInt(document.getElementById('worker-slider').value);

    showLoading('Running full benchmark suite...');

    try {
        const res = await fetch(`${API}/api/benchmark`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ num_workers: numWorkers }),
        });

        const data = await res.json();

        if (!data.success) {
            alert(`Error: ${data.error}`);
            hideLoading();
            return;
        }

        renderBenchmark(data);
    } catch (e) {
        alert(`Request failed: ${e.message}`);
    } finally {
        hideLoading();
    }
}

async function runScalability() {
    showLoading('Running scalability test...');

    try {
        const res = await fetch(`${API}/api/scalability`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query_id: 'multi_join' }),
        });

        const data = await res.json();

        if (!data.success) {
            alert(`Error: ${data.error}`);
            hideLoading();
            return;
        }

        renderScalability(data);
    } catch (e) {
        alert(`Request failed: ${e.message}`);
    } finally {
        hideLoading();
    }
}

// ══════════════════════════════════════════════════════════════
// Render Functions
// ══════════════════════════════════════════════════════════════

function renderSchema(schema) {
    const container = document.getElementById('schema-container');
    container.innerHTML = '';

    for (const [name, info] of Object.entries(schema)) {
        const card = document.createElement('div');
        card.className = 'schema-card';
        card.innerHTML = `
            <div class="schema-card-header">
                <span class="schema-card-name">${name}</span>
                <span class="schema-card-rows">${formatNumber(info.row_count)} rows</span>
            </div>
            <div class="schema-card-cols">
                ${info.columns.map(c =>
                    `<span class="schema-col-tag">${c.name}${c.primary_key ? ' 🔑' : ''}</span>`
                ).join('')}
            </div>
        `;
        container.appendChild(card);
    }
}

function renderResults(data) {
    // Show perf cards
    const perfCards = document.getElementById('perf-cards');
    perfCards.style.display = 'grid';

    document.getElementById('seq-time').textContent = data.sequential.execution_time_ms.toFixed(1);
    document.getElementById('par-time').textContent = data.parallel.execution_time_ms.toFixed(1);
    document.getElementById('speedup-val').textContent = data.speedup.toFixed(2);
    document.getElementById('row-count').textContent = formatNumber(data.sequential.total_rows);

    // Hide placeholder
    document.getElementById('results-placeholder').style.display = 'none';

    // Render comparison chart
    renderComparisonChart(data);

    // Render results table
    renderResultsTable(data.sequential.results);
}

function renderComparisonChart(data) {
    const container = document.getElementById('comparison-chart-container');
    container.style.display = 'block';

    const ctx = document.getElementById('comparison-chart').getContext('2d');

    if (comparisonChart) comparisonChart.destroy();

    // Build per-operation timing data from execution logs
    const seqLog = data.sequential.execution_log || [];
    const parLog = data.parallel.execution_log || [];

    const labels = ['Total Execution'];
    const seqData = [data.sequential.execution_time_ms];
    const parData = [data.parallel.execution_time_ms];

    // Add top operations
    const seqOps = seqLog.filter(l => l.time_ms > 0.1).sort((a, b) => b.time_ms - a.time_ms).slice(0, 5);
    for (const op of seqOps) {
        const label = op.operation + (op.table ? ` (${op.table})` : '');
        labels.push(label);
        seqData.push(op.time_ms);

        const parOp = parLog.find(p => p.operation === op.operation && p.table === op.table);
        parData.push(parOp ? parOp.time_ms : 0);
    }

    comparisonChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Sequential (ms)',
                    data: seqData,
                    backgroundColor: 'rgba(59, 130, 246, 0.7)',
                    borderColor: '#3b82f6',
                    borderWidth: 1,
                    borderRadius: 4,
                },
                {
                    label: 'Parallel (ms)',
                    data: parData,
                    backgroundColor: 'rgba(16, 185, 129, 0.7)',
                    borderColor: '#10b981',
                    borderWidth: 1,
                    borderRadius: 4,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    labels: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 11 } },
                },
            },
            scales: {
                x: {
                    ticks: { color: '#64748b', font: { size: 10 }, maxRotation: 30 },
                    grid: { color: '#1e293b' },
                },
                y: {
                    ticks: { color: '#64748b', font: { size: 10 } },
                    grid: { color: '#1e293b' },
                    title: { display: true, text: 'Time (ms)', color: '#64748b' },
                },
            },
        },
    });
}

function renderResultsTable(results) {
    if (!results || results.length === 0) return;

    const container = document.getElementById('results-table-container');
    container.style.display = 'block';

    // Get column names (remove prefixed duplicates)
    const allKeys = Object.keys(results[0]);
    const columns = allKeys.filter(k => k.includes('.'));

    if (columns.length === 0) {
        columns.push(...allKeys);
    }

    const thead = document.getElementById('results-thead');
    const tbody = document.getElementById('results-tbody');

    thead.innerHTML = '<tr>' + columns.map(c => `<th>${c}</th>`).join('') + '</tr>';
    tbody.innerHTML = '';

    const displayRows = results.slice(0, 50);
    for (const row of displayRows) {
        const tr = document.createElement('tr');
        tr.innerHTML = columns.map(c => {
            let val = row[c];
            if (typeof val === 'number' && !Number.isInteger(val)) {
                val = val.toFixed(2);
            }
            return `<td>${val !== null && val !== undefined ? val : '—'}</td>`;
        }).join('');
        tbody.appendChild(tr);
    }

    document.getElementById('results-info').textContent =
        `(showing ${displayRows.length} of ${results.length} rows)`;
}

// ── Execution Plans ─────────────────────────────────────────

function renderPlans(data) {
    const container = document.getElementById('plan-comparison');
    container.style.display = 'grid';
    document.getElementById('plan-placeholder').style.display = 'none';

    document.getElementById('seq-plan-tree').innerHTML = renderPlanTree(data.sequential.plan);
    document.getElementById('par-plan-tree').innerHTML = renderPlanTree(data.parallel.plan);

    // Join analysis
    if (data.optimization && data.optimization.join_analysis) {
        renderJoinAnalysis(data.optimization.join_analysis);
    }

    // Cost breakdown
    if (data.optimization && data.optimization.cost_breakdown) {
        renderCostChart(data.optimization.cost_breakdown);
    }
}

function renderExplainPlans(data) {
    const container = document.getElementById('plan-comparison');
    container.style.display = 'grid';
    document.getElementById('plan-placeholder').style.display = 'none';

    document.getElementById('seq-plan-tree').innerHTML = renderPlanTree(data.sequential_plan);
    document.getElementById('par-plan-tree').innerHTML = renderPlanTree(data.parallel_plan);

    if (data.optimization && data.optimization.join_analysis) {
        renderJoinAnalysis(data.optimization.join_analysis);
    }

    if (data.optimization && data.optimization.cost_breakdown) {
        renderCostChart(data.optimization.cost_breakdown);
    }
}

function renderPlanTree(node, depth = 0) {
    if (!node) return '';

    const opClass = getOpClass(node.operation);
    const parallelClass = node.is_parallel ? ' parallel' : '';

    let detail = '';
    if (node.table_name) detail += node.table_name;
    if (node.alias && node.alias !== node.table_name) detail += ` (${node.alias})`;
    if (node.join_key_left) detail += ` ON ${node.join_key_left} = ${node.join_key_right}`;

    const workers = node.is_parallel && node.num_workers > 1 ? ` ×${node.num_workers}` : '';

    let metrics = '';
    if (node.estimated_rows > 0) metrics += `<span>~${formatNumber(node.estimated_rows)} rows</span>`;
    if (node.estimated_cost > 0) metrics += `<span>cost: ${node.estimated_cost.toFixed(1)}</span>`;
    if (node.actual_time_ms > 0) metrics += `<span>⏱ ${node.actual_time_ms.toFixed(1)}ms</span>`;
    if (node.actual_rows > 0) metrics += `<span>→ ${formatNumber(node.actual_rows)} rows</span>`;

    let html = `
        <div class="plan-node">
            <div class="plan-node-header">
                <span class="plan-op ${opClass}${parallelClass}">${node.operation}${workers}</span>
                ${detail ? `<span class="plan-detail">${detail}</span>` : ''}
            </div>
            ${metrics ? `<div class="plan-metrics">${metrics}</div>` : ''}
    `;

    if (node.children && node.children.length > 0) {
        for (const child of node.children) {
            html += renderPlanTree(child, depth + 1);
        }
    }

    html += '</div>';
    return html;
}

function getOpClass(operation) {
    if (operation.includes('Scan')) return 'scan';
    if (operation.includes('Join')) return 'join';
    if (operation.includes('Filter')) return 'filter';
    if (operation.includes('Aggregation')) return 'agg';
    if (operation.includes('Sort')) return 'sort';
    return 'other';
}

function renderJoinAnalysis(analysis) {
    if (!analysis || analysis.note) return;

    const container = document.getElementById('join-analysis');
    container.style.display = 'block';

    let html = `<h3>🔗 Join Order Analysis</h3>`;
    html += `<p style="color:var(--text-muted); font-size:0.78rem; margin-bottom:0.6rem;">
        Evaluated ${analysis.num_orderings_evaluated} join orderings. 
        Best is ${analysis.improvement_ratio}× better than worst.
    </p>`;

    if (analysis.best_order) {
        html += `<div class="join-order-item">
            <span class="join-order-badge best">BEST</span>
            <span style="font-family:var(--font-mono); font-size:0.78rem;">
                ${analysis.best_order.order.join(' → ')}
            </span>
            <span style="color:var(--text-muted); font-size:0.72rem;">
                cost: ${analysis.best_order.estimated_cost}
            </span>
        </div>`;
    }

    if (analysis.worst_order) {
        html += `<div class="join-order-item">
            <span class="join-order-badge worst">WORST</span>
            <span style="font-family:var(--font-mono); font-size:0.78rem;">
                ${analysis.worst_order.order.join(' → ')}
            </span>
            <span style="color:var(--text-muted); font-size:0.72rem;">
                cost: ${analysis.worst_order.estimated_cost}
            </span>
        </div>`;
    }

    container.innerHTML = html;
}

function renderCostChart(costBreakdown) {
    const container = document.getElementById('cost-breakdown');
    container.style.display = 'block';

    const ctx = document.getElementById('cost-chart').getContext('2d');
    if (costChart) costChart.destroy();

    const seqOps = costBreakdown.sequential || [];
    const parOps = costBreakdown.parallel || [];

    const labels = seqOps.map(op => op.operation + (op.table ? ` (${op.table})` : ''));
    const seqCosts = seqOps.map(op => op.estimated_cost);
    const parCosts = parOps.map(op => op.estimated_cost);

    costChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Sequential Cost',
                    data: seqCosts,
                    backgroundColor: 'rgba(59, 130, 246, 0.5)',
                    borderColor: '#3b82f6',
                    borderWidth: 1,
                    borderRadius: 4,
                },
                {
                    label: 'Parallel Cost',
                    data: parCosts,
                    backgroundColor: 'rgba(16, 185, 129, 0.5)',
                    borderColor: '#10b981',
                    borderWidth: 1,
                    borderRadius: 4,
                },
            ],
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    labels: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 11 } },
                },
            },
            scales: {
                x: {
                    ticks: { color: '#64748b', font: { size: 10 } },
                    grid: { color: '#1e293b' },
                    title: { display: true, text: 'Estimated Cost', color: '#64748b' },
                },
                y: {
                    ticks: { color: '#64748b', font: { size: 10 } },
                    grid: { color: '#1e293b' },
                },
            },
        },
    });
}

// ── Benchmark ───────────────────────────────────────────────

function renderBenchmark(data) {
    document.getElementById('benchmark-placeholder').style.display = 'none';
    document.getElementById('benchmark-results').style.display = 'block';

    // Summary cards
    const summary = data.summary;
    const summaryDiv = document.getElementById('benchmark-summary');
    summaryDiv.innerHTML = `
        <div class="benchmark-card">
            <div class="card-label">Avg Speedup</div>
            <div class="card-value">${summary.avg_speedup}×</div>
        </div>
        <div class="benchmark-card">
            <div class="card-label">Max Speedup</div>
            <div class="card-value" style="color:var(--purple);">${summary.max_speedup}×</div>
        </div>
        <div class="benchmark-card">
            <div class="card-label">Total Seq</div>
            <div class="card-value" style="color:var(--blue);">${summary.total_sequential_ms.toFixed(0)} ms</div>
        </div>
        <div class="benchmark-card">
            <div class="card-label">Total Par</div>
            <div class="card-value">${summary.total_parallel_ms.toFixed(0)} ms</div>
        </div>
    `;

    // Benchmark table
    const tbody = document.getElementById('benchmark-tbody');
    tbody.innerHTML = '';
    for (const r of data.results) {
        const speedupClass = r.speedup >= 1.5 ? 'speedup-high' : r.speedup >= 1.1 ? 'speedup-medium' : 'speedup-low';
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td style="font-family:var(--font-sans);color:var(--text-primary);font-weight:500;">${r.query_name}</td>
            <td>${r.complexity}</td>
            <td>${r.sequential_time_ms.toFixed(2)}</td>
            <td>${r.parallel_time_ms.toFixed(2)}</td>
            <td><span class="speedup-badge ${speedupClass}">${r.speedup}×</span></td>
            <td>${(r.efficiency * 100).toFixed(1)}%</td>
            <td>${formatNumber(r.sequential_rows)}</td>
        `;
        tbody.appendChild(tr);
    }

    // Benchmark chart
    renderBenchmarkChart(data.results);
}

function renderBenchmarkChart(results) {
    const ctx = document.getElementById('benchmark-chart').getContext('2d');
    if (benchmarkChart) benchmarkChart.destroy();

    const labels = results.map(r => r.query_name.length > 25 ? r.query_name.substring(0, 22) + '...' : r.query_name);

    benchmarkChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Sequential (ms)',
                    data: results.map(r => r.sequential_time_ms),
                    backgroundColor: 'rgba(59, 130, 246, 0.7)',
                    borderColor: '#3b82f6',
                    borderWidth: 1,
                    borderRadius: 4,
                },
                {
                    label: 'Parallel (ms)',
                    data: results.map(r => r.parallel_time_ms),
                    backgroundColor: 'rgba(16, 185, 129, 0.7)',
                    borderColor: '#10b981',
                    borderWidth: 1,
                    borderRadius: 4,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    labels: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 11 } },
                },
            },
            scales: {
                x: {
                    ticks: { color: '#64748b', font: { size: 9 }, maxRotation: 45 },
                    grid: { color: '#1e293b' },
                },
                y: {
                    ticks: { color: '#64748b', font: { size: 10 } },
                    grid: { color: '#1e293b' },
                    title: { display: true, text: 'Execution Time (ms)', color: '#64748b' },
                },
            },
        },
    });
}

// ── Scalability ─────────────────────────────────────────────

function renderScalability(data) {
    document.getElementById('benchmark-placeholder').style.display = 'none';
    document.getElementById('scalability-results').style.display = 'block';

    const ctx = document.getElementById('scalability-chart').getContext('2d');
    if (scalabilityChart) scalabilityChart.destroy();

    const results = data.scalability;
    const labels = results.map(r => `${r.workers} worker${r.workers > 1 ? 's' : ''}`);

    scalabilityChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Speedup',
                    data: results.map(r => r.speedup),
                    borderColor: '#10b981',
                    backgroundColor: 'rgba(16, 185, 129, 0.1)',
                    fill: true,
                    tension: 0.3,
                    pointBackgroundColor: '#10b981',
                    pointRadius: 5,
                    pointHoverRadius: 7,
                    borderWidth: 2,
                },
                {
                    label: 'Ideal (Linear)',
                    data: results.map(r => r.workers),
                    borderColor: 'rgba(139, 92, 246, 0.5)',
                    borderDash: [5, 5],
                    fill: false,
                    tension: 0,
                    pointRadius: 0,
                    borderWidth: 1.5,
                },
                {
                    label: 'Efficiency',
                    data: results.map(r => r.efficiency),
                    borderColor: '#f59e0b',
                    backgroundColor: 'rgba(245, 158, 11, 0.05)',
                    fill: true,
                    tension: 0.3,
                    pointBackgroundColor: '#f59e0b',
                    pointRadius: 4,
                    pointHoverRadius: 6,
                    borderWidth: 2,
                    yAxisID: 'y1',
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: {
                    labels: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 11 } },
                },
            },
            scales: {
                x: {
                    ticks: { color: '#64748b', font: { size: 10 } },
                    grid: { color: '#1e293b' },
                },
                y: {
                    type: 'linear',
                    position: 'left',
                    ticks: { color: '#64748b', font: { size: 10 } },
                    grid: { color: '#1e293b' },
                    title: { display: true, text: 'Speedup ×', color: '#64748b' },
                },
                y1: {
                    type: 'linear',
                    position: 'right',
                    min: 0,
                    max: 1.2,
                    ticks: { color: '#f59e0b', font: { size: 10 } },
                    grid: { display: false },
                    title: { display: true, text: 'Efficiency', color: '#f59e0b' },
                },
            },
        },
    });
}

// ══════════════════════════════════════════════════════════════
// Utility Functions
// ══════════════════════════════════════════════════════════════

function formatNumber(n) {
    if (n === null || n === undefined) return '—';
    return n.toLocaleString();
}

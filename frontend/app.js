/* ──────────────────────────────────────────────────────────────
   DataLens — Frontend App Logic
   Talks to FastAPI backend at /api/upload and /api/query
────────────────────────────────────────────────────────────── */

const API_BASE = 'http://localhost:8000/api';

// ── State ─────────────────────────────────────────────────────
let state = {
    file: null,
    sessionId: null,
    metadata: null,
};

// ── Element refs ──────────────────────────────────────────────
const dropzone = document.getElementById('dropzone');
const fileInput = document.getElementById('fileInput');
const filePreview = document.getElementById('filePreview');
const fileName = document.getElementById('fileName');
const fileSize = document.getElementById('fileSize');
const clearFileBtn = document.getElementById('clearFileBtn');
const uploadBtn = document.getElementById('uploadBtn');
const uploadBtnText = document.getElementById('uploadBtnText');
const uploadSpinner = document.getElementById('uploadSpinner');
const uploadError = document.getElementById('uploadError');

const schemaSection = document.getElementById('schema-section');
const schemaDesc = document.getElementById('schemaDesc');
const statsGrid = document.getElementById('statsGrid');
const schemaTableBody = document.getElementById('schemaTableBody');

const querySection = document.getElementById('query-section');
const questionInput = document.getElementById('questionInput');
const queryBtn = document.getElementById('queryBtn');
const queryBtnText = document.getElementById('queryBtnText');
const querySpinner = document.getElementById('querySpinner');
const queryError = document.getElementById('queryError');
const resultPanel = document.getElementById('resultPanel');
const resultContent = document.getElementById('resultContent');
const codeBlock = document.getElementById('codeBlock');
const sessionBadge = document.getElementById('sessionBadge');
const sessionBadgeText = document.getElementById('sessionBadgeText');
const exampleQuestions = document.getElementById('exampleQuestions');

const tabResultBtn = document.getElementById('tabResult');
const tabCodeBtn = document.getElementById('tabCode');
const tabResultPanel = document.getElementById('tabResultPanel');
const tabCodePanel = document.getElementById('tabCodePanel');

// ── Dropzone interactions ──────────────────────────────────────
dropzone.addEventListener('click', () => fileInput.click());
dropzone.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') fileInput.click(); });

dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.classList.add('drag-over'); });
dropzone.addEventListener('dragleave', () => dropzone.classList.remove('drag-over'));
dropzone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropzone.classList.remove('drag-over');
    const files = e.dataTransfer.files;
    if (files.length) handleFileSelected(files[0]);
});

fileInput.addEventListener('change', () => {
    if (fileInput.files.length) handleFileSelected(fileInput.files[0]);
});

clearFileBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    clearFile();
});

function handleFileSelected(file) {
    if (!file.name.toLowerCase().endsWith('.csv')) {
        showError(uploadError, 'Only CSV files are supported.');
        return;
    }
    hideError(uploadError);
    state.file = file;
    fileName.textContent = file.name;
    fileSize.textContent = formatBytes(file.size);
    filePreview.style.display = 'flex';
    uploadBtn.disabled = false;
    dropzone.style.display = 'none';
}

function clearFile() {
    state.file = null;
    fileInput.value = '';
    filePreview.style.display = 'none';
    dropzone.style.display = '';
    uploadBtn.disabled = true;
    hideError(uploadError);
}

// ── Upload ─────────────────────────────────────────────────────
uploadBtn.addEventListener('click', async () => {
    if (!state.file) return;
    setLoading(uploadBtn, uploadBtnText, uploadSpinner, true, 'Uploading...');
    hideError(uploadError);

    const formData = new FormData();
    formData.append('file', state.file, state.file.name);

    try {
        const res = await fetch(`${API_BASE}/upload`, { method: 'POST', body: formData });
        const data = await res.json();

        if (!res.ok) {
            showError(uploadError, data.detail || 'Upload failed.');
            return;
        }

        state.sessionId = data.session_id;
        state.metadata = data.metadata;

        // Show session badge
        sessionBadge.style.display = 'flex';
        sessionBadgeText.textContent = `Session: ${data.session_id.slice(0, 8)}…`;

        renderSchema(data.metadata);
        renderExamples(data.metadata);

        schemaSection.style.display = '';
        querySection.style.display = '';
        schemaSection.scrollIntoView({ behavior: 'smooth', block: 'start' });

    } catch (err) {
        showError(uploadError, `Network error: ${err.message}`);
    } finally {
        setLoading(uploadBtn, uploadBtnText, uploadSpinner, false, 'Upload & Analyse');
    }
});

// ── Schema Renderer ────────────────────────────────────────────
function renderSchema(meta) {
    schemaDesc.textContent = `${meta.filename} · ${formatBytes(meta.file_size_bytes)}`;

    // Stats grid
    statsGrid.innerHTML = '';
    const stats = [
        { label: 'Rows', value: meta.row_count.toLocaleString() },
        { label: 'Columns', value: meta.column_count },
        { label: 'Numeric cols', value: meta.columns.filter(isNumeric).length },
        { label: 'Columns w/ Nulls', value: meta.columns.filter(c => c.null_count > 0).length },
    ];
    stats.forEach(s => {
        statsGrid.insertAdjacentHTML('beforeend', `
      <div class="stat-card">
        <div class="stat-value">${s.value}</div>
        <div class="stat-label">${s.label}</div>
      </div>
    `);
    });

    // Table rows
    schemaTableBody.innerHTML = '';
    meta.columns.forEach(col => {
        const numeric = isNumeric(col);
        const typeClass = numeric ? 'numeric' : col.dtype.includes('datetime') ? 'datetime' : '';

        const meaningCell = numeric
            ? `<span class="num-cell">${col.mean != null ? `μ ${fmt(col.mean)}` : '—'}</span>`
            : col.top_values
                ? `<div class="top-chips">${col.top_values.slice(0, 5).map(v => `<span class="top-chip" title="${escHtml(v)}">${escHtml(v)}</span>`).join('')}</div>`
                : '—';

        const nullWidth = Math.min(col.null_pct, 100).toFixed(1);
        const nullColor = col.null_pct > 20 ? 'var(--red)' : col.null_pct > 5 ? 'var(--yellow)' : 'var(--green)';

        schemaTableBody.insertAdjacentHTML('beforeend', `
      <tr>
        <td class="col-name">${escHtml(col.name)}</td>
        <td><span class="type-badge ${typeClass}">${escHtml(col.dtype)}</span></td>
        <td>
          <div class="null-bar">
            <div class="null-track"><div class="null-fill" style="width:${nullWidth}%;background:${nullColor}"></div></div>
            <span class="null-pct">${col.null_pct}%</span>
          </div>
        </td>
        <td class="num-cell">${col.unique_count.toLocaleString()}</td>
        <td>${meaningCell}</td>
        <td class="num-cell">${numeric && col.min != null ? fmt(col.min) : '—'}</td>
        <td class="num-cell">${numeric && col.max != null ? fmt(col.max) : '—'}</td>
        <td class="num-cell">${numeric && col.sum != null ? fmt(col.sum) : '—'}</td>
      </tr>
    `);
    });
}

// ── Example questions ──────────────────────────────────────────
function renderExamples(meta) {
    const numCols = meta.columns.filter(isNumeric).map(c => c.name);
    const catCols = meta.columns.filter(c => !isNumeric(c)).map(c => c.name);

    const examples = [
        `How many rows are in the dataset?`,
        numCols[0] ? `What is the total ${numCols[0]}?` : null,
        numCols[0] ? `What is the average ${numCols[0]}?` : null,
        numCols[0] ? `Show the top 10 rows by ${numCols[0]} descending` : null,
        catCols[0] && numCols[0] ? `Group by ${catCols[0]} and sum ${numCols[0]}` : null,
        `Show me rows where any column has a missing value`,
        numCols.length >= 2 ? `Correlation between ${numCols[0]} and ${numCols[1]}` : null,
    ].filter(Boolean).slice(0, 5);

    exampleQuestions.innerHTML = '';
    examples.forEach(q => {
        const btn = document.createElement('button');
        btn.className = 'example-q';
        btn.textContent = q;
        btn.addEventListener('click', () => { questionInput.value = q; questionInput.focus(); });
        exampleQuestions.appendChild(btn);
    });
}

// ── Query ──────────────────────────────────────────────────────
queryBtn.addEventListener('click', async () => {
    const question = questionInput.value.trim();
    if (!question) { questionInput.focus(); return; }
    if (!state.sessionId) { showError(queryError, 'No active session. Please upload a CSV first.'); return; }

    setLoading(queryBtn, queryBtnText, querySpinner, true, 'Generating…');
    hideError(queryError);
    resultPanel.style.display = 'none';

    try {
        const res = await fetch(`${API_BASE}/query`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: state.sessionId, question }),
        });
        const data = await res.json();

        if (!res.ok) {
            showError(queryError, data.detail || 'Query failed.');
            return;
        }

        renderResult(data);
        resultPanel.style.display = '';
        resultPanel.scrollIntoView({ behavior: 'smooth', block: 'start' });

    } catch (err) {
        showError(queryError, `Network error: ${err.message}`);
    } finally {
        setLoading(queryBtn, queryBtnText, querySpinner, false, 'Generate & Run');
    }
});

// ── Result Renderer ────────────────────────────────────────────
function renderResult(data) {
    // Code tab
    codeBlock.textContent = data.generated_code;

    // Result tab
    resultContent.innerHTML = '';

    if (data.execution_error) {
        resultContent.innerHTML = `<div class="exec-error">⚠ Execution Error\n\n${escHtml(data.execution_error)}</div>`;
        switchTab('result');
        return;
    }

    const result = data.result;
    const type = data.result_type;

    if (type === 'scalar' || type === 'null') {
        resultContent.innerHTML = `
      <div class="result-scalar">
        <div style="font-size:13px;color:var(--text-muted);margin-bottom:8px;">${escHtml(data.question)}</div>
        <div class="scalar-value">${result !== null ? escHtml(String(result)) : 'null'}</div>
      </div>`;
    } else if (type === 'dataframe') {
        resultContent.appendChild(buildTable(result.columns, result.data));
        if (result.total_rows > result.showing_rows) {
            resultContent.insertAdjacentHTML('beforeend',
                `<p class="result-table-note">Showing ${result.showing_rows.toLocaleString()} of ${result.total_rows.toLocaleString()} rows</p>`);
        }
    } else if (type === 'series') {
        const cols = [result.name || 'index', 'value'];
        const rows = result.index.map((idx, i) => ({ [cols[0]]: idx, value: result.values[i] }));
        resultContent.appendChild(buildTable(cols, rows));
        if (result.total_rows > result.index.length) {
            resultContent.insertAdjacentHTML('beforeend',
                `<p class="result-table-note">Showing ${result.index.length.toLocaleString()} of ${result.total_rows.toLocaleString()} rows</p>`);
        }
    } else {
        // list or string fallback
        resultContent.innerHTML = `<pre class="code-block">${escHtml(JSON.stringify(result, null, 2))}</pre>`;
    }

    switchTab('result');
}

function buildTable(columns, rows) {
    const wrap = document.createElement('div');
    wrap.className = 'result-table-wrap';

    const table = document.createElement('table');
    table.className = 'result-table';

    const thead = document.createElement('thead');
    thead.innerHTML = `<tr>${columns.map(c => `<th>${escHtml(String(c))}</th>`).join('')}</tr>`;

    const tbody = document.createElement('tbody');
    rows.forEach(row => {
        const tr = document.createElement('tr');
        tr.innerHTML = columns.map(c => `<td>${row[c] !== null && row[c] !== undefined ? escHtml(String(row[c])) : '<span style="color:var(--text-muted)">null</span>'}</td>`).join('');
        tbody.appendChild(tr);
    });

    table.appendChild(thead);
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
}

// ── Tabs ───────────────────────────────────────────────────────
tabResultBtn.addEventListener('click', () => switchTab('result'));
tabCodeBtn.addEventListener('click', () => switchTab('code'));

function switchTab(tab) {
    if (tab === 'result') {
        tabResultBtn.classList.add('active');
        tabCodeBtn.classList.remove('active');
        tabResultPanel.style.display = '';
        tabCodePanel.style.display = 'none';
    } else {
        tabCodeBtn.classList.add('active');
        tabResultBtn.classList.remove('active');
        tabCodePanel.style.display = '';
        tabResultPanel.style.display = 'none';
    }
}

// ── Helpers ────────────────────────────────────────────────────
function isNumeric(col) {
    return ['int', 'float', 'Int', 'Float'].some(t => col.dtype.toLowerCase().startsWith(t.toLowerCase()));
}

function formatBytes(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1048576).toFixed(1) + ' MB';
}

function fmt(num) {
    if (num === null || num === undefined) return '—';
    const abs = Math.abs(num);
    if (abs >= 1e9) return (num / 1e9).toFixed(2) + 'B';
    if (abs >= 1e6) return (num / 1e6).toFixed(2) + 'M';
    if (abs >= 1e3) return (num / 1e3).toFixed(2) + 'K';
    return Number(num.toPrecision(6)).toString();
}

function escHtml(str) {
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function showError(el, msg) { el.textContent = `⚠ ${msg}`; el.style.display = ''; }
function hideError(el) { el.style.display = 'none'; el.textContent = ''; }

function setLoading(btn, textEl, spinner, loading, label) {
    btn.disabled = loading;
    textEl.textContent = label;
    spinner.style.display = loading ? 'block' : 'none';
}

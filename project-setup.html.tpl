<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>REIS Project Setup</title>
<style>
:root {
  --primary: #1a56db;
  --primary-light: #e8eefb;
  --success: #059669;
  --warning: #d97706;
  --danger: #dc2626;
  --gray-50: #f9fafb;
  --gray-100: #f3f4f6;
  --gray-200: #e5e7eb;
  --gray-300: #d1d5db;
  --gray-500: #6b7280;
  --gray-700: #374151;
  --gray-900: #111827;
  --radius: 8px;
  --shadow: 0 1px 3px rgba(0,0,0,0.1);
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: var(--gray-50); color: var(--gray-900); line-height: 1.5; }
.container { max-width: 960px; margin: 0 auto; padding: 24px; }
header { text-align: center; padding: 32px 0 16px; }
header h1 { font-size: 24px; color: var(--primary); }
header p { color: var(--gray-500); font-size: 14px; margin-top: 4px; }

/* Steps nav */
.steps-nav { display: flex; gap: 4px; margin: 24px 0; background: var(--gray-100); border-radius: var(--radius); padding: 4px; }
.steps-nav button { flex: 1; padding: 10px 8px; border: none; background: none; border-radius: 6px; cursor: pointer; font-size: 13px; font-weight: 500; color: var(--gray-500); transition: all 0.2s; }
.steps-nav button.active { background: white; color: var(--primary); box-shadow: var(--shadow); }
.steps-nav button.done { color: var(--success); }
.steps-nav button:hover:not(.active) { color: var(--gray-700); }

/* Panels */
.panel { display: none; background: white; border-radius: var(--radius); box-shadow: var(--shadow); padding: 24px; margin-bottom: 16px; }
.panel.active { display: block; }
.panel h2 { font-size: 18px; margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid var(--gray-200); }

/* Form elements */
label { display: block; font-size: 13px; font-weight: 600; color: var(--gray-700); margin-bottom: 4px; }
input[type="text"], input[type="date"], select { width: 100%; padding: 8px 12px; border: 1px solid var(--gray-300); border-radius: 6px; font-size: 14px; }
input:focus, select:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-light); }
.form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
.form-group { margin-bottom: 16px; }
.hint { font-size: 12px; color: var(--gray-500); margin-top: 2px; }

/* Toggle switch */
.module-toggle { display: flex; align-items: center; justify-content: space-between; padding: 16px; border: 1px solid var(--gray-200); border-radius: var(--radius); margin-bottom: 8px; cursor: pointer; transition: all 0.2s; }
.module-toggle:hover { border-color: var(--primary); }
.module-toggle.enabled { border-color: var(--primary); background: var(--primary-light); }
.module-toggle .info h3 { font-size: 15px; }
.module-toggle .info p { font-size: 13px; color: var(--gray-500); }
.toggle-switch { width: 44px; height: 24px; background: var(--gray-300); border-radius: 12px; position: relative; transition: background 0.2s; flex-shrink: 0; }
.toggle-switch.on { background: var(--primary); }
.toggle-switch::after { content: ''; position: absolute; width: 20px; height: 20px; background: white; border-radius: 50%; top: 2px; left: 2px; transition: transform 0.2s; }
.toggle-switch.on::after { transform: translateX(20px); }

/* Components checklist (nested under module) */
.components { padding: 12px 16px; margin: -4px 0 8px 0; border: 1px solid var(--gray-200); border-top: none; border-radius: 0 0 var(--radius) var(--radius); display: none; }
.components.show { display: block; }
.components label { display: flex; align-items: center; gap: 8px; font-weight: 400; padding: 4px 0; cursor: pointer; }
.components input[type="checkbox"] { width: 16px; height: 16px; }

/* Catalogue */
.catalogue-tabs { display: flex; gap: 8px; margin-bottom: 16px; }
.catalogue-tabs button { padding: 6px 14px; border: 1px solid var(--gray-300); background: white; border-radius: 20px; font-size: 13px; cursor: pointer; }
.catalogue-tabs button.active { background: var(--primary); color: white; border-color: var(--primary); }
.catalogue-tabs button:disabled { opacity: 0.4; cursor: not-allowed; }
.search-bar { margin-bottom: 16px; }
.search-bar input { padding-left: 36px; background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' fill='%236b7280' viewBox='0 0 16 16'%3E%3Cpath d='M11.742 10.344a6.5 6.5 0 1 0-1.397 1.398l3.85 3.85a1 1 0 0 0 1.415-1.414l-3.85-3.85zm-5.242.156a5 5 0 1 1 0-10 5 5 0 0 1 0 10z'/%3E%3C/svg%3E"); background-repeat: no-repeat; background-position: 12px center; }
.catalogue-section { margin-bottom: 20px; }
.catalogue-section h3 { font-size: 14px; color: var(--gray-700); margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
.catalogue-section h3 button { font-size: 12px; padding: 2px 10px; border: 1px solid var(--gray-300); background: white; border-radius: 4px; cursor: pointer; }
.catalogue-item { display: flex; align-items: flex-start; gap: 8px; padding: 8px; border-radius: 6px; transition: background 0.1s; }
.catalogue-item:hover { background: var(--gray-50); }
.catalogue-item input[type="checkbox"] { margin-top: 3px; width: 16px; height: 16px; flex-shrink: 0; }
.catalogue-item .item-info { flex: 1; }
.catalogue-item .item-name { font-size: 14px; font-weight: 500; }
.catalogue-item .item-desc { font-size: 12px; color: var(--gray-500); }
.catalogue-item .item-tags { display: flex; gap: 4px; margin-top: 2px; }
.catalogue-item .tag { font-size: 11px; padding: 1px 6px; background: var(--gray-100); border-radius: 4px; color: var(--gray-500); }
.selection-count { font-size: 14px; font-weight: 600; color: var(--primary); text-align: right; margin-bottom: 8px; }

/* Team table */
.team-table { width: 100%; border-collapse: collapse; }
.team-table th { text-align: left; font-size: 13px; font-weight: 600; padding: 8px; border-bottom: 2px solid var(--gray-200); }
.team-table td { padding: 6px 8px; border-bottom: 1px solid var(--gray-100); }
.team-table input, .team-table select { width: 100%; }
.team-table .remove-btn { background: none; border: none; color: var(--danger); cursor: pointer; font-size: 18px; padding: 4px 8px; }
.add-btn { margin-top: 8px; padding: 8px 16px; background: var(--gray-100); border: 1px dashed var(--gray-300); border-radius: 6px; cursor: pointer; font-size: 13px; color: var(--gray-500); }
.add-btn:hover { border-color: var(--primary); color: var(--primary); }

/* Review summary */
.summary-section { margin-bottom: 16px; padding: 12px; background: var(--gray-50); border-radius: 6px; }
.summary-section h3 { font-size: 14px; margin-bottom: 8px; }
.summary-section .kv { display: flex; justify-content: space-between; font-size: 13px; padding: 2px 0; }
.summary-section .kv .k { color: var(--gray-500); }
.summary-list { font-size: 13px; padding-left: 16px; }
.summary-list li { padding: 1px 0; }

/* Buttons */
.actions { display: flex; justify-content: space-between; margin-top: 24px; }
.btn { padding: 10px 24px; border: none; border-radius: 6px; font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.2s; }
.btn-primary { background: var(--primary); color: white; }
.btn-primary:hover { background: #1548c4; }
.btn-secondary { background: var(--gray-100); color: var(--gray-700); }
.btn-success { background: var(--success); color: white; font-size: 16px; padding: 12px 32px; }
.btn-success:hover { background: #047857; }
</style>
</head>
<body>

<div class="container">
  <header>
    <h1>Vneuron REIS Project Setup</h1>
    <p>Configure your delivery project and export a manifest for init-project.sh</p>
  </header>

  <nav class="steps-nav">
    <button class="active" onclick="goStep(0)">1. Project</button>
    <button onclick="goStep(1)">2. Modules</button>
    <button onclick="goStep(2)">3. Catalogue</button>
    <button onclick="goStep(3)">4. Team</button>
    <button onclick="goStep(4)">5. Environment</button>
    <button onclick="goStep(5)">6. Export</button>
  </nav>

  <!-- Step 1: Project Info -->
  <div class="panel active" id="step-0">
    <h2>Project Information</h2>
    <div class="form-row">
      <div class="form-group">
        <label for="proj-name">Client / Project Name *</label>
        <input type="text" id="proj-name" placeholder="Banque XYZ">
      </div>
      <div class="form-group">
        <label for="proj-code">Project Code *</label>
        <input type="text" id="proj-code" placeholder="PRJ-2026-042">
      </div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label for="proj-country">Country</label>
        <input type="text" id="proj-country" placeholder="TN">
      </div>
      <div class="form-group">
        <label for="proj-industry">Industry</label>
        <select id="proj-industry">
          <option value="banking">Banking</option>
          <option value="insurance">Insurance</option>
          <option value="fintech">Fintech</option>
          <option value="microfinance">Microfinance</option>
        </select>
      </div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label for="proj-jurisdiction">Jurisdiction</label>
        <input type="text" id="proj-jurisdiction" placeholder="MENA, EU, UEMOA...">
      </div>
      <div class="form-group">
        <label for="proj-golive">Target Go-Live Date</label>
        <input type="date" id="proj-golive">
      </div>
    </div>
  </div>

  <!-- Step 2: Module Selection -->
  <div class="panel" id="step-1">
    <h2>Module Selection</h2>
    <p style="font-size:13px;color:var(--gray-500);margin-bottom:16px;">Enable the modules relevant to your project scope. PM and SETUP are always active.</p>

    <div id="module-toggles"></div>
  </div>

  <!-- Step 3: Catalogue Picker -->
  <div class="panel" id="step-2">
    <h2>Reference Implementation Catalogue</h2>
    <p style="font-size:13px;color:var(--gray-500);margin-bottom:16px;">Select reference items to seed into your project. Only enabled modules are shown.</p>
    <div class="selection-count" id="selection-count">0 items selected</div>
    <div class="catalogue-tabs" id="catalogue-tabs"></div>
    <div class="search-bar"><input type="text" id="catalogue-search" placeholder="Search by name or tag..." oninput="filterCatalogue()"></div>
    <div id="catalogue-content"></div>
  </div>

  <!-- Step 4: Team -->
  <div class="panel" id="step-3">
    <h2>Team Configuration</h2>
    <table class="team-table">
      <thead><tr><th>Name</th><th>Role</th><th>Modules</th><th></th></tr></thead>
      <tbody id="team-body"></tbody>
    </table>
    <button class="add-btn" onclick="addTeamRow()">+ Add team member</button>
  </div>

  <!-- Step 5: Environment -->
  <div class="panel" id="step-4">
    <h2>Client Environment</h2>
    <div class="form-row">
      <div class="form-group">
        <label for="env-version">Platform Version</label>
        <input type="text" id="env-version" placeholder="4.2.1">
      </div>
      <div class="form-group">
        <label for="env-backend">Backend URL</label>
        <input type="text" id="env-backend" placeholder="http://192.168.1.100:8080/kyc-web-restful">
      </div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label for="env-kyc">KYC App URL</label>
        <input type="text" id="env-kyc" placeholder="http://192.168.1.100:8081">
      </div>
      <div class="form-group">
        <label for="env-aml">AML App URL</label>
        <input type="text" id="env-aml" placeholder="http://192.168.1.100:8082">
      </div>
    </div>
  </div>

  <!-- Step 6: Review & Export -->
  <div class="panel" id="step-5">
    <h2>Review & Export</h2>
    <div id="review-content"></div>
    <div style="text-align:center;margin-top:24px;">
      <button class="btn btn-success" onclick="downloadManifest()">Download project-manifest.json</button>
    </div>
    <p class="hint" style="text-align:center;margin-top:8px;">Place the downloaded file in the repo root, then run <code>./scripts/run/init-project.sh</code></p>
  </div>

  <div class="actions">
    <button class="btn btn-secondary" id="btn-prev" onclick="prevStep()" style="visibility:hidden;">Previous</button>
    <button class="btn btn-primary" id="btn-next" onclick="nextStep()">Next</button>
  </div>
</div>

<script>
// ============================================================
// CATALOGUE DATA (injected by build script)
// ============================================================
const CATALOGUE = /* __CATALOGUE_JSON__ */;

// ============================================================
// STATE
// ============================================================
let currentStep = 0;
const totalSteps = 6;

const state = {
  modules: {
    KYC: { enabled: false, components: {} },
    AML: { enabled: false, components: {} },
    TFS: { enabled: false, components: {} },
  },
  selections: {},       // { itemId: true }
  team: [],
  activeTab: null,
};

const MODULE_META = {
  KYC: {
    label: 'KYC',
    desc: 'KYC forms, onboarding workflows, risk scoring, case management',
    components: ['individual_onboarding', 'corporate_onboarding', 'risk_scoring', 'case_management', 'document_management'],
  },
  AML: {
    label: 'AML (Transaction Monitoring)',
    desc: 'AML scenario monitoring, alert workflows, case management',
    components: ['scenarios', 'alert_workflows', 'alert_forms', 'case_management'],
  },
  TFS: {
    label: 'TFS (Transaction Screening)',
    desc: 'Sanctions & PEP screening, list management, alert workflows',
    components: ['real_time_screening', 'batch_screening', 'list_management', 'alert_workflows'],
  },
};

// ============================================================
// NAVIGATION
// ============================================================
function goStep(n) {
  document.querySelectorAll('.panel').forEach((p, i) => p.classList.toggle('active', i === n));
  document.querySelectorAll('.steps-nav button').forEach((b, i) => {
    b.classList.toggle('active', i === n);
    if (i < n) b.classList.add('done'); else b.classList.remove('done');
  });
  currentStep = n;
  document.getElementById('btn-prev').style.visibility = n === 0 ? 'hidden' : 'visible';
  document.getElementById('btn-next').style.display = n === totalSteps - 1 ? 'none' : '';

  if (n === 2) renderCatalogue();
  if (n === 5) renderReview();
}
function nextStep() { if (currentStep < totalSteps - 1) goStep(currentStep + 1); }
function prevStep() { if (currentStep > 0) goStep(currentStep - 1); }

// ============================================================
// STEP 2: MODULE TOGGLES
// ============================================================
function renderModules() {
  const container = document.getElementById('module-toggles');
  container.innerHTML = '';
  for (const [key, meta] of Object.entries(MODULE_META)) {
    const enabled = state.modules[key].enabled;
    const div = document.createElement('div');
    div.innerHTML = `
      <div class="module-toggle ${enabled ? 'enabled' : ''}" onclick="toggleModule('${key}')">
        <div class="info"><h3>${meta.label}</h3><p>${meta.desc}</p></div>
        <div class="toggle-switch ${enabled ? 'on' : ''}"></div>
      </div>
      <div class="components ${enabled ? 'show' : ''}" id="comp-${key}">
        ${meta.components.map(c => `
          <label><input type="checkbox" ${state.modules[key].components[c] ? 'checked' : ''}
            onchange="toggleComponent('${key}','${c}',this.checked)"> ${c.replace(/_/g, ' ')}</label>
        `).join('')}
      </div>
    `;
    container.appendChild(div);
  }
}

function toggleModule(key) {
  state.modules[key].enabled = !state.modules[key].enabled;
  if (!state.modules[key].enabled) {
    // Clear selections for this module
    for (const id of Object.keys(state.selections)) {
      const item = findCatalogueItem(id);
      if (item && item._module === key) delete state.selections[id];
    }
  }
  renderModules();
}

function toggleComponent(mod, comp, val) {
  state.modules[mod].components[comp] = val;
}

// ============================================================
// STEP 3: CATALOGUE PICKER
// ============================================================
function flattenCatalogueItems(modKey) {
  const modData = CATALOGUE.modules[modKey];
  if (!modData) return [];
  const items = [];
  function walk(obj, category) {
    if (Array.isArray(obj)) {
      for (const item of obj) {
        if (item.id) items.push(Object.assign({}, item, { _module: modKey, _category: category }));
      }
    } else if (typeof obj === 'object') {
      for (const [k, v] of Object.entries(obj)) walk(v, k);
    }
  }
  walk(modData, '');
  return items;
}

let allCatalogueItems = [];

function findCatalogueItem(id) {
  return allCatalogueItems.find(i => i.id === id);
}

function renderCatalogue() {
  // Rebuild flat list
  allCatalogueItems = [];
  const enabledMods = Object.keys(state.modules).filter(k => state.modules[k].enabled);
  for (const mod of enabledMods) {
    allCatalogueItems.push(...flattenCatalogueItems(mod));
  }

  // Tabs
  const tabsEl = document.getElementById('catalogue-tabs');
  tabsEl.innerHTML = '';
  const allMods = ['KYC', 'AML', 'TFS'];
  for (const mod of allMods) {
    const btn = document.createElement('button');
    btn.textContent = mod;
    btn.disabled = !state.modules[mod].enabled;
    btn.className = (state.activeTab === mod && state.modules[mod].enabled) ? 'active' : '';
    btn.onclick = () => { state.activeTab = mod; renderCatalogueContent(); };
    tabsEl.appendChild(btn);
  }

  if (!state.activeTab || !state.modules[state.activeTab]?.enabled) {
    state.activeTab = enabledMods[0] || null;
    tabsEl.querySelectorAll('button').forEach(b => {
      if (b.textContent === state.activeTab) b.className = 'active';
    });
  }

  renderCatalogueContent();
}

function renderCatalogueContent() {
  const container = document.getElementById('catalogue-content');
  if (!state.activeTab) { container.innerHTML = '<p style="color:var(--gray-500)">Enable at least one module to see catalogue items.</p>'; return; }

  // Update tab active state
  document.querySelectorAll('.catalogue-tabs button').forEach(b => b.classList.toggle('active', b.textContent === state.activeTab));

  const searchTerm = (document.getElementById('catalogue-search').value || '').toLowerCase();
  const modData = CATALOGUE.modules[state.activeTab];
  if (!modData) { container.innerHTML = ''; return; }

  container.innerHTML = '';
  const categories = Object.keys(modData);
  for (const cat of categories) {
    const items = flattenCategory(modData[cat], state.activeTab, cat);
    const filtered = items.filter(item => matchesSearch(item, searchTerm));
    if (filtered.length === 0) continue;

    const section = document.createElement('div');
    section.className = 'catalogue-section';
    const allSelected = filtered.every(i => state.selections[i.id]);
    section.innerHTML = `<h3>${formatCategory(cat)} (${filtered.length}) <button onclick="bulkSelect('${state.activeTab}','${cat}',${!allSelected})">${allSelected ? 'Deselect all' : 'Select all'}</button></h3>`;
    for (const item of filtered) {
      section.appendChild(renderCatalogueItem(item));
    }
    container.appendChild(section);
  }
  updateSelectionCount();
}

function flattenCategory(obj, mod, cat) {
  const items = [];
  if (Array.isArray(obj)) {
    for (const item of obj) {
      if (item.id) items.push(Object.assign({}, item, { _module: mod, _category: cat }));
    }
  } else if (typeof obj === 'object') {
    for (const [k, v] of Object.entries(obj)) items.push(...flattenCategory(v, mod, cat + '/' + k));
  }
  return items;
}

function matchesSearch(item, term) {
  if (!term) return true;
  const hay = [item.name || '', item.name_fr || '', item.description || '', item.id, ...(item.tags || [])].join(' ').toLowerCase();
  return hay.includes(term);
}

function renderCatalogueItem(item) {
  const div = document.createElement('div');
  div.className = 'catalogue-item';
  const checked = state.selections[item.id] ? 'checked' : '';
  const desc = item.description || item.name_fr || '';
  const tags = (item.tags || []).map(t => `<span class="tag">${t}</span>`).join('');
  div.innerHTML = `
    <input type="checkbox" ${checked} onchange="toggleSelection('${item.id}',this.checked)">
    <div class="item-info">
      <div class="item-name">${item.name || item.id}</div>
      ${desc ? `<div class="item-desc">${desc}</div>` : ''}
      ${tags ? `<div class="item-tags">${tags}</div>` : ''}
    </div>
  `;
  return div;
}

function toggleSelection(id, checked) {
  if (checked) state.selections[id] = true; else delete state.selections[id];
  updateSelectionCount();
}

function bulkSelect(mod, cat, selectAll) {
  const modData = CATALOGUE.modules[mod];
  const items = flattenCategory(modData[cat], mod, cat);
  const searchTerm = (document.getElementById('catalogue-search').value || '').toLowerCase();
  for (const item of items) {
    if (matchesSearch(item, searchTerm)) {
      if (selectAll) state.selections[item.id] = true; else delete state.selections[item.id];
    }
  }
  renderCatalogueContent();
}

function updateSelectionCount() {
  const count = Object.keys(state.selections).length;
  document.getElementById('selection-count').textContent = `${count} item${count !== 1 ? 's' : ''} selected`;
}

function filterCatalogue() { renderCatalogueContent(); }

function formatCategory(cat) {
  return cat.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

// ============================================================
// STEP 4: TEAM
// ============================================================
const defaultTeam = [
  { name: '', role: 'PM', modules: ['all'] },
  { name: '', role: 'SA', modules: [] },
  { name: '', role: 'FC', modules: [] },
  { name: '', role: 'IE', modules: [] },
];

function renderTeam() {
  if (state.team.length === 0) state.team = JSON.parse(JSON.stringify(defaultTeam));
  const tbody = document.getElementById('team-body');
  tbody.innerHTML = '';
  const enabledMods = Object.keys(state.modules).filter(k => state.modules[k].enabled);
  state.team.forEach((member, i) => {
    const tr = document.createElement('tr');
    const modOptions = ['all', ...enabledMods].map(m =>
      `<option value="${m}" ${member.modules.includes(m) ? 'selected' : ''}>${m}</option>`
    ).join('');
    tr.innerHTML = `
      <td><input type="text" value="${member.name}" onchange="state.team[${i}].name=this.value" placeholder="Full name"></td>
      <td><select onchange="state.team[${i}].role=this.value">
        ${['PM','SA','FC','IE','QA'].map(r => `<option value="${r}" ${member.role===r?'selected':''}>${r}</option>`).join('')}
      </select></td>
      <td><select multiple onchange="state.team[${i}].modules=Array.from(this.selectedOptions).map(o=>o.value)" style="min-height:60px">
        ${modOptions}
      </select></td>
      <td><button class="remove-btn" onclick="removeTeamRow(${i})" title="Remove">&times;</button></td>
    `;
    tbody.appendChild(tr);
  });
}

function addTeamRow() {
  state.team.push({ name: '', role: 'FC', modules: [] });
  renderTeam();
}

function removeTeamRow(i) {
  if (state.team.length <= 1) return;
  state.team.splice(i, 1);
  renderTeam();
}

// ============================================================
// STEP 6: REVIEW & EXPORT
// ============================================================
function renderReview() {
  const el = document.getElementById('review-content');
  const name = document.getElementById('proj-name').value || '(not set)';
  const code = document.getElementById('proj-code').value || '(not set)';
  const enabledMods = Object.keys(state.modules).filter(k => state.modules[k].enabled);
  const selCount = Object.keys(state.selections).length;
  const teamFilled = state.team.filter(m => m.name.trim()).length;

  // Group selections by module
  const selByMod = {};
  for (const id of Object.keys(state.selections)) {
    const item = findCatalogueItem(id);
    const mod = item ? item._module : '?';
    if (!selByMod[mod]) selByMod[mod] = [];
    selByMod[mod].push(item ? (item.name || id) : id);
  }

  let html = `
    <div class="summary-section">
      <h3>Project</h3>
      <div class="kv"><span class="k">Name</span><span>${name}</span></div>
      <div class="kv"><span class="k">Code</span><span>${code}</span></div>
      <div class="kv"><span class="k">Industry</span><span>${document.getElementById('proj-industry').value}</span></div>
      <div class="kv"><span class="k">Go-Live</span><span>${document.getElementById('proj-golive').value || '(not set)'}</span></div>
    </div>
    <div class="summary-section">
      <h3>Modules</h3>
      <div class="kv"><span class="k">Enabled</span><span>${enabledMods.length > 0 ? enabledMods.join(', ') : 'None'}</span></div>
      ${enabledMods.map(m => {
        const comps = Object.entries(state.modules[m].components).filter(([,v])=>v).map(([k])=>k.replace(/_/g,' '));
        return comps.length ? `<div class="kv"><span class="k">${m} components</span><span>${comps.join(', ')}</span></div>` : '';
      }).join('')}
    </div>
    <div class="summary-section">
      <h3>Catalogue Selections (${selCount})</h3>
      ${Object.entries(selByMod).map(([mod, items]) => `
        <div style="margin-bottom:8px"><strong>${mod}</strong> (${items.length})</div>
        <ul class="summary-list">${items.map(n => `<li>${n}</li>`).join('')}</ul>
      `).join('') || '<p style="color:var(--gray-500)">No items selected</p>'}
    </div>
    <div class="summary-section">
      <h3>Team (${teamFilled} members)</h3>
      ${state.team.filter(m=>m.name.trim()).map(m => `
        <div class="kv"><span class="k">${m.role}</span><span>${m.name} (${m.modules.join(', ')})</span></div>
      `).join('') || '<p style="color:var(--gray-500)">No team members configured</p>'}
    </div>
  `;
  el.innerHTML = html;
}

function buildManifest() {
  const enabledMods = Object.keys(state.modules).filter(k => state.modules[k].enabled);

  // Group selections by module
  const selByMod = {};
  for (const id of Object.keys(state.selections)) {
    const item = findCatalogueItem(id);
    const mod = item ? item._module : null;
    if (mod) {
      if (!selByMod[mod]) selByMod[mod] = [];
      selByMod[mod].push(id);
    }
  }

  const modules = {};
  for (const mod of ['KYC', 'AML', 'TFS']) {
    modules[mod] = {
      enabled: state.modules[mod].enabled,
      components: Object.assign({}, state.modules[mod].components),
      catalogue_selections: selByMod[mod] || [],
    };
  }

  return {
    manifest_version: '1.0.0',
    generated_at: new Date().toISOString(),
    project: {
      name: document.getElementById('proj-name').value,
      code: document.getElementById('proj-code').value,
      client: {
        name: document.getElementById('proj-name').value,
        country: document.getElementById('proj-country').value,
        industry: document.getElementById('proj-industry').value,
        jurisdiction: document.getElementById('proj-jurisdiction').value,
      },
      start_date: new Date().toISOString().split('T')[0],
      target_go_live: document.getElementById('proj-golive').value,
    },
    modules: modules,
    team: state.team.filter(m => m.name.trim()).map(m => ({
      name: m.name.trim(),
      role: m.role,
      modules: m.modules,
    })),
    environment: {
      platform_version: document.getElementById('env-version').value,
      kyc_app_url: document.getElementById('env-kyc').value,
      aml_app_url: document.getElementById('env-aml').value,
      backend_url: document.getElementById('env-backend').value,
    },
    seed_data: {
      load_tier1: true,
      load_tier2: true,
    },
  };
}

function downloadManifest() {
  const manifest = buildManifest();
  const json = JSON.stringify(manifest, null, 2);
  const blob = new Blob([json], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'project-manifest.json';
  a.click();
  URL.revokeObjectURL(url);
}

// ============================================================
// INIT
// ============================================================
function init() {
  // Init component state
  for (const [mod, meta] of Object.entries(MODULE_META)) {
    for (const c of meta.components) state.modules[mod].components[c] = false;
  }
  renderModules();
  renderTeam();
}

init();
</script>
</body>
</html>

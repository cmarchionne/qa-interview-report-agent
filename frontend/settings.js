const $ = (id) => document.getElementById(id);

function setStatus(message, isError = false) {
  const el = $('settingsStatus');
  el.textContent = message || '';
  el.style.color = isError ? '#b91c1c' : '#6b7280';
}

function linesToArray(text) {
  const seen = new Set();
  const values = [];
  (text || '').split('\n').forEach((line) => {
    const item = line.trim();
    if (!item) return;
    const key = item.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    values.push(item);
  });
  return values;
}

function arrayToLines(values) {
  return (values || []).join('\n');
}

function collectSettings() {
  return {
    roles: linesToArray($('roles').value),
    seniority_levels: linesToArray($('seniorityLevels').value),
    focus_areas: linesToArray($('focusAreas').value),
  };
}

function renderSettings(settings) {
  $('roles').value = arrayToLines(settings.roles || []);
  $('seniorityLevels').value = arrayToLines(settings.seniority_levels || []);
  $('focusAreas').value = arrayToLines(settings.focus_areas || []);
  updatePreview();
}

function updatePreview() {
  $('settingsPreview').textContent = JSON.stringify(collectSettings(), null, 2);
}

['roles', 'seniorityLevels', 'focusAreas'].forEach((id) => {
  $(id).addEventListener('input', updatePreview);
});

async function loadSettings() {
  setStatus('Caricamento settings...');
  try {
    const response = await fetch('/api/settings', { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Errore durante il caricamento settings');
    renderSettings(data);
    setStatus('Settings caricati.');
  } catch (err) {
    setStatus(String(err.message || err), true);
  }
}

async function saveSettings() {
  const payload = collectSettings();
  if (!payload.roles.length || !payload.seniority_levels.length || !payload.focus_areas.length) {
    setStatus('Ogni sezione deve contenere almeno una voce.', true);
    return;
  }
  setStatus('Salvataggio settings...');
  try {
    const response = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Errore durante il salvataggio settings');
    renderSettings(data.settings || payload);
    setStatus('Settings salvati. Torna alla web app per vedere i dropdown aggiornati.');
  } catch (err) {
    setStatus(String(err.message || err), true);
  }
}

async function resetSettings() {
  const ok = confirm('Ripristinare i valori di default? Le modifiche correnti verranno sovrascritte.');
  if (!ok) return;
  setStatus('Ripristino default...');
  try {
    const response = await fetch('/api/settings/reset', { method: 'POST' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Errore durante il reset settings');
    renderSettings(data.settings || {});
    setStatus('Settings ripristinati ai valori di default.');
  } catch (err) {
    setStatus(String(err.message || err), true);
  }
}

$('saveSettingsBtn').addEventListener('click', saveSettings);
$('reloadSettingsBtn').addEventListener('click', loadSettings);
$('resetSettingsBtn').addEventListener('click', resetSettings);

loadSettings();

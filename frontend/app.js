let parsedRows = [];
let parsedCandidateGuess = "";

const $ = (id) => document.getElementById(id);

function setStatus(id, message, isError = false) {
  const el = $(id);
  el.textContent = message || "";
  el.style.color = isError ? "#b91c1c" : "#6b7280";
}

function updateProviderFields() {
  const provider = $('aiProvider').value;
  document.querySelectorAll('.provider-openai').forEach((el) => {
    el.style.display = provider === 'openai' ? 'block' : 'none';
  });
  document.querySelectorAll('.provider-gemini').forEach((el) => {
    el.style.display = provider === 'gemini' ? 'block' : 'none';
  });
  document.querySelectorAll('.provider-ollama').forEach((el) => {
    el.style.display = provider === 'ollama' ? 'block' : 'none';
  });

  const hints = {
    openai: 'Qualità migliore. Richiede OPENAI_API_KEY configurata prima dell’avvio della web app.',
    gemini: 'Gratis (free tier Google AI Studio) e di alta qualità. Richiede GEMINI_API_KEY configurata prima dell’avvio. Ottieni una chiave su https://aistudio.google.com/apikey',
    ollama: 'Gratis e locale. Richiede Ollama avviato e modello installato. Usa Test Ollama per verificare server/modello e Warm-up per caricare il modello prima del report.',
    mock: 'Gratis, senza AI. Genera un report template-based utile per testare il flusso, ma meno intelligente.'
  };
  setStatus('providerHint', hints[provider] || '');
}

async function loadProviderDefaults() {
  try {
    const response = await fetch('/api/providers');
    const data = await response.json();
    const defaults = data.defaults || {};
    if (defaults.ai_provider) $('aiProvider').value = defaults.ai_provider;
    $('openaiModel').value = defaults.openai_model || 'gpt-4.1-mini';
    $('geminiModel').value = defaults.gemini_model || 'gemini-2.5-flash';
    $('ollamaModel').value = defaults.ollama_model || 'llama3.2:3b';
    $('ollamaUrl').value = defaults.ollama_url || 'http://localhost:11434';
    $('ollamaTimeout').value = defaults.ollama_timeout || '900';
    $('ollamaNumPredict').value = defaults.ollama_num_predict || '1600';
  } catch (_) {
    $('openaiModel').value = 'gpt-4.1-mini';
    $('geminiModel').value = 'gemini-2.5-flash';
    $('ollamaModel').value = 'llama3.2:3b';
    $('ollamaUrl').value = 'http://localhost:11434';
    $('ollamaTimeout').value = '900';
    $('ollamaNumPredict').value = '1600';
  }
  updateProviderFields();
}

$('aiProvider').addEventListener('change', updateProviderFields);
loadProviderDefaults();

function populateSelect(selectId, values, placeholder) {
  const select = $(selectId);
  const currentValue = select.value;
  select.innerHTML = '';
  const first = document.createElement('option');
  first.value = '';
  first.textContent = placeholder;
  select.appendChild(first);
  (values || []).forEach((value) => {
    const option = document.createElement('option');
    option.value = value;
    option.textContent = value;
    select.appendChild(option);
  });
  if (currentValue && (values || []).includes(currentValue)) {
    select.value = currentValue;
  }
}

async function loadInterviewSettings() {
  try {
    const response = await fetch('/api/settings', { cache: 'no-store' });
    const settings = await response.json();
    if (!response.ok) throw new Error(settings.detail || 'Errore durante il caricamento settings');
    populateSelect('roleEvaluated', settings.roles || [], 'Seleziona ruolo');
    populateSelect('seniorityExpected', settings.seniority_levels || [], 'Non specificata');
    populateSelect('mainFocus', settings.focus_areas || [], 'Non specificato');
  } catch (err) {
    console.warn('Settings non disponibili, uso fallback statico.', err);
  }
}

loadInterviewSettings();

function buildOllamaPayload() {
  return {
    ollama_model: $('ollamaModel').value,
    ollama_url: $('ollamaUrl').value,
    ollama_timeout: Number($('ollamaTimeout').value || 900),
    ollama_num_predict: Number($('ollamaNumPredict').value || 1600),
  };
}

function formatOllamaResult(data) {
  const lines = [];
  lines.push(data.message || (data.ok ? 'Operazione completata.' : 'Operazione fallita.'));
  lines.push(`URL: ${data.url || $('ollamaUrl').value}`);
  lines.push(`Modello: ${data.model || $('ollamaModel').value}`);
  if (data.response) lines.push(`Risposta test: ${data.response}`);
  if (data.elapsed_seconds !== undefined) lines.push(`Tempo totale test: ${data.elapsed_seconds}s`);
  if (data.client_elapsed_seconds !== undefined) lines.push(`Tempo chiamata HTTP: ${data.client_elapsed_seconds}s`);
  if (data.ollama_total_duration_seconds !== undefined) lines.push(`Durata Ollama: ${data.ollama_total_duration_seconds}s`);
  if (data.ollama_load_duration_seconds !== undefined) lines.push(`Caricamento modello: ${data.ollama_load_duration_seconds}s`);
  if (data.ollama_prompt_eval_duration_seconds !== undefined) lines.push(`Lettura prompt: ${data.ollama_prompt_eval_duration_seconds}s`);
  if (data.ollama_eval_duration_seconds !== undefined) lines.push(`Generazione: ${data.ollama_eval_duration_seconds}s`);
  if (data.hint) lines.push(`Suggerimento: ${data.hint}`);
  if (data.available_models && data.available_models.length) {
    lines.push(`Modelli disponibili: ${data.available_models.join(', ')}`);
  }
  if (data.detail) lines.push(`Dettaglio: ${data.detail}`);
  return lines.join('\n');
}

async function callOllamaUtility(endpoint, buttonId, runningMessage) {
  const btn = $(buttonId);
  btn.disabled = true;
  setStatus('ollamaStatus', runningMessage);
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildOllamaPayload()),
    });
    const data = await response.json();
    const text = formatOllamaResult(data);
    setStatus('ollamaStatus', text, !data.ok);
    $('reportOutput').value = text;
    if (!response.ok) throw new Error(data.detail || text);
  } catch (err) {
    const msg = String(err.message || err);
    setStatus('ollamaStatus', msg.includes('Failed to fetch') ? 'Backend non raggiungibile. Verifica che la web app sia avviata.' : msg, true);
  } finally {
    btn.disabled = false;
  }
}

$('testOllamaBtn').addEventListener('click', () => {
  callOllamaUtility('/api/ollama-test', 'testOllamaBtn', 'Test Ollama in corso: verifica server, modello e mini-generazione...');
});

$('warmupOllamaBtn').addEventListener('click', () => {
  callOllamaUtility('/api/ollama-warmup', 'warmupOllamaBtn', 'Warm-up Ollama in corso: caricamento modello e keep-alive 30 minuti...');
});

$('parseBtn').addEventListener('click', async () => {
  const fileInput = $('excelFile');
  if (!fileInput.files.length) {
    setStatus('parseStatus', 'Seleziona prima un file Excel.', true);
    return;
  }

  const formData = new FormData();
  formData.append('file', fileInput.files[0]);

  setStatus('parseStatus', 'Lettura Excel in corso...');
  try {
    const response = await fetch('/api/parse-excel', { method: 'POST', body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Errore durante la lettura Excel');

    parsedRows = data.rows || [];
    parsedCandidateGuess = data.candidate_name_guess || '';
    if (!$('candidateName').value && parsedCandidateGuess) $('candidateName').value = parsedCandidateGuess;

    const requiredSections = data.required_sections || [];
    const sectionsFound = data.sections_found || [];
    const missingSections = data.missing_sections || [];
    const emptySections = data.empty_sections || [];
    const sectionCounts = data.section_counts || {};

    let parseMessage = `Parsing completato: ${parsedRows.length} righe estratte da ${data.file_name}.`;
    if (requiredSections.length) {
      parseMessage += ` Sezioni trovate: ${sectionsFound.length}/${requiredSections.length}.`;
    }
    if (missingSections.length) {
      parseMessage += ` Sezioni non rilevate: ${missingSections.join(', ')}.`;
    }
    if (emptySections.length) {
      parseMessage += ` Sezioni rilevate senza righe utili: ${emptySections.join(', ')}.`;
    }
    setStatus('parseStatus', parseMessage, missingSections.length > 0);

    $('previewBox').hidden = false;
    $('previewJson').textContent = JSON.stringify({
      file_name: data.file_name,
      total_rows: parsedRows.length,
      required_sections: requiredSections,
      sections_found: sectionsFound,
      missing_sections: missingSections,
      empty_sections: emptySections,
      section_counts: sectionCounts,
      rows: parsedRows
    }, null, 2);
  } catch (err) {
    parsedRows = [];
    setStatus('parseStatus', err.message, true);
  }
});

function renderProgress(messages, elapsedSeconds, providerLabel) {
  const lines = [];
  lines.push(`Generazione report in corso con ${providerLabel}...`);
  lines.push(`Tempo trascorso: ${elapsedSeconds}s`);
  lines.push('');
  lines.push('Log esecuzione:');
  lines.push('----------------');
  (messages || []).forEach((m) => lines.push(m));
  lines.push('');
  lines.push('Il report finale sostituirà automaticamente questi messaggi appena pronto.');
  return lines.join('\n');
}

async function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchFinalReport(jobId) {
  const response = await fetch(`/api/report-result/${jobId}?_=${Date.now()}`, { cache: 'no-store' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Report finale non trovato');
  return data.report || '';
}

$('generateBtn').addEventListener('click', async () => {
  const provider = $('aiProvider').value;
  const payload = {
    candidate_name: $('candidateName').value,
    role_evaluated: $('roleEvaluated').value,
    seniority_expected: $('seniorityExpected').value,
    main_focus: $('mainFocus').value,
    interview_rows: parsedRows,
    raw_text: $('rawText').value,
    ai_provider: provider,
    openai_model: $('openaiModel').value,
    gemini_model: $('geminiModel').value,
    ollama_model: $('ollamaModel').value,
    ollama_url: $('ollamaUrl').value,
    ollama_timeout: Number($('ollamaTimeout').value || 900),
    ollama_num_predict: Number($('ollamaNumPredict').value || 1600),
    isolated_analysis: $('isolatedAnalysis').checked
  };

  if (!payload.raw_text && parsedRows.length === 0) {
    setStatus('generateStatus', 'Carica un file Excel oppure inserisci testo manuale.', true);
    return;
  }

  const providerLabel = provider === 'openai' ? 'OpenAI' : provider === 'gemini' ? 'Google Gemini' : provider === 'ollama' ? 'Ollama locale' : 'Mock';
  setStatus('generateStatus', `Generazione report con ${providerLabel}...`);
  $('reportOutput').value = renderProgress(['Preparazione richiesta...'], 0, providerLabel);
  $('generateBtn').disabled = true;

  const startedAt = Date.now();
  let jobId = null;

  try {
    const startResponse = await fetch('/api/generate-report-job', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const startData = await startResponse.json();
    if (!startResponse.ok) throw new Error(startData.detail || 'Errore durante avvio job di generazione');
    jobId = startData.job_id;

    let completed = false;
    while (!completed) {
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      const statusResponse = await fetch(`/api/report-status/${jobId}?_=${Date.now()}`, { cache: 'no-store' });
      const statusData = await statusResponse.json();
      if (!statusResponse.ok) throw new Error(statusData.detail || 'Errore durante lettura stato job');

      const messages = statusData.messages || [];
      $('reportOutput').value = renderProgress(messages, elapsed, providerLabel);
      $('reportOutput').scrollTop = $('reportOutput').scrollHeight;

      if (statusData.status === 'completed') {
        let finalReport = statusData.report || '';
        if (!finalReport) {
          $('reportOutput').value = renderProgress([
            ...messages,
            'Job completato, ma il report non è presente nello status. Recupero report finale da endpoint dedicato...'
          ], elapsed, providerLabel);
          finalReport = await fetchFinalReport(jobId);
        }
        if (!finalReport) {
          throw new Error('Job completato ma report vuoto. Controlla runtime/generation.log e runtime/reports/.');
        }
        $('reportOutput').value = finalReport;
        setStatus('generateStatus', `Report generato con ${providerLabel} in ${elapsed}s. Caratteri: ${finalReport.length}.`);
        completed = true;
      } else if (statusData.status === 'failed') {
        throw new Error(statusData.error || 'Errore durante la generazione del report');
      } else {
        setStatus('generateStatus', `Generazione in corso con ${providerLabel}... ${elapsed}s`);
        await sleep(2000);
      }
    }
  } catch (err) {
    const msg = String(err.message || err);
    if (msg.includes('Failed to fetch')) {
      setStatus('generateStatus', 'Errore: impossibile contattare il backend. Verifica che la web app sia avviata. Se hai premuto stop durante la generazione, questo messaggio è normale.', true);
      $('reportOutput').value += '\n\nERRORE: backend non raggiungibile. Controlla runtime/app.log e runtime/generation.log.';
    } else {
      setStatus('generateStatus', msg, true);
      $('reportOutput').value += `\n\nERRORE: ${msg}\n\nControlla anche il file runtime/generation.log.`;
    }
  } finally {
    $('generateBtn').disabled = false;
  }
});

$('copyBtn').addEventListener('click', async () => {
  const text = $('reportOutput').value;
  if (!text) return setStatus('generateStatus', 'Nessun report da copiare.', true);
  await navigator.clipboard.writeText(text);
  setStatus('generateStatus', 'Report copiato negli appunti.');
});

$('downloadBtn').addEventListener('click', () => {
  const text = $('reportOutput').value;
  if (!text) return setStatus('generateStatus', 'Nessun report da scaricare.', true);
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  const name = ($('candidateName').value || 'candidate').replace(/[^a-z0-9_-]+/gi, '_');
  a.href = url;
  a.download = `interview_report_${name}.txt`;
  a.click();
  URL.revokeObjectURL(url);
});

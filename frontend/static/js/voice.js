// Microphone button in the top bar and the "Voz" page (#/voz).
import { voiceApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { esc } from './util.js';
import { VoiceRoutines } from './voice-routines.js';
import { brainView, groups, micView, missingView, modelView, naturalView, talkHelp, testResult } from './voice-view.js';

export class VoiceButton {
  constructor(root) {
    this.root = root;
    this.btn = root.querySelector('#btn-mic');
    this.view = null;
    this.btn.addEventListener('click', () => this._click());
  }

  onVoice(v) {
    this.view = micView(v);
    this.root.hidden = !this.view;
    if (!this.view) return;
    const { cls, icon: name, title } = this.view;
    this.btn.className = `btn btn-icon btn-ghost mic mic-${cls}`;
    this.btn.title = title;
    this.btn.setAttribute('aria-label', title);
    if (this.btn.dataset.shown !== name) {
      this.btn.dataset.shown = name;
      this.btn.innerHTML = icon(name, 18);
    }
  }

  async _click() {
    const action = this.view?.action;
    if (action === 'settings') { location.hash = '#/voz'; return; }
    try {
      if (action === 'listen') await voiceApi.listen();
      if (action === 'cancel') await voiceApi.cancel();
    } catch (e) {
      toast(e.message, 'error');
    }
  }
}

export class VoicePage {
  constructor(root, { agents, voice }) {
    this.agents = agents;
    this.v = voice();
    this.rowsKey = null;
    root.innerHTML = this._html();
    this.el = root.querySelector('.page-voice');
    this.el.addEventListener('click', e => this._onClick(e));
    this.el.addEventListener('change', e => this._onChange(e));
    this.routines = new VoiceRoutines(this.el.querySelector('[data-routines]'), { agents, saved: v => this._done(v) });
    this._sync();
    this._load();
  }

  destroy() { this.gone = true; }

  onVoice(v) { this.v = v; this._sync(); }

  onAgents() { this._rows(); this.routines.onAgents(); }

  async _load() {
    try {
      const v = await voiceApi.get();
      const catalog = await voiceApi.commands();
      if (this.gone) return;
      this.onVoice(v);
      this._commands(catalog);
      this.routines.onCatalog(catalog);
    } catch (e) {
      if (this.gone) return;
      this.el.querySelector('[data-missing]').hidden = false;
      this.el.querySelector('[data-missing] p').textContent = e.status === 404
        ? 'Reinicie o painel para carregar a parte da voz.' : e.message;
    }
  }

  _html() {
    return `<div class="page page-voice">
      <div class="page-head">
        <div>
          <h1>Voz</h1>
          <p>Fale para cuidar dos agentes, dos e-mails e das tarefas. O reconhecimento roda neste PC: nenhum áudio é gravado nem enviado.</p>
        </div>
      </div>

      <section class="panel" data-missing hidden>
        <div class="panel-head"><h2>${icon('download', 15)} Falta instalar</h2></div>
        <div class="vz-body">
          <p data-missing-text></p>
          <progress max="100" hidden></progress>
          <button type="button" class="btn btn-primary" data-do="missing" hidden></button>
        </div>
      </section>

      <p class="vz-alert" data-alert role="alert" hidden></p>

      <div data-main hidden>
        <div class="vz-cols">
          <section class="panel">
            <div class="panel-head"><h2>${icon('mic', 15)} Escuta</h2></div>
            <div class="vz-body">
              <label class="switch-row">
                <span><strong>Usar voz</strong><small>Liga o botão de microfone no topo. O microfone só abre quando você clica.</small></span>
                <input type="checkbox" class="switch" data-set="enabled" />
              </label>
              <label class="switch-row">
                <span><strong>Ativação por voz</strong><small>Deixa o microfone sempre ligado, esperando o nome:
                  “<b data-name></b>, iniciar o email”. Funciona até com o navegador fechado.</small></span>
                <input type="checkbox" class="switch" data-set="wake" />
              </label>
              <div class="field"><label for="vz-name">Nome para chamar</label>
                <input class="input" id="vz-name" data-set="name" maxlength="20" autocomplete="off" spellcheck="false" />
                <small class="vz-err" data-err="name" role="alert"></small></div>
              <div class="field" data-brain hidden><label for="vz-brain">Quem responde</label>
                <select class="input" id="vz-brain" data-set="brain">
                  <option value="local">Só este PC</option>
                  <option value="hibrido">Híbrido: este PC e a IA</option>
                  <option value="nuvem">Só a IA</option></select>
                <p class="hint" data-brain-text></p>
                <dl class="talk-help" data-talk hidden></dl>
                <small class="vz-err" data-err="brain" role="alert"></small></div>
              <div class="field"><label for="vz-mic">Microfone</label>
                <select class="input" id="vz-mic" data-set="mic"></select>
                <small class="vz-err" data-err="mic" role="alert"></small></div>
              <div class="vz-natural" data-model hidden>
                <div class="field"><label for="vz-model">Modelo que entende a fala</label>
                  <select class="input" id="vz-model" data-set="model">
                    <option value="leve">Leve: rápido em qualquer PC</option>
                    <option value="preciso">Preciso: erra menos em frases longas</option></select>
                  <small class="vz-err" data-err="model" role="alert"></small></div>
                <div class="field"><label for="vz-device">Onde processar</label>
                  <select class="input" id="vz-device" data-set="device">
                    <option value="cpu">Processador</option>
                    <option value="gpu">Placa de vídeo (NVIDIA)</option></select>
                  <small class="vz-err" data-err="device" role="alert"></small></div>
                <p class="hint" data-model-text aria-live="polite"></p>
                <progress max="100" hidden></progress>
                <button type="button" class="btn btn-primary btn-sm" data-do="model" hidden></button>
                <small>Tudo roda neste PC. <a href="https://docs.nvidia.com/cuda/eula/index.html" target="_blank" rel="noopener">Licença dos arquivos da NVIDIA</a></small>
              </div>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><h2>${icon('wave', 15)} Resposta</h2></div>
            <div class="vz-body">
              <div class="field"><label for="vz-voice">Voz</label>
                <select class="input" id="vz-voice" data-set="voice"></select>
                <small class="vz-err" data-err="voice" role="alert"></small></div>
              <div class="field"><label for="vz-volume">Volume <output data-volume></output></label>
                <input type="range" id="vz-volume" data-set="volume" min="0" max="100" step="5" />
                <small class="vz-err" data-err="volume" role="alert"></small></div>
              <button type="button" class="btn" data-do="sample">${icon('play', 14)} Ouvir</button>
              <div class="vz-natural" data-natural hidden>
                <strong>Vozes naturais</strong>
                <p class="hint" data-natural-text aria-live="polite"></p>
                <progress max="100" hidden></progress>
                <button type="button" class="btn btn-primary btn-sm" data-do="natural" hidden></button>
                <small>Vozes geradas por IA, com o Supertonic 3.
                  <a href="https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE" target="_blank" rel="noopener">Licença de uso</a></small>
              </div>
            </div>
          </section>
        </div>

        <section class="panel">
          <div class="panel-head"><h2>${icon('bot', 15)} Agentes</h2></div>
          <div class="vz-body">
            <p class="hint">O apelido é um jeito mais curto de chamar. Sem apelido, use o nome do agente. Com a confirmação ligada, só inicia depois de um “sim”.</p>
            <div class="vz-agents" data-agents></div>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><h2>${icon('wand', 15)} Rotinas</h2></div>
          <div class="vz-body">
            <p class="hint">Uma frase sua que faz várias coisas em sequência. Também pode rodar sozinha em um horário.</p>
            <div data-routines></div>
          </div>
        </section>

        <div class="vz-cols">
          <section class="panel">
            <div class="panel-head"><h2>${icon('bell', 15)} Avisos falados</h2></div>
            <div class="vz-body">
              <label class="switch-row">
                <span><strong>Agente que falhou</strong><small>Avisa quando um agente para com erro.</small></span>
                <input type="checkbox" class="switch" data-alert-set="failures" />
              </label>
              <label class="switch-row">
                <span><strong>Lembrete de tarefa</strong><small>Fala junto com a notificação do Windows.</small></span>
                <input type="checkbox" class="switch" data-alert-set="tasks" />
              </label>
              <div class="field"><span class="vz-label">Ficar em silêncio</span>
                <div class="vz-quiet">das <input type="time" class="input" data-alert-set="quiet_from" aria-label="Início do silêncio" />
                  às <input type="time" class="input" data-alert-set="quiet_to" aria-label="Fim do silêncio" /></div>
                <small class="vz-err" data-err="alerts" role="alert"></small>
                <small class="hint">Vale para os avisos. Rotinas com horário tocam sempre. Deixe vazio para avisar a qualquer hora.</small></div>
            </div>
          </section>
          <section class="panel">
            <div class="panel-head"><h2>${icon('info', 15)} O que dá para falar</h2></div>
            <div class="vz-body">
              <p class="hint">Não precisa ser igual: ele entende variações. Quando fica em dúvida, pergunta.</p>
              <div class="vz-commands" data-commands></div>
            </div>
          </section>
        </div>

        <div class="vz-cols">
          <section class="panel">
            <div class="panel-head"><h2>${icon('sparkles', 15)} Testar</h2></div>
            <div class="vz-body">
              <p class="hint">Fale uma frase para ver o que seria feito. Nada é feito.</p>
              <button type="button" class="btn btn-primary" data-do="test">${icon('mic', 14)} <span>Falar</span></button>
              <div class="vz-test" data-test aria-live="polite"></div>
            </div>
          </section>
          <section class="panel">
            <div class="panel-head"><h2>${icon('repeat', 15)} Últimos comandos</h2></div>
            <div class="vz-body"><div class="vz-history" data-history></div></div>
          </section>
        </div>
      </div>
    </div>`;
  }

  /** Show the snapshot, leaving alone the field being edited. */
  _sync() {
    const v = this.v;
    if (!v) return;
    const q = s => this.el.querySelector(s);
    this._box('missing', missingView(v));
    q('[data-main]').hidden = !v.installed;
    q('[data-alert]').hidden = !v.error;
    q('[data-alert]').textContent = v.error?.msg ?? '';
    q('[data-name]').textContent = v.name;
    q('[data-volume]').textContent = `${v.volume}%`;
    this._options(q('#vz-mic'), [['', 'Padrão do Windows'], ...v.mics.map(m => [m, m])], v.mic, v.mics.length);
    this._options(q('#vz-voice'), v.voices.map(m => [m, m]), v.voice, v.voices.length);
    for (const el of this.el.querySelectorAll('[data-set]')) {
      if (el.type === 'checkbox') el.checked = v[el.dataset.set];
      else if (el !== document.activeElement) el.value = v[el.dataset.set];
    }
    q('[data-set="wake"]').disabled = !v.enabled;
    for (const el of this.el.querySelectorAll('[data-alert-set]')) {
      const value = v.alerts?.[el.dataset.alertSet];
      if (el.type === 'checkbox') el.checked = !!value;
      else if (el !== document.activeElement) el.value = value ?? '';
    }
    this.routines.onVoice(v);
    const brain = brainView(v);
    q('[data-brain]').hidden = !brain;
    if (brain) {
      q('[data-brain-text]').textContent = brain.text;
      for (const o of q('#vz-brain').options) o.disabled = brain.locked && o.value !== 'local' && o.value !== v.brain;
    }
    const help = talkHelp(v);
    q('[data-talk]').hidden = !help;
    q('[data-talk]').innerHTML = (help ?? []).map(([how, what]) => `<dt>${esc(how)}</dt><dd>${esc(what)}</dd>`).join('');
    this._box('natural', naturalView(v.natural));
    this._box('model', this.model = modelView(v));
    q('#vz-device option[value="gpu"]').disabled = !v.card && v.device !== 'gpu';
    const ready = v.enabled && ['idle', 'waiting'].includes(v.state);
    q('[data-do="sample"]').disabled = !ready;
    const test = q('[data-do="test"]');
    test.disabled = !ready;
    test.querySelector('span').textContent = { hearing: 'Ouvindo…', thinking: 'Entendendo…' }[v.state] ?? 'Falar';
    q('[data-test]').innerHTML = !v.enabled ? '<p class="hint">Ligue “Usar voz” para testar.</p>'
      : v.test ? `${v.test.text ? `<p>Ouvi: “${esc(v.test.text)}”</p>` : ''}<p><b>${esc(testResult(v.test))}</b></p>` : '';
    q('[data-history]').innerHTML = v.history.length
      ? v.history.map(h => `<div class="vz-row"><time>${esc(h.at)}</time><span>${h.heard ? `“${esc(h.heard)}”` : 'Aviso'}</span><b>${esc(h.did)}</b></div>`).join('')
      : '<p class="hint">Nada ainda. A lista some quando o painel é reiniciado.</p>';
    this._rows();
  }

  _commands({ commands }) {
    this.el.querySelector('[data-commands]').innerHTML = groups(commands).map(([name, list], i) => `
      <details${i ? '' : ' open'}><summary>${esc(name)}</summary><dl>${list.map(c =>
        `<dt>${esc(c.title)}</dt><dd>${c.examples.map(x => `“${esc(x)}”`).join('<br>')}</dd>`).join('')}</dl></details>`).join('');
  }

  /** Something optional to download: what it is, how it is going and the button. */
  _box(what, n) {
    const box = this.el.querySelector(`[data-${what}]`);
    box.hidden = !n;
    if (!n) return;
    const text = box.querySelector(`[data-${what}-text]`);
    if (text.textContent !== n.text) text.textContent = n.text;
    const bar = box.querySelector('progress');
    bar.hidden = n.percent == null;
    bar.value = n.percent ?? 0;
    const button = box.querySelector(`[data-do="${what}"]`);
    button.hidden = !n.button;
    button.textContent = n.button ?? '';
  }

  /** `found`: the list came from the voice process (it is empty while the voice is off). */
  _options(sel, options, value, found) {
    if (sel === document.activeElement) return;
    if (value && !options.some(([k]) => k === value)) options.push([value, found ? `${value} (não encontrado)` : value]);
    const html = options.map(([k, label]) => `<option value="${esc(k)}">${esc(label)}</option>`).join('');
    if (sel.dataset.html !== html) { sel.innerHTML = html; sel.dataset.html = html; }
  }

  _rows() {
    if (!this.v) return;
    const box = this.el.querySelector('[data-agents]');
    const agents = this.agents();
    const key = JSON.stringify(agents.map(a => [a.id, a.name]));
    if (key !== this.rowsKey) {
      this.rowsKey = key;
      box.innerHTML = agents.length ? agents.map(a => `
        <div class="vz-agent" data-agent="${esc(a.id)}">
          <strong>${esc(a.name)}</strong>
          <span><input class="input" data-nick maxlength="40" placeholder="Apelido" autocomplete="off" spellcheck="false"
            aria-label="Apelido de ${esc(a.name)}" /><small class="vz-err" role="alert"></small></span>
          <label class="vz-confirm"><input type="checkbox" class="switch" data-confirm /> Pedir confirmação</label>
        </div>`).join('') : '<p class="hint">Nenhum agente cadastrado ainda.</p>';
    }
    for (const row of box.querySelectorAll('[data-agent]')) {
      const s = this.v.agents[row.dataset.agent] ?? { nick: '', confirm: false };
      const nick = row.querySelector('[data-nick]');
      // A refused nickname stays on screen next to the reason, until it is fixed.
      if (nick !== document.activeElement && !row.classList.contains('is-bad')) nick.value = s.nick;
      row.querySelector('[data-confirm]').checked = s.confirm;
    }
  }

  async _onChange(e) {
    const row = e.target.closest('[data-agent]');
    if (row) return this._saveAgent(row, e.target);
    if (e.target.dataset.alertSet) return this._saveAlert(e.target);
    const field = e.target.dataset.set;
    if (!field) return;
    const el = e.target;
    const err = this.el.querySelector(`[data-err="${field}"]`);
    const value = el.type === 'checkbox' ? el.checked : field === 'volume' ? Number(el.value) : el.value;
    if (err) err.textContent = '';
    try {
      this._done(await voiceApi.set({ [field]: value }));
    } catch (ex) {
      if (err) err.textContent = ex.message; else toast(ex.message, 'error');
      if (el.type === 'checkbox') el.checked = !el.checked;
    }
  }

  async _saveAlert(el) {
    const err = this.el.querySelector('[data-err="alerts"]');
    err.textContent = '';
    try {
      const value = el.type === 'checkbox' ? el.checked : el.value;
      this._done(await voiceApi.set({ alerts: { ...this.v.alerts, [el.dataset.alertSet]: value } }));
    } catch (ex) {
      err.textContent = ex.message;
      if (el.type === 'checkbox') el.checked = !el.checked;
    }
  }

  async _saveAgent(row, target) {
    const nick = row.querySelector('[data-nick]');
    const confirm = row.querySelector('[data-confirm]');
    const saved = this.v.agents[row.dataset.agent]?.nick ?? '';
    const err = row.querySelector('.vz-err');
    // Switching the confirmation must work even with a refused nickname on screen.
    const sent = target === confirm && row.classList.contains('is-bad') ? saved : nick.value;
    try {
      const v = await voiceApi.setAgent(row.dataset.agent, { nick: sent, confirm: confirm.checked });
      if (sent === nick.value) { err.textContent = ''; row.classList.remove('is-bad'); }
      this._done(v);
    } catch (ex) {
      err.textContent = ex.message;
      if (target === confirm) confirm.checked = !confirm.checked; else row.classList.add('is-bad');
    }
  }

  _done(v) { if (!this.gone) this.onVoice(v); }

  async _onClick(e) {
    const what = e.target.closest('[data-do]')?.dataset.do;
    if (!what) return;
    try {
      this._done(await { test: () => voiceApi.listen(true), sample: voiceApi.sample, natural: voiceApi.natural,
        model: () => voiceApi.download(this.model.pack), missing: () => voiceApi.download('leve') }[what]());
    } catch (ex) {
      toast(ex.message, 'error');
    }
  }
}

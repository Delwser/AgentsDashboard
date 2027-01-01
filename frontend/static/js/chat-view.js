/** What the Conversa page shows, as HTML text. No page needed, so it is tested by itself. */
import { icon } from './icons.js';
import { esc } from './util.js';
import { talkHelp } from './voice-view.js';

export const MAX_LINES = 200; // of a change waiting for permission

const NOBODY = { name: 'a IA', levels: ['consultar', 'pastas'], state: 'missing' };
export const current = s => s.providers.find(p => p.id === s.provider) ?? NOBODY;
const oneOf = names => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} ou ${names.at(-1)}`);

// ── Messages ──
const inline = text => esc(text)
  .split(/(`[^`\n]+`)/)
  .map((part, i) => (i % 2 ? `<code>${part.slice(1, -1)}</code>` : part.replace(/\*\*(?=\S)([^*\n]+?)\*\*/g, '<strong>$1</strong>')))
  .join('');

const cells = line => line.trim().replace(/^\||\|$/g, '').split('|').map(c => inline(c.trim()));

function table(rows) {
  const row = (tag, line) => `<tr>${cells(line).map(c => `<${tag}>${c}</${tag}>`).join('')}</tr>`;
  return `<table>${row('th', rows[0])}${rows.slice(2).map(r => row('td', r)).join('')}</table>`;
}

function prose(text) {
  const out = [];
  let list = null;
  const lines = text.split('\n');
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*\|/.test(line) && /^\s*\|[\s:|-]+$/.test(lines[i + 1] ?? '')) {
      let end = i + 2;
      while (/^\s*\|/.test(lines[end] ?? '')) end++;
      out.push(table(lines.slice(i, end)));
      list = null;
      i = end - 1;
      continue;
    }
    const item = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)/);
    if (item) {
      if (!list) out.push(list = []);
      list.push(`<li>${inline(item[1])}</li>`);
      continue;
    }
    list = null;
    const title = line.match(/^#{1,6}\s+(.*)/);
    if (title) out.push(`<p><strong>${inline(title[1])}</strong></p>`);
    else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  return out.map(x => (Array.isArray(x) ? `<ul>${x.join('')}</ul>` : x)).join('');
}

const code = text => `<div class="chat-code"><button type="button" class="btn btn-xs btn-ghost" data-copy>${icon('copy', 12)} Copiar</button><pre><code>${esc(text)}</code></pre></div>`;

/** The little of Markdown that helps reading. Links stay as text: the AI may have read them anywhere. */
export function markdown(text) {
  return text.split(/^```/m).map((part, i) => {
    if (i % 2 === 0) return prose(part);
    const at = part.indexOf('\n');
    return at < 0 ? code(part) : code(part.slice(at + 1).replace(/\n$/, ''));
  }).join('');
}

export const messageHTML = (m, name) => `<div class="chat-msg chat-${m.who === 'me' ? 'me' : 'ai'}">
  <span class="chat-who">${m.who === 'me' ? 'Você' : esc(name)}${m.at ? ` · ${esc(m.at)}` : ''}</span>
  <div class="chat-text">${m.who === 'me' ? esc(m.text) : markdown(m.text)}</div></div>`;

// ── Permission ──
export function askHTML(ask, name) {
  const lines = (sign, text) => (text ? text.split('\n').map(l => [sign, l]) : []);
  const before = lines('-', ask.before), after = lines('+', ask.after);
  // both sides always show up: half for each when they don't fit
  const forAfter = Math.min(after.length, Math.max(MAX_LINES / 2, MAX_LINES - before.length));
  const shown = [...before.slice(0, MAX_LINES - forAfter), ...after.slice(0, forAfter)];
  const missing = before.length + after.length - shown.length;
  return `<div class="chat-ask-head">${icon('alert', 16)}<div><strong>${esc(name)} quer ${ask.tool === 'Write' ? 'gravar' : 'editar'}</strong>
      <span class="mono">${esc(ask.path)}</span></div></div>
    <pre class="chat-diff" tabindex="0">${shown.map(([s, l]) => `<span class="${s === '-' ? 'del' : 'add'}">${s} ${esc(l)}</span>`).join('\n')}</pre>
    ${ask.note ? `<p class="t-warn">${esc(ask.note)}</p>` : ''}
    ${missing ? `<p class="t-err">${missing} linhas não aparecem aqui. Na dúvida, negue.</p>` : ''}
    <div class="chat-ask-actions"><button type="button" class="btn" data-deny="${esc(ask.id)}">Negar</button>
      <button type="button" class="btn btn-primary" data-allow="${esc(ask.id)}">Permitir</button></div>`;
}

// ── Login ──
export function noticeHTML(s) {
  const { id, name } = current(s);
  const check = text => `<button type="button" class="btn" data-check>${text}</button>`;
  const box = (text, actions = '') => `<p>${esc(text)}</p><div class="chat-notice-actions">${actions}</div>`;
  switch (s.login) {
    case 'out': return box(`Seu login em ${name} venceu ou ainda não foi feito.`,
      `<button type="button" class="btn btn-primary" data-login="${esc(id)}">Entrar em ${esc(name)}</button>${check('Já entrei')}`);
    case 'opening': return box('Termine de entrar na janela que abriu. Esta página volta sozinha.');
    case 'missing': return box(`Não achei ${name} neste PC. Instale e toque em Verificar de novo.`, check('Verificar de novo'));
    case 'none': return box(`A Conversa precisa de uma destas ferramentas no PC: ${oneOf(s.providers.map(p => p.name))}. A voz do assistente continua funcionando sem elas.`,
      check('Verificar de novo'));
    case 'checking': return box('Verificando as ferramentas deste PC…');
    default: return '';
  }
}

// ── Settings ──
const STATES = { ready: ['Pronta', 't-ok'], out: ['Falta entrar', 't-warn'], missing: ['Não encontrada', 'muted'] };

export function providerHTML(p, s) {
  const [label, cls] = STATES[p.state];
  const used = p.id === s.provider;
  let action = '';
  if (p.state === 'missing') action = `<a class="btn" href="${esc(p.site)}" target="_blank" rel="noopener noreferrer">${icon('external', 13)} Site oficial</a>`;
  else if (p.state === 'out') action = `<button type="button" class="btn" data-login="${esc(p.id)}">Entrar</button>`;
  else if (!used) action = `<button type="button" class="btn" data-use="${esc(p.id)}">Usar esta</button>`;
  return `<section class="chat-card${used ? ' used' : ''}"><div><h3>${esc(p.name)} <span class="${cls}">${label}</span></h3>
    <p>${p.state === 'missing' ? 'Não achei neste PC. Instale e verifique de novo.' : esc(p.note)}</p></div>
    <div class="chat-card-actions">${used ? `<span class="t-ok">${icon('check', 13)} Em uso</span>` : ''}${action}</div></section>`;
}

export function levelsHTML(s) {
  const p = current(s);
  const can = p.levels.includes('pastas');
  const radio = (value, title, text, off) => `<label class="chat-level"><input type="radio" name="chat-level" value="${value}" ${s.level === value ? 'checked' : ''} ${off ? 'disabled' : ''}/>
    <span><strong>${title}</strong><small>${esc(text)}</small></span></label>`;
  const folders = [...s.folders, ...s.missing].map((f, i) => `<li><span><span class="mono">${esc(f)}</span>${i < s.folders.length ? '' : ' <span class="t-warn">não encontrada agora</span>'}</span><button type="button" class="btn btn-icon btn-ghost btn-sm" data-folder-remove="${i}" title="Tirar esta pasta" aria-label="Tirar esta pasta">${icon('x', 13)}</button></li>`).join('');
  return `${radio('consultar', 'Só consultar', 'Vê os agentes, os registros, as tarefas, a aba Finanças e o uso do PC, e faz no painel o que você pedir. Não abre arquivo nenhum.', false)}
    ${radio('pastas', 'Mexer nas pastas', can ? 'Lê as pastas que você escolher. Para mudar um arquivo, pergunta antes.' : `Com ${p.name} só dá para consultar.`, !can)}
    ${can ? `<ul class="chat-folders">${folders}</ul>
    <button type="button" class="btn btn-sm" data-folder-add>${icon('plus', 13)} Pasta</button>
    <p class="hint">Arquivos de senha e de token ficam bloqueados pelo nome. Uma senha escrita num arquivo comum pode ser lida.</p>` : ''}
    <p class="hint">Mudanças aqui valem a partir da próxima mensagem.</p>`;
}

/** The ways of talking, while there is no message yet. `v`: how the voice is. */
export function helpHTML(v) {
  const help = talkHelp(v);
  return help ? `<dl class="talk-help panel">${help.map(([how, what]) => `<dt>${esc(how)}</dt><dd>${esc(what)}</dd>`).join('')}</dl>` : '';
}

export function aloudHTML(s) {
  const radio = (value, title, text) => `<label class="chat-level"><input type="radio" name="chat-aloud" value="${value}" ${s.aloud === value ? 'checked' : ''}/>
    <span><strong>${title}</strong><small>${text}</small></span></label>`;
  return radio('tudo', 'Resposta inteira', 'Código, tabelas e caminhos de arquivo ficam só na tela.')
    + radio('resumo', 'Só o resumo', 'De uma a três frases. O resto fica na tela.');
}

export function headText(s) {
  if (!s.provider) return 'Escolher a IA';
  const n = s.folders.length;
  return `${current(s).name} · ${s.level === 'pastas' ? `Mexe em ${n} ${n === 1 ? 'pasta' : 'pastas'}` : 'Só consultar'}`;
}

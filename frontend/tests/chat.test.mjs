import test from 'node:test';
import assert from 'node:assert/strict';
import { callState, interrupts } from '../static/js/call-bar.js';
import { ChatPage } from '../static/js/chat.js';
import { MAX_LINES, aloudHTML, askHTML, headText, helpHTML, levelsHTML, markdown, messageHTML, noticeHTML, providerHTML } from '../static/js/chat-view.js';

const claude = { id: 'claude', name: 'Claude Code', state: 'ready', levels: ['consultar', 'pastas'], site: 'https://code.claude.com/docs', note: 'Usa a sua conta do Claude.' };
const other = { ...claude, id: 'outra', name: 'Outra', state: 'missing', levels: ['consultar'], site: 'https://example.com/x' };
const snap = { provider: 'claude', providers: [claude, other], login: 'ok', busy: false, partial: '', messages: [], ask: null,
  error: null, draft: '', level: 'consultar', folders: [], missing: [], speak: true };
const EVIL = '<img src=x onerror="alert(1)">';
const buttons = html => [...html.matchAll(/<button[^>]*?data-(login|check|use|allow|deny|folder-add|folder-remove)\b/g)].map(m => m[1]);
const clean = html => { assert.doesNotMatch(html, /<img/); assert.match(html, /&lt;img/); };

test('whatever comes from the AI is text, never markup', () => {
  for (const t of [EVIL, `\`${EVIL}\``, `**${EVIL}**`, `\`\`\`${EVIL}\n${EVIL}\n\`\`\``, `- ${EVIL}`, `# ${EVIL}`]) clean(markdown(t));
  clean(messageHTML({ who: 'ai', text: EVIL, at: '10:00' }, 'Claude Code'));
  clean(messageHTML({ who: 'me', text: EVIL, at: '10:00' }, 'Claude Code'));
  clean(askHTML({ id: 'a', tool: 'Edit', path: EVIL, before: 'x', after: 'y' }, 'Claude Code'));
  clean(askHTML({ id: 'a', tool: 'Edit', path: 'x', before: EVIL, after: EVIL }, 'Claude Code'));
  assert.doesNotMatch(markdown('[clique](javascript:alert(1)) https://evil.example'), /<a\b|href/);
});

test('code comes with a copy button and keeps its text', () => {
  const html = markdown('Veja:\n```py\na = 1 < 2\n**b**\n```\nfim **forte** e `x`');
  assert.match(html, /<button type="button"[^>]*data-copy/);
  assert.match(html, /<pre><code>a = 1 &lt; 2\n\*\*b\*\*<\/code><\/pre>/);
  assert.match(html, /<strong>forte<\/strong> e <code>x<\/code>/);
  assert.match(markdown('```\nainda chegando'), /<pre><code>ainda chegando/); // an answer still arriving
  assert.match(markdown('- um\n- dois'), /<ul><li>um<\/li><li>dois<\/li><\/ul>/);
});

test('a table is shown as a table', () => {
  const html = markdown('Veja:\n| Agente | Fim |\n|:---|---|\n| Um <b> | 10:00 |\n| Dois |\nfim');
  assert.match(html, /<table><tr><th>Agente<\/th><th>Fim<\/th><\/tr><tr><td>Um &lt;b&gt;<\/td><td>10:00<\/td><\/tr><tr><td>Dois<\/td><\/tr><\/table>/);
  assert.match(html, /<p>fim<\/p>/);
  assert.match(markdown('| só uma linha |'), /<p>\| só uma linha \|<\/p>/);
});

test('what the person writes is shown as written', () => {
  assert.match(messageHTML({ who: 'me', text: '**a**\nb', at: '10:00' }, 'X'), /\*\*a\*\*\nb/);
});

test('the permission shows what changes and never puts Permitir first', () => {
  const html = askHTML({ id: 'a1', tool: 'Edit', path: 'C:\\proj\\app.py', before: 'velha', after: 'nova\noutra' }, 'Claude Code');
  assert.deepEqual(buttons(html), ['deny', 'allow']);
  assert.match(html, /quer editar/);
  assert.match(html, /- velha/);
  assert.match(html, /\+ outra/);
  assert.doesNotMatch(html, /autofocus|type="submit"/);
  assert.match(askHTML({ id: 'a1', tool: 'Write', path: 'x', before: '', after: 'a' }, 'X'), /quer gravar/);
});

test('a long change says how much is not shown', () => {
  const lines = n => Array.from({ length: n }, (_, i) => `l${i}`).join('\n');
  assert.equal(MAX_LINES, 200);
  assert.doesNotMatch(askHTML({ id: 'a', tool: 'Edit', path: 'x', before: lines(100), after: lines(100) }, 'X'), /não aparecem/);
  const html = askHTML({ id: 'a', tool: 'Edit', path: 'x', before: lines(150), after: lines(80) }, 'X');
  assert.match(html, /30 linhas não aparecem/);
  assert.match(html, /\+ l0\b/); // never only what is taken out
});

test('each login state says what to do', () => {
  const at = login => noticeHTML({ ...snap, login });
  assert.equal(at('ok'), '');
  assert.match(at('out'), /Seu login em Claude Code venceu ou ainda não foi feito\./);
  assert.match(at('out'), /Entrar em Claude Code/);
  assert.deepEqual(buttons(at('out')), ['login', 'check']);
  assert.match(at('opening'), /Termine de entrar na janela que abriu\. Esta página volta sozinha\./);
  assert.deepEqual(buttons(at('opening')), []);
  assert.match(at('missing'), /Não achei Claude Code neste PC\./);
  assert.deepEqual(buttons(at('missing')), ['check']);
  assert.match(at('none'), /precisa de uma destas ferramentas no PC: Claude Code ou Outra\./);
  assert.match(at('checking'), /Verificando/);
});

test('each AI has the button that makes sense', () => {
  const card = (state, used = false) => providerHTML({ ...claude, state }, { ...snap, provider: used ? 'claude' : 'outra' });
  assert.deepEqual(buttons(card('ready')), ['use']);
  assert.match(card('ready'), /Pronta/);
  assert.deepEqual(buttons(card('ready', true)), []);
  assert.match(card('ready', true), /Em uso/);
  assert.deepEqual(buttons(card('out')), ['login']);
  assert.match(card('out'), /Falta entrar/);
  assert.deepEqual(buttons(card('missing')), []);
  assert.match(card('missing'), /Não encontrada/);
  assert.deepEqual([...card('missing').matchAll(/href="([^"]*)"/g)].map(m => m[1]), [claude.site]);
  assert.match(card('missing'), /rel="noopener noreferrer"/);
  assert.doesNotMatch(card('ready'), /href/);
});

test('a level the AI does not have is off, with the reason', () => {
  assert.doesNotMatch(levelsHTML(snap), /disabled/);
  const html = levelsHTML({ ...snap, provider: 'outra' });
  assert.match(html, /value="pastas"[^>]*disabled/);
  assert.match(html, /Com Outra só dá para consultar/);
  const open = levelsHTML({ ...snap, level: 'pastas', folders: ['C:\\proj', EVIL] });
  assert.match(open, /value="pastas"[^>]*checked/);
  assert.deepEqual(buttons(open), ['folder-remove', 'folder-remove', 'folder-add']);
  assert.match(open, /Uma senha escrita num arquivo comum pode ser lida\./);
  clean(open);
});

test('the top says who answers and what it can do', () => {
  assert.equal(headText(snap), 'Claude Code · Só consultar');
  assert.equal(headText({ ...snap, level: 'pastas', folders: ['a'] }), 'Claude Code · Mexe em 1 pasta');
  assert.equal(headText({ ...snap, level: 'pastas', folders: ['a', 'b'] }), 'Claude Code · Mexe em 2 pastas');
  assert.equal(headText({ ...snap, provider: '' }), 'Escolher a IA');
});


test('the card carries its own id and the warning', () => {
  const html = askHTML({ id: 'a1', tool: 'Write', path: 'x', before: 'v', after: 'n', note: 'Substitui o <b> inteiro.' }, 'X');
  assert.match(html, /data-deny="a1"/);
  assert.match(html, /data-allow="a1"/);
  assert.match(html, /Substitui o &lt;b&gt; inteiro\./);
});

/** A page without a browser: only what the function under test touches. */
function page(over = {}) {
  const p = Object.create(ChatPage.prototype);
  return Object.assign(p, { s: { ...snap, ask: { id: 'novo' } }, box: { value: '' }, draft: '', _grow() {}, calls: [], askAt: 0 }, over);
}
const press = (name, id) => ({ target: { closest: () => ({ dataset: { [name]: id }, disabled: false }) } });

test('a click answers the card that was on the screen, never the next one', async () => {
  const asked = [];
  const real = globalThis.fetch;
  globalThis.fetch = async url => { asked.push(url); return { status: 200, ok: true, json: async () => null }; };
  try {
    const p = page({ askAt: performance.now() - 5000 });
    await p._click(press('allow', 'antigo'));
    assert.deepEqual(asked, ['/api/chat/ask/antigo']);
    p.askAt = performance.now(); // just appeared: the second half of a double click
    await p._click(press('allow', 'novo'));
    assert.equal(asked.length, 1);
    await p._click(press('deny', 'novo')); // refusing is always safe
    assert.equal(asked.length, 2);
  } finally { globalThis.fetch = real; }
});

test('text that came back is never lost', () => {
  const p = page();
  p._giveBack('primeira');
  assert.equal(p.box.value, 'primeira');
  p._giveBack('primeira'); // the same news again
  assert.equal(p.box.value, 'primeira');
  p.box.value = 'segunda';
  p._giveBack('');
  p._giveBack('outra');
  assert.equal(p.box.value, 'outra\n\nsegunda');
});

test('a folder that is gone shows up, and can be taken off', () => {
  const html = levelsHTML({ ...snap, folders: ['C:\\um'], missing: ['E:\\pendrive'] });
  assert.match(html, /E:\\pendrive/);
  assert.match(html, /não encontrada agora/);
  assert.equal(buttons(html).filter(b => b === 'folder-remove').length, 2);
});


test('a new conversation asks before erasing the one on the screen', async () => {
  const asked = [];
  const real = globalThis.fetch;
  globalThis.fetch = async url => { asked.push(url); return { status: 200, ok: true, json: async () => null }; };
  try {
    const yes = { ...page(), _sure: async () => true }, no = { ...yes, _sure: async () => false };
    for (const [p, messages] of [[no, [{ who: 'me', text: 'oi' }]], [no, []], [yes, [{ who: 'me', text: 'oi' }]]]) {
      Object.setPrototypeOf(p, ChatPage.prototype);
      p.s = { ...snap, messages };
      await p._click({ target: { closest: () => ({ dataset: { new: '' } }) } });
    }
    assert.equal(asked.length, 2); // refused, nothing to lose, accepted
  } finally { globalThis.fetch = real; }
});


test('the call bar says what is going on', () => {
  const on = { ...snap, call: true, busy: false, ask: null };
  assert.equal(callState(on, { state: 'hearing' }).text, 'Ouvindo você');
  assert.equal(callState({ ...on, busy: true }, { state: 'idle' }).text, 'Pensando…');
  assert.equal(callState({ ...on, busy: true }, { state: 'speaking' }).text, 'Falando');
  assert.equal(callState({ ...on, busy: true, ask: { id: 'a' } }, { state: 'idle' }).text, 'Esperando a sua permissão');
  assert.equal(callState({ ...on, call: false }, { state: 'hearing' }), null);
  assert.equal(callState(null, null), null);
});

test('space interrupts only when it is not being used for something else', () => {
  const key = (tag, over = {}) => ({ code: 'Space', repeat: false, target: { tagName: tag, isContentEditable: false }, ...over });
  assert.equal(interrupts(key('BODY')), true);
  for (const tag of ['INPUT', 'TEXTAREA', 'BUTTON', 'SELECT', 'A']) assert.equal(interrupts(key(tag)), false);
  assert.equal(interrupts(key('BODY', { repeat: true })), false);
  assert.equal(interrupts(key('BODY', { code: 'Enter' })), false);
  assert.equal(interrupts(key('DIV', { target: { tagName: 'DIV', isContentEditable: true } })), false);
});

test('how much is spoken can be chosen', () => {
  const html = aloudHTML({ ...snap, aloud: 'resumo' });
  assert.match(html, /value="resumo" checked/);
  assert.match(html, /value="tudo" /);
});


test('the empty page explains the ways of talking, and nothing when the voice is not known yet', () => {
  const html = helpHTML({ name: '<b>Havoc', wake: true, brain: 'hibrido', can_think: true });
  assert.match(html, /<dt>Ligar<\/dt>/);
  assert.match(html, /&lt;b&gt;Havoc/);
  assert.equal(helpHTML(undefined), '');
});

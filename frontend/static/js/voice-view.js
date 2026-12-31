// What the voice looks like, without touching the page (tested in frontend/tests/voice.test.mjs).

const list = (names, last = 'ou') => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} ${last} ${names.at(-1)}`);

/** Microphone button for a /api/voice snapshot; null = the running dashboard has no voice. */
export function micView(v) {
  if (!v) return null;
  const view = (cls, icon, title, action) => ({ cls, icon, title, action });
  if (!v.installed) return view('off', 'micOff', 'A voz ainda não foi instalada. Clique para ver como', 'settings');
  if (!v.enabled) return view('off', 'micOff', 'Voz desligada. Clique para configurar', 'settings');
  // An open microphone always shows, whatever went wrong before.
  if (v.state === 'hearing') return view('hearing', 'mic', 'Ouvindo… Clique para cancelar', 'cancel');
  if (v.state === 'thinking') return view('thinking', 'loader', 'Só um instante…', 'none');
  if (v.state === 'speaking') return view('speaking', 'wave', `${v.name} está falando. Clique para interromper`, 'cancel');
  if (v.state === 'waiting') {
    const problem = v.error ? ` (${v.error.msg})` : '';
    return view('waiting', 'mic', `Microfone ligado, esperando ouvir “${v.name}”. Clique para falar agora${problem}`, 'listen');
  }
  if (v.error?.code === 'mic' || v.error?.code === 'voice') return view('error', 'mic', `${v.error.msg}. Clique para tentar de novo`, 'listen');
  if (v.error) return view('error', 'micOff', v.error.msg, 'settings');
  if (v.state === 'loading') return view('loading', 'loader', 'Carregando a voz…', 'settings');
  return view('idle', 'mic', 'Clique e fale, por exemplo: “iniciar o email”', 'listen');
}

/** What a sentence said in "Testar" would do. */
export function testResult(t) {
  if (!t) return '';
  if (t.kind === 'command' && t.agents.length > 1) return `Perguntaria qual deles: ${list(t.agents)}.`;
  return {
    command: `Faria: ${t.title}.`,
    maybe: `Perguntaria se você quis dizer: ${t.title}.`,
    silence: 'Não ouvi nada.',
    start: `Iniciaria ${t.agents[0]}.`,
    ask: `Perguntaria se é para iniciar ${t.agents[0]}.`,
    choose: `Perguntaria qual deles: ${list(t.agents)}.`,
    unknown: 'Não encontrei esse agente.',
    called: 'Ouvi o nome e esperaria a ordem.',
  }[t.kind] ?? 'Não entendi o que fazer.';
}

/** The natural voices box; null = the running dashboard does not have them. */
export function naturalView(n) {
  if (!n) return null;
  const view = (text, button = null, percent = null) => ({ text, button, percent });
  switch (n.state) {
    case 'downloading': return view(n.percent == null ? 'Começando o download…'
      : `${n.step?.includes('de novo') ? n.step : 'Baixando as vozes'}: ${n.percent}%`, null, n.percent);
    case 'error': return view(n.error, 'Tentar de novo');
    case 'ready': return view('Natural masculina e Natural feminina estão na lista. Funcionam sem internet.');
    default: return view('Duas vozes bem mais parecidas com gente, uma masculina e uma feminina. Rodam neste PC. O download é de cerca de 400 MB, uma vez só.', 'Baixar vozes naturais');
  }
}

// ── routines ──

export const DAYS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'];
/** Steps that need something chosen; the others come from the list of commands. */
export const STEPS_WITH_ARG = [['start', 'Iniciar um agente'], ['stop', 'Parar um agente'], ['goto', 'Abrir uma aba'], ['say', 'Falar um texto']];

/** One step as a sentence. `catalog`: what /api/voice/commands answers. */
export function stepLabel({ do: what, arg }, catalog, agents) {
  if (what === 'say') return `Falar “${arg}”`;
  if (what === 'goto') return `Abrir a aba ${catalog.pages[arg] ?? '?'}`;
  if (what === 'start' || what === 'stop') {
    const name = agents.find(a => a.id === arg)?.name ?? 'um agente que não existe mais';
    return `${what === 'start' ? 'Iniciar' : 'Parar'} ${name}`;
  }
  return catalog.commands.find(c => c.id === what)?.title ?? what;
}

export function whenLabel({ at, days }) {
  if (!at) return 'Só quando você falar';
  const key = days.join('');
  const which = key === '0123456' ? 'Todo dia' : key === '01234' ? 'De segunda a sexta' : list(days.map(d => DAYS[d]), 'e');
  return `${which[0].toUpperCase()}${which.slice(1)} às ${at}`;
}

export const phrasesOf = text => text.split(',').map(p => p.trim()).filter(Boolean);

export function move(items, i, by) {
  const out = [...items];
  const to = i + by;
  if (to >= 0 && to < out.length) [out[i], out[to]] = [out[to], out[i]];
  return out;
}

export function groups(commands) {
  const by = new Map();
  for (const c of commands) by.set(c.group, [...(by.get(c.group) ?? []), c]);
  return [...by];
}

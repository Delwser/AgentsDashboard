// What the voice looks like, without touching the page (tested in frontend/tests/voice.test.mjs).

const list = names => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} ou ${names.at(-1)}`);

/** Microphone button for a /api/voice snapshot; null = the running dashboard has no voice. */
export function micView(v) {
  if (!v) return null;
  const view = (cls, icon, title, action) => ({ cls, icon, title, action });
  if (!v.installed) return view('off', 'micOff', 'A voz ainda não foi instalada. Clique para ver como', 'settings');
  if (!v.enabled) return view('off', 'micOff', 'Voz desligada. Clique para configurar', 'settings');
  // An open microphone always shows, whatever went wrong before.
  if (v.state === 'hearing') return view('hearing', 'mic', 'Ouvindo… Clique para cancelar', 'cancel');
  if (v.state === 'thinking') return view('thinking', 'loader', 'Só um instante…', 'none');
  if (v.state === 'speaking') return view('speaking', 'wave', `${v.name} está falando`, 'none');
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
  return {
    silence: 'Não ouvi nada.',
    start: `Iniciaria ${t.agents[0]}.`,
    ask: `Perguntaria se é para iniciar ${t.agents[0]}.`,
    choose: `Perguntaria qual deles: ${list(t.agents)}.`,
    unknown: 'Não encontrei esse agente.',
    called: 'Ouvi o nome e esperaria a ordem.',
  }[t.kind] ?? 'Não entendi o que fazer.';
}

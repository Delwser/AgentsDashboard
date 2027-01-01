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
    cloud: 'Mandaria para a IA.',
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

/** Who answers what is said after the name; null = a dashboard from before the choice. */
export function brainView(v) {
  if (!v.brain) return null;
  if (!v.can_think) return { locked: true, text: 'Para usar uma IA, instale o módulo Conversa na aba Módulos. Até lá, o assistente só conhece os comandos da lista.' };
  const leaves = 'O áudio fica neste PC. O texto do que você diz depois do nome vai para a IA e gasta o seu plano.';
  return { locked: false, text: {
    local: 'Só os comandos da lista. É o mais rápido, e nada sai deste PC.',
    hibrido: `Os comandos da lista são feitos aqui, na hora. Só o resto vai para a IA. ${leaves}`,
    nuvem: `Tudo vai para a IA, que entende qualquer jeito de pedir, mas demora alguns segundos. ${leaves}`,
  }[v.brain] };
}

/** [how, what happens] of each way of talking to the AI; null = no module Conversa. */
export function talkHelp(v) {
  if (!v?.can_think) return null;
  const then = {
    local: 'Responde só os comandos da lista, neste PC. Para o resto ir para a IA, escolha Híbrido em Quem responde, na página Voz.',
    hibrido: 'O que não estiver na lista de comandos vai para a IA.',
    nuvem: 'Aqui tudo vai para a IA.',
  }[v.brain];
  return [
    ['Ligar', 'Na aba Conversa. É contínua: ela responde e volta a ouvir sozinha, até você dizer “encerrar a chamada”.'],
    [`“${v.name}”`, `De qualquer aba, uma pergunta ou um comando por vez: diga o nome, espere o bipe e fale. ${v.wake ? '' : 'Antes, ligue a Ativação por voz na página Voz. '}${then}`],
    ['Microfone da Conversa', 'Uma mensagem por clique. Ela é enviada quando você faz uma pausa.'],
  ];
}

/** What the voice still needs before anything else; null = nothing. */
export function missingView(v) {
  if (v.installed) return null;
  const view = (text, button = null, percent = null) => ({ text, button, percent });
  const p = v.libraries && v.packs?.leve;
  if (!p) return view('Abra a pasta do painel, dê dois cliques em instalar_voz.bat e, quando terminar, recarregue esta página. O download é de cerca de 500 MB, uma vez só.');
  if (p.state === 'downloading') return view(p.percent == null ? 'Começando o download…'
    : `${p.step && p.step !== 'Baixando' ? p.step : 'Baixando a voz'}: ${p.percent}%`, null, p.percent);
  if (p.state === 'error') return view(p.error, 'Tentar de novo');
  return view('Para o instalador ficar leve, o que entende a sua fala é baixado só por quem quer usar a voz, uma vez só. Depois ele roda neste PC, sem internet.', 'Baixar a voz (486 MB)');
}

const PACKS = { preciso: ['o modelo preciso', 'Baixar o modelo preciso (1,6 GB)'], placa: ['o que a placa precisa', 'Baixar o que a placa precisa (553 MB)'] };

/** What the choice of speech model means on this PC; null = a dashboard from before it. */
export function modelView(v) {
  if (!v.packs) return null;
  const pack = v.model === 'preciso' && v.packs.preciso.state !== 'ready' ? 'preciso'
    : v.device === 'gpu' && v.card && v.packs.placa.state !== 'ready' ? 'placa' : null;
  const view = (text, button = null, percent = null) => ({ text, button, percent, pack });
  if (pack) {
    const p = v.packs[pack];
    if (p.state === 'downloading') return view(p.percent == null ? 'Começando o download…'
      : `${p.step && p.step !== 'Baixando' ? p.step : `Baixando ${PACKS[pack][0]}`}: ${p.percent}%`, null, p.percent);
    if (p.state === 'error') return view(p.error, 'Tentar de novo');
    return view('Falta um download, uma vez só. Até lá, a voz continua como estava.', PACKS[pack][1]);
  }
  if (v.model_problem) return view(v.model_problem);
  if (!v.card) return view(`Este PC não tem placa NVIDIA, então tudo roda no processador.${v.model === 'preciso' ? ' O modelo preciso demora cerca de 9 segundos por frase assim.' : ''}`);
  if (v.device === 'cpu') return view(v.model === 'preciso' ? `No processador, o modelo preciso demora cerca de 9 segundos por frase. Na sua ${v.card}, menos de 1.`
    : `Sua placa é a ${v.card}. Nela, a voz responde mais rápido e o processador fica livre.`);
  return view(`Rodando na ${v.card}. Ocupa cerca de ${v.model === 'preciso' ? '1 GB' : '0,4 GB'} da memória dela enquanto a voz está ligada.${
    v.model === 'preciso' ? '' : ' Para conversar com a IA ou falar longe do microfone, o Preciso erra bem menos.'}`);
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

/** What the installation popup follows: the local AI, the natural voices and the libraries of the agents. */
import { api, emailApi, voiceApi } from './api.js';
import { installs, mountInstallPopup } from './install-popup.js';

const LIBS = 'libs:';
const NO_OUTPUT = 1e9; // an offset past the end: pip writes a lot, and only the reason of an error matters here
const FAILED = 'A instalação não deu certo. Os detalhes estão na página do agente.';

export const libsId = folder => LIBS + folder;

/** What /api/libs answers, in the format of the popup. */
export function libsState({ state, step, elapsed, output = '' }) {
  if (state === 'running') return { state: 'installing', step, percent: null, error: null, elapsed };
  if (state === 'none') return { state: 'ready', step: '', percent: null, error: null };
  if (state !== 'error') return { state, step: '', percent: null, error: null };
  const lines = output.split('\n').map(l => l.trim());
  const why = lines.findLast(l => l.startsWith('ERROR:'))?.slice(6).trim() ?? lines.findLast(l => l.startsWith('Não deu certo:'));
  return { state, step: '', percent: null, error: why ? `${why.slice(0, 200)} (detalhes na página do agente)` : FAILED };
}

/** Follows the installation of an agent's libraries. */
export function followLibs(folder) {
  const id = libsId(folder);
  installs.add({
    id,
    name: `Bibliotecas de ${folder.split(/[\\/]/).filter(Boolean).at(-1) ?? folder}`,
    read: async () => {
      const s = await api.libs(folder, NO_OUTPUT);
      return libsState(s.state === 'error' ? await api.libs(folder) : s);
    },
    retry: () => api.installLibs(folder, false),
  });
  return installs.check(id);
}

/** Called once, before the pages open. */
export function startInstalls() {
  installs.add({ id: 'ai', name: 'IA local', read: emailApi.ai, retry: emailApi.installAi });
  installs.add({ id: 'voice', name: 'Vozes naturais', retry: voiceApi.natural }); // its state comes by the WebSocket
  mountInstallPopup(installs);
  installs.check('ai');
  for (const id of installs.followed) if (id.startsWith(LIBS)) followLibs(id.slice(LIBS.length));
}

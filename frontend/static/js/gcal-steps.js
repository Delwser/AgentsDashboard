import { icon } from './icons.js';
import { esc } from './util.js';

/** What to do before connecting. `st` is /api/gcal: the paths differ between the program and the browser mode. */
export function gcalSteps(st) {
  const guide = st.guide.startsWith('https://')
    ? `<a href="${esc(st.guide)}" target="_blank" rel="noopener">guia no GitHub</a>` : `<code>${esc(st.guide)}</code>`;
  return `
      <ol class="tk-steps">
        <li>Crie um projeto no Google Cloud e ative a Google Calendar API.</li>
        <li>Crie um ID do cliente OAuth do tipo "App para computador".</li>
        <li>Baixe o JSON e salve como <code>${esc(st.client_file)}</code>.</li>
        <li>Publique o app como "Em produção" e volte aqui para conectar.</li>
      </ol>
      <p class="hint">${icon('info', 13)}<span>Guia completo, passo a passo: ${guide}</span></p>`;
}

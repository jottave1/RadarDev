'use strict';
const $ = selector => document.querySelector(selector);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const state = { user: null, sites: [], site: null, tab: 'overview', days: 7, config: {}, request: 0 };
const titles = { overview: ['Visão geral', 'Uma leitura clara de quem chega e do que desperta interesse.'], projects: ['Projetos', 'O tempo dedicado a cada ideia que você colocou no mundo.'], links: ['Links rastreados', 'Uma candidatura, um link. Acompanhe cada conexão.'], settings: ['Configurações', 'Tudo pronto para colocar seu portfólio no radar.'] };
async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { 'Content-Type': 'application/json', ...options.headers } });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Verifique os campos e tente novamente.');
  return data;
}
function post(path, data = {}) { return api(path, { method: 'POST', body: JSON.stringify(data) }); }
function toast(message) { $('#toast').textContent = message; $('#toast').hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => $('#toast').hidden = true, 5000); }
function duration(seconds) { return seconds >= 60 ? `${Math.floor(seconds / 60)}m ${seconds % 60}s` : `${seconds}s`; }
function date(stamp) { return stamp ? new Date(stamp * 1000).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'Ainda não aberto'; }
function modal(content) { $('#modal-content').innerHTML = content; if (!$('#modal').open) $('#modal').showModal(); }
$('#close-modal').onclick = () => $('#modal').close();
$('#modal').addEventListener('click', event => { if (event.target === $('#modal')) $('#modal').close(); });
async function busy(button, action) { button.disabled = true; try { await action(); } catch (error) { toast(error.message); } finally { button.disabled = false; } }
function auth(mode = 'login') {
  const register = mode === 'register';
  modal(`<p class="eyebrow">BEM-VINDO AO SEU RADAR</p><h2>${register ? 'Comece uma nova leitura.' : 'Seu trabalho, em perspectiva.'}</h2><p>${register ? 'Crie sua conta e conecte o primeiro portfólio.' : 'Entre para acompanhar seus projetos.'}</p><form id="auth-form">${register ? '<label>Seu nome<input name="name" required maxlength="80" autocomplete="name" placeholder="Como podemos te chamar?"></label>' : ''}<label>E-mail<input type="email" name="email" required autocomplete="email" placeholder="voce@exemplo.com" maxlength="200"></label><label>Senha<input type="password" name="password" required minlength="8" maxlength="200" autocomplete="${register ? 'new-password' : 'current-password'}" placeholder="Pelo menos 8 caracteres"></label><div class="form-error" role="alert"></div><button class="button" type="submit">${register ? 'Criar conta' : 'Entrar no painel'} ↗</button></form>${state.config.github ? '<a class="github-button" href="/auth/github">Continuar com GitHub ↗</a>' : ''}<div class="modal-foot"><button class="text-button" id="switch-auth">${register ? 'Já tenho conta →' : 'Criar uma conta →'}</button>${state.config.demo ? '<button class="text-button" id="auth-demo">Experimentar demo</button>' : ''}</div>`);
  $('#switch-auth').onclick = () => auth(register ? 'login' : 'register');
  if ($('#auth-demo')) $('#auth-demo').onclick = event => busy(event.target, demo);
  $('#auth-form').onsubmit = async event => {
    event.preventDefault();
    const button = event.target.querySelector('button[type=submit]');
    button.disabled = true;
    try { await post('/api/' + mode, Object.fromEntries(new FormData(event.target))); await enterDashboard(); $('#modal').close(); }
    catch (error) { event.target.querySelector('.form-error').textContent = error.message; }
    finally { button.disabled = false; }
  };
}
async function demo() { await post('/api/demo'); await enterDashboard(); $('#modal').close(); }
async function enterDashboard() {
  state.user = await api('/api/me');
  state.sites = await api('/api/sites');
  state.site = state.sites.find(site => site.id === state.site?.id) || state.sites[0] || null;
  $('#landing').hidden = true; $('#dashboard').hidden = false;
  $('#user-name').textContent = state.user.name;
  $('#demo-banner').hidden = !state.user.demo;
  $('#site-select').innerHTML = state.sites.map(site => `<option value="${escapeHTML(site.id)}">${escapeHTML(site.name)}</option>`).join('') || '<option>Sem portfólios</option>';
  if (state.site) $('#site-select').value = state.site.id;
  history.replaceState(null, '', '/painel');
  await renderTab();
}
async function renderTab() {
  const request = ++state.request;
  $('#page-title').innerHTML = escapeHTML(titles[state.tab][0]) + '<span>.</span>';
  $('#page-description').textContent = titles[state.tab][1];
  $('#workspace-name').textContent = state.site?.name || 'Seu workspace';
  $('#period').hidden = !['overview', 'projects'].includes(state.tab);
  $('#export').hidden = !state.site;
  $('#export').href = state.site ? `/api/sites/${state.site.id}/export` : '#';
  document.querySelectorAll('[data-tab]').forEach(button => button.classList.toggle('active', button.dataset.tab === state.tab));
  const content = $('#dashboard-content');
  if (!state.site) {
    content.innerHTML = '<section class="panel empty"><h2>Seu primeiro portfólio começa aqui.</h2><p>Cadastre o endereço do seu site para gerar a tag de instalação.</p><button class="button" id="empty-site">Adicionar portfólio ↗</button><p><button class="text-button" id="empty-logout">Sair da conta</button></p></section>';
    $('#empty-site').onclick = newSite;
    $('#empty-logout').onclick = signOut;
    return;
  }
  content.innerHTML = '<p class="loading">Buscando uma nova perspectiva…</p>';
  try {
    if (state.tab === 'settings') { renderSettings(); return; }
    if (state.tab === 'links') {
      const links = await api(`/api/sites/${state.site.id}/links`);
      if (request !== state.request) return;
      renderLinks(links); return;
    }
    const data = await api(`/api/sites/${state.site.id}/overview?days=${state.days}`);
    if (request !== state.request) return;
    if (state.tab === 'projects') { renderProjects(data); return; }
    renderOverview(data);
  } catch (error) { if (request === state.request) content.innerHTML = `<div class="panel empty"><h2>Não foi possível carregar.</h2><p>${escapeHTML(error.message)}</p><button id="retry" class="button">Tentar novamente</button></div>`; if ($('#retry')) $('#retry').onclick = renderTab; }
}
function ranking(projects, detailed = false) {
  const max = Math.max(...projects.map(item => item.seconds), 1);
  return projects.length ? projects.map((project, index) => `<div class="ranking-row"><span>${String(index + 1).padStart(2, '0')}</span><div><b>${escapeHTML(project.name)}</b><small>${project.visits} visitas com atenção${detailed ? ` · ${project.clicks || 0} cliques · média de ${duration(Math.round(project.seconds / Math.max(project.visits, 1)))}` : ''}</small><div class="progress"><i style="--value:${Math.round(project.seconds / max * 100)}%"></i></div></div><strong>${duration(project.seconds)}</strong></div>`).join('') : '<p class="empty">Os projetos aparecem quando recebem atenção no portfólio.</p>';
}
function renderOverview(data) {
  const maximum = Math.max(...data.daily.map(day => day.visits), 1);
  const daily = data.daily.length > 14 ? data.daily.filter((_, index) => index % Math.ceil(data.daily.length / 14) === 0) : data.daily;
  $('#dashboard-content').innerHTML = `<div class="metric-grid"><article class="metric accent"><small>Visitas ao portfólio ↗</small><strong>${data.visits}</strong><p>Visitas distintas no período</p></article><article class="metric"><small>Atenção média ◷</small><strong>${duration(data.attention)}</strong><p>Tempo em projetos e seções</p></article><article class="metric"><small>Cliques e conexões ↗</small><strong>${data.clicks}</strong><p>Ações no portfólio</p></article><article class="metric"><small>Projetos no radar ◫</small><strong>${data.projects.length}</strong><p>Projetos que receberam atenção</p></article></div><div class="dash-grid"><section class="panel"><div class="panel-heading"><div><h2>Quem chega ao seu trabalho</h2><p class="panel-sub">Visitas por dia · UTC${data.daily.length > 14 ? ' · amostra visual, exportação completa em CSV' : ''}</p></div><span class="tag">VISITAS</span></div><div class="chart">${daily.map(day => `<div class="chart-column" style="--height:${Math.max(1, day.visits / maximum * 95)}%" title="${escapeHTML(day.date)}: ${day.visits} visitas"><i></i><b>${day.visits}</b><small>${day.date.slice(8)}/${day.date.slice(5, 7)}</small></div>`).join('')}</div></section><section class="panel"><div class="panel-heading"><div><h2>Projetos que conectam</h2><p class="panel-sub">Ordenados por tempo de atenção</p></div><button class="text-button" id="all-projects">↗</button></div>${ranking(data.projects.slice(0, 3))}</section><section class="panel"><div class="panel-heading"><div><h2>Da chegada à conexão</h2><p class="panel-sub">Visitas que realizaram cada ação</p></div><span class="tag">JORNADA</span></div><div class="funnel">${data.funnel.map((step, index) => `<div class="funnel-row"><div><span>${String(index + 1).padStart(2, '0')} / ${escapeHTML(step.name)}</span><strong>${step.value}</strong></div><div class="progress"><i style="--value:${Math.round(step.value / Math.max(data.visits, 1) * 100)}%"></i></div></div>`).join('')}</div></section><section class="panel"><div class="panel-heading"><div><h2>Além das fronteiras</h2><p class="panel-sub">País de origem · sem armazenar IP</p></div><span class="tag">ORIGEM</span></div>${data.countries.length ? data.countries.slice(0, 5).map(country => `<div class="country-row"><span class="country-code">${escapeHTML(country.country)}</span><span>${escapeHTML(({ BR: 'Brasil', PT: 'Portugal', US: 'Estados Unidos', ND: 'Não identificado' })[country.country] || country.country)}</span><strong>${country.visits}</strong><small class="muted">visitas</small></div>`).join('') : '<p class="empty">Os países aparecem junto com as primeiras visitas.</p>'}</section></div>`;
  $('#all-projects').onclick = () => { state.tab = 'projects'; renderTab(); };
}
function renderProjects(data) {
  $('#dashboard-content').innerHTML = `<div class="dash-grid" style="margin-top:0"><section class="panel"><div class="panel-heading"><div><h2>Cada projeto, uma história</h2><p class="panel-sub">Tempo total com o projeto visível</p></div><span class="tag">ATENÇÃO</span></div>${ranking(data.projects, true)}</section><section class="panel"><div class="panel-heading"><div><h2>Próximos passos das visitas</h2><p class="panel-sub">Cliques detectados no portfólio</p></div></div>${Object.entries(data.conversions).map(([name, value]) => `<div class="country-row"><span class="country-code">↗</span><span>${escapeHTML(name)}</span><strong>${value}</strong></div>`).join('') || '<p class="empty">Nenhuma conversão recebida neste período.</p>'}</section></div><section class="panel" style="margin-top:20px"><div class="panel-heading"><h2>Atividade recente</h2><span class="tag">ÚLTIMOS 30 EVENTOS</span></div><div class="table-wrap"><table><thead><tr><th>HORÁRIO</th><th>EVENTO</th><th>PROJETO / AÇÃO</th><th>ATENÇÃO</th></tr></thead><tbody>${data.events.map(item => `<tr><td>${date(item.created)}</td><td><span class="badge">${escapeHTML(item.kind)}</span></td><td>${escapeHTML(item.name || '—')}</td><td>${item.seconds ? duration(item.seconds) : '—'}</td></tr>`).join('')}</tbody></table></div></section>`;
}
function renderLinks(links) {
  $('#dashboard-content').innerHTML = `<section class="panel"><div class="panel-heading"><div><h2>Conexões com endereço próprio</h2><p class="panel-sub">Um aviso é colocado na fila de e-mail na primeira abertura.</p></div><button class="button small" id="add-link">+ Criar link</button></div>${links.length ? `<div class="table-wrap"><table><thead><tr><th>NOME</th><th>LINK</th><th>VISITAS</th><th>PRIMEIRA ABERTURA</th><th>AÇÕES</th></tr></thead><tbody>${links.map(link => `<tr><td><b>${escapeHTML(link.label)}</b></td><td class="url">${escapeHTML(link.url)}</td><td>${link.visits}</td><td>${date(link.opened)}</td><td><button class="text-button copy-link" data-url="${escapeHTML(link.url)}">Copiar</button> <button class="text-button timeline" data-id="${escapeHTML(link.id)}">Jornada ↗</button></td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">Crie um link para uma candidatura, contato ou divulgação.</div>'}</section>`;
  $('#add-link').onclick = () => {
    modal('<p class="eyebrow">UMA NOVA CONEXÃO</p><h2>Crie um link rastreado.</h2><p>Use um nome que ajude você a reconhecer a oportunidade.</p><form id="link-form"><label>Nome do link<input name="label" required maxlength="80" placeholder="Candidatura · Desenvolvedor Python"></label><button class="button">Criar link ↗</button></form>');
    $('#link-form').onsubmit = event => { event.preventDefault(); busy(event.target.querySelector('button'), async () => { await post(`/api/sites/${state.site.id}/links`, Object.fromEntries(new FormData(event.target))); $('#modal').close(); await renderTab(); toast('Link criado. Compartilhe para acompanhar as visitas.'); }); };
  };
  document.querySelectorAll('.copy-link').forEach(button => button.onclick = () => busy(button, async () => { await navigator.clipboard.writeText(button.dataset.url); toast('Link copiado.'); }));
  document.querySelectorAll('.timeline').forEach(button => button.onclick = () => busy(button, async () => {
    const events = await api(`/api/sites/${state.site.id}/timeline/${button.dataset.id}`);
    modal(`<p class="eyebrow">JORNADA DO LINK</p><h2>Da abertura ao interesse.</h2><p>Eventos recebidos, do mais recente ao mais antigo.</p>${events.length ? events.map(item => `<div class="ranking-row"><span>↗</span><div><b>${escapeHTML(item.name || item.kind)}</b><small>${date(item.created)} · ${escapeHTML(item.kind)}</small></div><strong>${item.seconds ? duration(item.seconds) : ''}</strong></div>`).join('') : '<p>Nenhuma visita recebida ainda.</p>'}`);
  }));
}
function renderSettings() {
  const tag = `<script defer src="${location.origin}/t.js?site=${state.site.id}"></script>`;
  $('#dashboard-content').innerHTML = `<div class="settings-stack"><section class="panel"><div class="panel-heading"><div><h2>Conecte seu portfólio</h2><p class="panel-sub">Cole esta tag antes de &lt;/head&gt; no seu site.</p></div><span class="badge">${escapeHTML(state.site.origin)}</span></div><code>${escapeHTML(tag)}</code><button class="button small" id="copy-tag">Copiar tag de instalação</button><p class="panel-sub" style="margin-top:15px">Opcional: use data-project="Meu Projeto" para nomear os cards e data-track="cv" nos links.</p></section><section class="panel"><h2>Integrações da instalação</h2><div class="country-row"><span>Login com GitHub</span><strong>${state.config.github ? 'Configurado' : 'Use uma conta local · OAuth opcional'}</strong></div><div class="country-row"><span>Notificação por e-mail</span><strong>${state.config.email ? 'SMTP configurado' : 'Fila local · SMTP não configurado'}</strong></div><div class="country-row"><span>Apoios ao projeto</span><strong>${state.config.payments ? 'Stripe configurado' : 'Modo demonstração · sem cobrança'}</strong></div><p class="panel-sub">Configure as variáveis de ambiente conforme o README. Nenhuma chave secreta é enviada ao navegador.</p></section><section class="panel"><h2>Seu workspace</h2><p class="panel-sub" style="margin-block:14px">${escapeHTML(state.user.email)} · Os eventos são mantidos no banco local desta instalação.</p><button class="button outline small" id="settings-new-site">+ Adicionar portfólio</button> <button class="text-button" id="settings-logout">Sair da conta →</button>${state.site.id !== 'demo' ? '<p style="margin-top:20px"><button class="text-button danger" id="delete-site">Excluir este portfólio e seus eventos</button></p>' : ''}</section></div>`;
  $('#copy-tag').onclick = event => busy(event.target, async () => { await navigator.clipboard.writeText(tag); toast('Tag copiada.'); });
  $('#settings-new-site').onclick = newSite;
  $('#settings-logout').onclick = signOut;
  if ($('#delete-site')) $('#delete-site').onclick = () => {
    modal('<h2>Excluir este portfólio?</h2><p>Os eventos e links deste portfólio também serão removidos. Esta ação é permanente.</p><button class="button" id="confirm-delete">Confirmar exclusão</button>');
    $('#confirm-delete').onclick = event => busy(event.target, async () => { await api(`/api/sites/${state.site.id}`, { method: 'DELETE' }); state.site = null; $('#modal').close(); await enterDashboard(); });
  };
}
function newSite() {
  modal('<p class="eyebrow">COLOQUE NO RADAR</p><h2>Conecte um portfólio.</h2><p>Informe a origem exata, incluindo https:// e a porta se estiver em desenvolvimento.</p><form id="site-form"><label>Nome do portfólio<input name="name" required maxlength="80" placeholder="Meu portfólio"></label><label>Origem do site<input type="url" name="origin" required placeholder="https://meuportfolio.com"></label><button class="button">Cadastrar portfólio ↗</button></form>');
  $('#site-form').onsubmit = event => { event.preventDefault(); busy(event.target.querySelector('button'), async () => { const site = await post('/api/sites', Object.fromEntries(new FormData(event.target))); state.site = site; state.tab = 'settings'; $('#modal').close(); await enterDashboard(); }); };
}
async function signOut() { await post('/api/logout'); state.user = null; state.site = null; $('#dashboard').hidden = true; $('#landing').hidden = false; history.replaceState(null, '', '/'); }
function support() {
  modal(`<p class="eyebrow">APOIE QUEM CONSTRÓI</p><h2>Um café, novas ideias.</h2><p>${state.config.payments ? 'O pagamento será aberto no checkout seguro do Stripe.' : 'Modo demonstração: você pode experimentar o fluxo sem cobrança.'}</p><form id="support-form"><label>Valor do apoio<select name="amount"><option value="1000">R$ 10,00</option><option value="2000">R$ 20,00</option><option value="5000">R$ 50,00</option></select></label><button class="button">${state.config.payments ? 'Ir para pagamento' : 'Experimentar apoio'} ↗</button></form>`);
  $('#support-form').onsubmit = event => { event.preventDefault(); busy(event.target.querySelector('button'), async () => { const result = await post('/api/donations', { amount: Number(new FormData(event.target).get('amount')) }); if (result.url) location.assign(result.url); else { $('#modal').close(); toast(result.message); } }); };
}
document.querySelectorAll('[data-action]').forEach(button => button.onclick = () => { if (button.dataset.action === 'demo') busy(button, demo); else if (button.dataset.action === 'support') support(); else auth(button.dataset.action); });
document.querySelectorAll('[data-tab]').forEach(button => button.onclick = () => { state.tab = button.dataset.tab; renderTab(); });
$('#site-select').onchange = event => { state.site = state.sites.find(site => site.id === event.target.value); renderTab(); };
$('#period').onchange = event => { state.days = Number(event.target.value); renderTab(); };
$('#refresh').onclick = event => busy(event.currentTarget, renderTab);
$('#new-site').onclick = newSite;
$('#logout').onclick = () => signOut().catch(error => toast(error.message));
(async () => {
  try { state.config = await api('/api/config'); } catch { toast('Servidor indisponível. Atualize a página para tentar novamente.'); }
  if (!state.config.demo) document.querySelectorAll('[data-action="demo"]').forEach(button => { button.hidden = true; });
  try { await enterDashboard(); } catch { if (location.pathname === '/painel') auth(); }
})();

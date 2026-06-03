import './styles.css';
import { routes } from './routes';
import type { WorkbenchRoute } from './routes/types';
import { renderTrajectoryPanel, wireTrajectoryPanel } from './trajectory';

type ServiceState = 'stopped' | 'starting' | 'running' | 'external' | 'exited' | 'error';

interface ServiceRuntime {
  id: string;
  routeId: string;
  title: string;
  description: string;
  command: string;
  cwd: string;
  url: string | null;
  state: ServiceState;
  reachable: boolean;
  managed: boolean;
  pid: number | null;
  uptimeMs: number | null;
  exitCode: number | null;
  signal: string | null;
  lastLine: string;
}

interface RouteRuntime {
  id: string;
  serviceIds: string[];
  running: number;
  total: number;
  states: ServiceState[];
}

interface RuntimePayload {
  routes: RouteRuntime[];
  services: ServiceRuntime[];
}

const root = document.querySelector<HTMLElement>('#app');
if (!root) throw new Error('Missing #app');
const appRoot = root;

let runtime: RuntimePayload = { routes: [], services: [] };
let busyAction = '';

async function refreshRuntime(): Promise<void> {
  try {
    runtime = await fetchJson<RuntimePayload>('/api/status');
    if (!isStandaloneTrajectoryPage()) render();
  } catch (error) {
    renderError(error instanceof Error ? error.message : String(error));
  }
}

function isStandaloneTrajectoryPage(): boolean {
  return window.location.pathname === '/trajectory-viewer' && !!appRoot.querySelector('.trajectory-panel');
}

function render(): void {
  if (window.location.pathname === '/trajectory-viewer') {
    renderTrajectoryPage();
    return;
  }

  appRoot.innerHTML = `
    <section class="shell">
      <section class="content">
        <header class="topline">
          <div>
            <span class="eyebrow">TennisBotCV</span>
            <h1>本机工作台</h1>
          </div>
          <span class="status ${overallStateClass()}">${overallStateText()}</span>
        </header>

        <section class="app-grid">
          ${routes.map((route) => appCard(route)).join('')}
        </section>
      </section>
    </section>
  `;

  wireEvents();
}

function renderTrajectoryPage(): void {
  appRoot.innerHTML = `
    <section class="standalone-page">
      <header class="standalone-head">
        <div>
          <span class="eyebrow">TennisBotCV</span>
          <h1>轨迹报告</h1>
        </div>
        <a class="secondary-link" href="/">返回工作台</a>
      </header>
      ${renderTrajectoryPanel()}
    </section>
  `;
  wireTrajectoryPanel(appRoot, render);
}

function appCard(route: WorkbenchRoute): string {
  const routeRuntime = runtime.routes.find((item) => item.id === route.id);
  const services = route.serviceIds
    .map((id) => serviceById(id))
    .filter((service): service is ServiceRuntime => !!service);
  const href = route.href ?? route.path;
  const hasManagedServices = route.serviceIds.length > 0;
  return `
    <article class="app-card">
      <div class="app-card-head">
        <span class="badge">${escapeHtml(route.badge)}</span>
        <span class="status ${routeStateClass(routeRuntime, route)}">${routeStateText(routeRuntime, route)}</span>
      </div>
      <h2>${escapeHtml(route.title)}</h2>
      <p>${escapeHtml(route.summary)}</p>
      ${services.length ? `
        <div class="service-list">
          ${services.map((service) => serviceStatusRow(service)).join('')}
        </div>
      ` : `
        <div class="service-list">
          <span class="service-row"><span class="dot ready"></span><strong>独立页面</strong><small>按需运行</small></span>
        </div>
      `}
      <code>${escapeHtml(route.command)}</code>
      <div class="service-actions">
        ${hasManagedServices ? `
          <button class="secondary-link" data-route-action="start" data-route-id="${route.id}" ${busyAction ? 'disabled' : ''}>Start</button>
          <button class="secondary-link" data-route-action="stop" data-route-id="${route.id}" ${busyAction ? 'disabled' : ''}>Stop</button>
          <button class="secondary-link" data-route-action="restart" data-route-id="${route.id}" ${busyAction ? 'disabled' : ''}>Restart</button>
        ` : ''}
        <a class="primary-link" href="${escapeHtml(href)}" target="_blank" rel="noreferrer">Open</a>
      </div>
      ${lastRouteLine(services)}
    </article>
  `;
}

function serviceStatusRow(service: ServiceRuntime): string {
  return `
    <span class="service-row">
      <span class="dot ${service.state}"></span>
      <strong>${escapeHtml(service.title)}</strong>
      <small>${escapeHtml(service.state)}</small>
      <em>${service.managed ? `pid ${service.pid ?? '-'}` : service.reachable ? 'external' : 'not running'}</em>
    </span>
  `;
}

function lastRouteLine(services: ServiceRuntime[]): string {
  const service = services.find((item) => item.lastLine);
  return service?.lastLine ? `<div class="last-line">${escapeHtml(service.lastLine)}</div>` : '';
}

function wireEvents(): void {
  appRoot.querySelectorAll<HTMLButtonElement>('[data-route-action]').forEach((button) => {
    button.addEventListener('click', () => {
      const action = button.dataset.routeAction;
      const routeId = button.dataset.routeId;
      if (action && routeId) void runAction(`/api/routes/${routeId}/${action}`);
    });
  });
}

async function runAction(url: string): Promise<void> {
  busyAction = url;
  render();
  try {
    await fetchJson(url, { method: 'POST' });
    await refreshRuntime();
  } finally {
    busyAction = '';
    render();
  }
}

function renderError(message: string): void {
  appRoot.innerHTML = `
    <section class="error-screen">
      <h1>本机工作台 API 未连接</h1>
      <p>${escapeHtml(message)}</p>
      <code>bun run dev:web</code>
    </section>
  `;
}

function serviceById(id: string): ServiceRuntime | undefined {
  return runtime.services.find((service) => service.id === id);
}

function routeStateClass(routeRuntime: RouteRuntime | undefined, route: WorkbenchRoute): string {
  if (!routeRuntime || routeRuntime.total === 0) return route.status;
  if (routeRuntime.states.includes('error')) return 'error';
  if (routeRuntime.running === routeRuntime.total) return 'ready';
  if (routeRuntime.running > 0) return 'partial';
  return 'stopped';
}

function routeStateText(routeRuntime: RouteRuntime | undefined, route: WorkbenchRoute): string {
  if (!routeRuntime || routeRuntime.total === 0) return statusLabel(route.status);
  return `${routeRuntime.running}/${routeRuntime.total} running`;
}

function overallStateClass(): string {
  if (runtime.services.some((service) => service.state === 'error')) return 'error';
  if (runtime.services.some((service) => service.state === 'running' || service.state === 'external')) return 'partial';
  return 'stopped';
}

function overallStateText(): string {
  const running = runtime.services.filter((service) => service.state === 'running' || service.state === 'external').length;
  return `${running}/${runtime.services.length} services running`;
}

function statusLabel(status: WorkbenchRoute['status']): string {
  switch (status) {
    case 'ready':
      return '可运行';
    case 'external':
      return '可启动';
    case 'generated':
      return '生成型';
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.message || response.statusText);
  return data as T;
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

void refreshRuntime();
window.setInterval(() => void refreshRuntime(), 1500);

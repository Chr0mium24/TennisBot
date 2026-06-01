import './styles.css';
import { routes } from './routes';
import type { WorkbenchRoute } from './routes/types';
import { renderTrajectoryPanel, stopTrajectoryPolling, wireTrajectoryPanel } from './trajectory';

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

interface LogsPayload {
  ok: boolean;
  id: string;
  title: string;
  lines: string[];
}

const root = document.querySelector<HTMLElement>('#app');
if (!root) throw new Error('Missing #app');
const appRoot = root;
const routeByPath = new Map(routes.map((route) => [route.path, route]));

let runtime: RuntimePayload = { routes: [], services: [] };
let activeRoute = currentRoute();
let selectedServiceId = activeRoute.serviceIds[0] ?? '';
let logs: LogsPayload | null = null;
let busyAction = '';

function currentRoute(): WorkbenchRoute {
  const path = window.location.pathname === '/' ? routes[0].path : window.location.pathname;
  return routeByPath.get(path) ?? routes[0];
}

function navigate(route: WorkbenchRoute): void {
  if (route.id !== 'trajectory-viewer') stopTrajectoryPolling();
  activeRoute = route;
  selectedServiceId = route.serviceIds[0] ?? '';
  logs = null;
  window.history.pushState({}, '', route.path);
  render();
  void refreshLogs();
}

async function refreshRuntime(): Promise<void> {
  try {
    runtime = await fetchJson<RuntimePayload>('/api/status');
    if (!selectedServiceId || !serviceById(selectedServiceId)) {
      selectedServiceId = activeRoute.serviceIds[0] ?? runtime.services[0]?.id ?? '';
    }
    if (!isTrajectoryViewMounted()) render();
    await refreshLogs();
  } catch (error) {
    renderError(error instanceof Error ? error.message : String(error));
  }
}

function isTrajectoryViewMounted(): boolean {
  return activeRoute.id === 'trajectory-viewer' && !!appRoot.querySelector('.trajectory-panel');
}

async function refreshLogs(): Promise<void> {
  if (!selectedServiceId) return;
  try {
    logs = await fetchJson<LogsPayload>(`/api/services/${encodeURIComponent(selectedServiceId)}/logs`);
    renderLog();
  } catch {
    logs = null;
  }
}

function render(): void {
  const routeRuntime = runtime.routes.find((item) => item.id === activeRoute.id);
  const activeServices = activeRoute.serviceIds
    .map((id) => serviceById(id))
    .filter((service): service is ServiceRuntime => !!service);

  appRoot.innerHTML = `
    <section class="shell">
      <aside class="sidebar">
        <div class="brand">
          <span>TennisBotCV</span>
          <h1>本机工作台</h1>
        </div>
        <nav class="nav">
          ${routes.map((route) => navButton(route)).join('')}
        </nav>
      </aside>
      <section class="content">
        <header class="topline">
          <div>
            <span class="eyebrow">${escapeHtml(activeRoute.owner)}</span>
            <h2>${escapeHtml(activeRoute.title)}</h2>
          </div>
          <span class="status ${routeStateClass(routeRuntime, activeRoute)}">${routeStateText(routeRuntime, activeRoute)}</span>
        </header>

        <section class="route-grid">
          ${routes.map((route) => routeCard(route)).join('')}
        </section>

        <section class="detail">
          <div class="detail-main">
            <span class="badge">${escapeHtml(activeRoute.badge)}</span>
            <h3>${escapeHtml(activeRoute.summary)}</h3>
            <code>${escapeHtml(activeRoute.command)}</code>
          </div>
          <div class="detail-actions">
            ${activeRoute.serviceIds.length ? `
              <button class="primary-link" data-route-action="start" ${busyAction ? 'disabled' : ''}>启动</button>
              <button class="secondary-link" data-route-action="stop" ${busyAction ? 'disabled' : ''}>停止</button>
              <button class="secondary-link" data-route-action="restart" ${busyAction ? 'disabled' : ''}>重启</button>
            ` : ''}
            ${activeRoute.href ? `<a class="secondary-link" href="${activeRoute.href}" target="_blank" rel="noreferrer">打开页面</a>` : ''}
          </div>
        </section>

        ${activeRoute.id === 'trajectory-viewer' ? renderTrajectoryPanel() : activeServices.length ? `
          <section class="services-panel">
            ${activeServices.map((service) => servicePanel(service)).join('')}
          </section>
          <section class="log-panel">
            <div class="log-head">
              <strong>${escapeHtml(selectedServiceTitle())}</strong>
              <span>${logs?.lines.length ?? 0} lines</span>
            </div>
            <pre id="logView">${escapeHtml(logText())}</pre>
          </section>
        ` : `
          <section class="empty-panel">
            <strong>生成型入口</strong>
            <span>这个工具没有常驻服务，需要按命令生成报告后打开 HTML。</span>
          </section>
        `}
      </section>
    </section>
  `;

  wireEvents();
  renderLog();
}

function navButton(route: WorkbenchRoute): string {
  const routeRuntime = runtime.routes.find((item) => item.id === route.id);
  return `
    <button class="${route.id === activeRoute.id ? 'active' : ''}" data-route="${route.id}">
      <span>${escapeHtml(route.badge)}</span>
      ${escapeHtml(route.title)}
      <i class="${routeStateClass(routeRuntime, route)}">${routeStateShort(routeRuntime, route)}</i>
    </button>
  `;
}

function routeCard(route: WorkbenchRoute): string {
  const routeRuntime = runtime.routes.find((item) => item.id === route.id);
  return `
    <button class="route-card ${route.id === activeRoute.id ? 'active' : ''}" data-card-route="${route.id}">
      <span>${escapeHtml(route.badge)}</span>
      <strong>${escapeHtml(route.title)}</strong>
      <small>${escapeHtml(route.summary)}</small>
      <em class="${routeStateClass(routeRuntime, route)}">${routeStateText(routeRuntime, route)}</em>
    </button>
  `;
}

function servicePanel(service: ServiceRuntime): string {
  const selected = service.id === selectedServiceId;
  return `
    <article class="service-panel ${selected ? 'selected' : ''}">
      <button class="service-title" data-log-service="${service.id}">
        <span class="dot ${service.state}"></span>
        <strong>${escapeHtml(service.title)}</strong>
        <small>${escapeHtml(service.state)}</small>
      </button>
      <p>${escapeHtml(service.description)}</p>
      <div class="service-meta">
        <span>${service.managed ? `pid ${service.pid ?? '-'}` : service.reachable ? 'external' : 'not running'}</span>
        <span>${service.uptimeMs ? formatDuration(service.uptimeMs) : '-'}</span>
        <span>${escapeHtml(service.cwd)}</span>
      </div>
      <code>${escapeHtml(service.command)}</code>
      <div class="service-actions">
        <button class="secondary-link" data-service-action="start" data-service-id="${service.id}" ${busyAction ? 'disabled' : ''}>Start</button>
        <button class="secondary-link" data-service-action="stop" data-service-id="${service.id}" ${busyAction ? 'disabled' : ''}>Stop</button>
        <button class="secondary-link" data-service-action="restart" data-service-id="${service.id}" ${busyAction ? 'disabled' : ''}>Restart</button>
        ${service.url ? `<a class="primary-link" href="${service.url}" target="_blank" rel="noreferrer">Open</a>` : ''}
      </div>
      ${service.lastLine ? `<div class="last-line">${escapeHtml(service.lastLine)}</div>` : ''}
    </article>
  `;
}

function wireEvents(): void {
  appRoot.querySelectorAll<HTMLButtonElement>('[data-route]').forEach((button) => {
    button.addEventListener('click', () => {
      const route = routes.find((item) => item.id === button.dataset.route);
      if (route) navigate(route);
    });
  });

  appRoot.querySelectorAll<HTMLElement>('[data-card-route]').forEach((card) => {
    card.addEventListener('click', () => {
      const route = routes.find((item) => item.id === card.dataset.cardRoute);
      if (route) navigate(route);
    });
  });

  appRoot.querySelectorAll<HTMLButtonElement>('[data-route-action]').forEach((button) => {
    button.addEventListener('click', () => {
      const action = button.dataset.routeAction;
      if (action) void runAction(`/api/routes/${activeRoute.id}/${action}`);
    });
  });

  appRoot.querySelectorAll<HTMLButtonElement>('[data-service-action]').forEach((button) => {
    button.addEventListener('click', () => {
      const action = button.dataset.serviceAction;
      const serviceId = button.dataset.serviceId;
      if (action && serviceId) void runAction(`/api/services/${serviceId}/${action}`);
    });
  });

  appRoot.querySelectorAll<HTMLButtonElement>('[data-log-service]').forEach((button) => {
    button.addEventListener('click', () => {
      selectedServiceId = button.dataset.logService ?? selectedServiceId;
      render();
      void refreshLogs();
    });
  });

  if (activeRoute.id === 'trajectory-viewer') {
    wireTrajectoryPanel(appRoot, render);
  }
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

function renderLog(): void {
  const logView = document.querySelector<HTMLPreElement>('#logView');
  if (logView) logView.textContent = logText();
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

function selectedServiceTitle(): string {
  return serviceById(selectedServiceId)?.title ?? '日志';
}

function logText(): string {
  if (!selectedServiceId) return '没有可查看的服务';
  if (!logs) return '加载日志中...';
  return logs.lines.join('\n') || '暂无日志';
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

function routeStateShort(routeRuntime: RouteRuntime | undefined, route: WorkbenchRoute): string {
  if (!routeRuntime || routeRuntime.total === 0) return statusLabel(route.status);
  return `${routeRuntime.running}/${routeRuntime.total}`;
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

function formatDuration(ms: number): string {
  const totalSeconds = Math.floor(ms / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (minutes < 60) return `${minutes}:${String(seconds).padStart(2, '0')}`;
  const hours = Math.floor(minutes / 60);
  return `${hours}:${String(minutes % 60).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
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

window.addEventListener('popstate', () => {
  if (currentRoute().id !== 'trajectory-viewer') stopTrajectoryPolling();
  activeRoute = currentRoute();
  selectedServiceId = activeRoute.serviceIds[0] ?? '';
  render();
  void refreshLogs();
});

void refreshRuntime();
window.setInterval(() => void refreshRuntime(), 1500);

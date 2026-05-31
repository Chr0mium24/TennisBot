import './styles.css';
import { routes } from './routes';
import type { WorkbenchRoute } from './routes/types';

const root = document.querySelector<HTMLElement>('#app');
if (!root) throw new Error('Missing #app');
const appRoot = root;

const routeByPath = new Map(routes.map((route) => [route.path, route]));

function currentRoute(): WorkbenchRoute {
  const path = window.location.pathname === '/' ? routes[0].path : window.location.pathname;
  return routeByPath.get(path) ?? routes[0];
}

function navigate(route: WorkbenchRoute): void {
  window.history.pushState({}, '', route.path);
  render(route);
}

function render(active: WorkbenchRoute = currentRoute()): void {
  appRoot.innerHTML = `
    <section class="shell">
      <aside class="sidebar">
        <div class="brand">
          <span>TennisBotCV</span>
          <h1>本机工作台</h1>
        </div>
        <nav class="nav">
          ${routes.map((route) => `
            <button class="${route.id === active.id ? 'active' : ''}" data-route="${route.id}">
              <span>${route.badge}</span>
              ${route.title}
            </button>
          `).join('')}
        </nav>
      </aside>
      <section class="content">
        <header class="topline">
          <div>
            <span class="eyebrow">${active.owner}</span>
            <h2>${active.title}</h2>
          </div>
          <span class="status ${active.status}">${statusLabel(active.status)}</span>
        </header>
        <section class="route-grid">
          ${routes.map((route) => routeCard(route, route.id === active.id)).join('')}
        </section>
        <section class="detail">
          <div class="detail-main">
            <span class="badge">${active.badge}</span>
            <h3>${active.summary}</h3>
            <code>${active.command}</code>
          </div>
          <div class="detail-actions">
            ${active.href ? `<a class="primary-link" href="${active.href}" target="_blank" rel="noreferrer">打开入口</a>` : ''}
          </div>
        </section>
      </section>
    </section>
  `;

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
}

function routeCard(route: WorkbenchRoute, active: boolean): string {
  return `
    <button class="route-card ${active ? 'active' : ''}" data-card-route="${route.id}">
      <span>${route.badge}</span>
      <strong>${route.title}</strong>
      <small>${route.summary}</small>
    </button>
  `;
}

function statusLabel(status: WorkbenchRoute['status']): string {
  switch (status) {
    case 'ready':
      return '可直接运行';
    case 'external':
      return '外部服务';
    case 'generated':
      return '生成报告';
  }
}

window.addEventListener('popstate', () => render());
render();

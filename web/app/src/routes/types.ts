export interface WorkbenchRoute {
  id: string;
  path: string;
  title: string;
  badge: string;
  summary: string;
  owner: string;
  command: string;
  href?: string;
  status: 'ready' | 'external' | 'generated';
}

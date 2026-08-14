export interface WorkbenchRoute {
  id: string;
  path: string;
  title: string;
  badge: string;
  summary: string;
  owner: string;
  command: string;
  href?: string;
  serviceIds: string[];
  groupStart?: boolean;
  status: 'ready' | 'external' | 'generated';
}

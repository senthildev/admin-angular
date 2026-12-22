export interface BackupItem {
  id: string;
  label: string;
  scope: 'configuration' | 'application';
}

export interface Backup {
  id: string;
  type: 'manual' | 'pre_restore' | 'scheduled';
  scope: 'configuration' | 'application';
  include: string[];
  status: 'pending' | 'processing' | 'completed' | 'failed';
  size: number;
  sha256: string;
  createdBy: string;
  createdAt: string;
  completedAt: string | null;
  error: string;
}

export function formatBytes(n: number): string {
  if (!n) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toFixed(i ? 1 : 0)} ${units[i]}`;
}

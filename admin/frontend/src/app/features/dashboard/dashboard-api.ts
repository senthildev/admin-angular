import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { AdminUser } from '../users/users-api';

export interface DashboardSummary {
  totalUsers: number;
  activeUsers: number;
  recentlyJoined: number;
  totalVisits: number | null;
  totalEvents: number;
  totalBlogs: number;
  publication: { published: number; scheduled: number; draft: number };
  analyticsConfigured: boolean;
  generatedAt: string;
}

export interface DashboardCharts {
  start: string;
  end: string;
  labels: string[];
  registrations: number[];
  published: number[];
  activeVsInactive: { active: number; inactive: number };
  visits: (number | null)[] | null;
  trafficSources: { source: string; sessions: number }[] | null;
}

export interface UpcomingItem {
  id: string;
  kind: 'event' | 'scheduled';
  title: string;
  at: string;
  status: string;
  venue: string;
  route: string;
}

export type RangeKey = '7d' | '30d' | '90d' | 'custom';

@Injectable({ providedIn: 'root' })
export class DashboardApi {
  private readonly api = inject(ApiService);
  summary(): Promise<DashboardSummary> {
    return this.api.get('/dashboard/summary');
  }
  charts(range: RangeKey, start?: string, end?: string): Promise<DashboardCharts> {
    return this.api.get('/dashboard/charts', { range, start, end });
  }
  recentUsers(): Promise<{ items: AdminUser[] }> {
    return this.api.get('/dashboard/recent-users');
  }
  upcoming(): Promise<{ items: UpcomingItem[] }> {
    return this.api.get('/dashboard/upcoming');
  }
}

import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { provideCharts, withDefaultRegisterables } from 'ng2-charts';
import { AuthService } from '../../core/auth/auth.service';
import { DashboardPage } from './dashboard-page';
import { DashboardApi } from './dashboard-api';

describe('DashboardPage', () => {
  it('shows real metrics and "not configured" for missing analytics, never zero', async () => {
    TestBed.configureTestingModule({
      imports: [DashboardPage],
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideNoopAnimations(), provideCharts(withDefaultRegisterables()),
        { provide: AuthService, useValue: { can: () => true, me: signal({ displayName: 'Olivia Owner' }) } },
        { provide: DashboardApi, useValue: {
          summary: vi.fn().mockResolvedValue({ totalUsers: 42, activeUsers: 7, recentlyJoined: 3, totalVisits: null, totalEvents: 2, totalBlogs: 5,
            publication: { published: 4, scheduled: 1, draft: 0 }, analyticsConfigured: false, generatedAt: '' }),
          charts: vi.fn().mockResolvedValue({ start: '2026-10-01', end: '2026-10-07', labels: ['2026-10-01'], registrations: [3], published: [1],
            activeVsInactive: { active: 7, inactive: 35 }, visits: null, trafficSources: null }),
          recentUsers: vi.fn().mockResolvedValue({ items: [] }),
          upcoming: vi.fn().mockResolvedValue({ items: [{ id: 'e1', kind: 'event', title: 'Hiring Day', at: '2026-11-02T10:00:00Z', status: 'published', venue: 'Chennai', route: '/feeds/e1' }] }),
        } }],
    });
    const fixture = TestBed.createComponent(DashboardPage);
    await fixture.whenStable();
    fixture.detectChanges();
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent!;
    expect(text).toContain('42');
    expect(text).toContain('Analytics not configured');
    expect(text).toContain('Hiring Day');
    expect(text).toContain('Olivia');
  });
});

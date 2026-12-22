import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { signal } from '@angular/core';
import { AuthService } from '../../core/auth/auth.service';
import { FeedsApi } from './feeds-api.service';
import { FeedsPage } from './feeds-page';
import { cleanHtml } from './rich-text-editor';
import { slugify } from './feed-editor';
import { utcToZoned, zonedToUtcIso } from './zoned-time';
import { Feed } from './feeds.models';

const feed = (over: Partial<Feed> = {}): Feed => ({
  id: 'f1', title: 'Launch day', slug: 'launch-day', type: 'blog', shortDescription: '', content: '<p>x</p>', featuredImage: null,
  attachments: [], tags: [], category: '', seoTitle: '', seoDescription: '', status: 'draft', scheduledAt: null, publishedAt: null,
  authorUid: 'u1', authorName: 'Olivia', createdAt: '2026-10-20T10:00:00Z', updatedAt: '2026-10-20T10:00:00Z', ...over,
});

describe('feed helpers', () => {
  it('sanitizes editor HTML like the server allow-list', () => {
    const out = cleanHtml('<p onclick="x()">Hi<script>alert(1)</script><a href="javascript:alert(1)">j</a><img src="https://x/a.png" data-asset-id="abc"></p>');
    expect(out).not.toContain('script');
    expect(out).not.toContain('onclick');
    expect(out).not.toContain('javascript');
    expect(out).toContain('data-asset-id="abc"');
  });

  it('slugifies titles', () => {
    expect(slugify('  Héllo, World! 2026 ')).toBe('hello-world-2026');
  });

  it('converts wall-clock time in a zone to UTC and back', () => {
    const iso = zonedToUtcIso(new Date(2026, 10, 3), '10:30', 'Asia/Kolkata');
    expect(iso).toBe('2026-11-03T05:00:00.000Z');
    const back = utcToZoned(iso, 'Asia/Kolkata');
    expect(back.time).toBe('10:30');
    expect(back.date.getDate()).toBe(3);
  });
});

describe('FeedsPage', () => {
  function setup(perms: string[]) {
    const api = {
      list: vi.fn().mockResolvedValue({ items: [feed(), feed({ id: 'f2', title: 'Meetup', type: 'event', status: 'published' })], pagination: { page: 1, page_size: 20, total_items: 2, total_pages: 1 } }),
      bulk: vi.fn().mockResolvedValue({ done: ['f1'], failed: [] }),
    };
    TestBed.configureTestingModule({
      imports: [FeedsPage],
      providers: [
        provideRouter([]),
        provideNoopAnimations(),
        { provide: FeedsApi, useValue: api },
        { provide: AuthService, useValue: { can: (p: string) => perms.includes(p), me: signal(null) } },
      ],
    });
    const fixture = TestBed.createComponent(FeedsPage);
    return { fixture, api };
  }

  it('loads and lists feeds with server-side paging params', async () => {
    const { fixture, api } = setup(['feeds.view', 'feeds.create']);
    await fixture.whenStable();
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(api.list).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 20, sort: 'createdAt', direction: 'desc' }));
    expect(el.querySelectorAll('tr[mat-row]').length).toBe(2);
    expect(el.textContent).toContain('Meetup');
    expect(el.textContent).toContain('New feed');
  });

  it('hides create for read-only users', async () => {
    const { fixture } = setup(['feeds.view']);
    await fixture.whenStable();
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).not.toContain('New feed');
  });
});

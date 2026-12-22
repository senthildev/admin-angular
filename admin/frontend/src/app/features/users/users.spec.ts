import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { AuthService } from '../../core/auth/auth.service';
import { UsersPage } from './users-page';
import { PermissionsPage } from './permissions-page';
import { AdminUser, Role, UsersApi } from './users-api';

const USER: AdminUser = {
  id: 'u1', displayName: 'Asha Rao', username: 'asha', email: 'asha@example.com', phone: '+91 98765 43210', gender: 'female',
  photoURL: '', role: 'editor', status: 'active', emailVerified: true, phoneVerified: false, registeredAt: '2026-10-01T10:00:00Z', lastLoginAt: null,
};
const MEMBER: AdminUser = { ...USER, id: 'c1', displayName: 'Ravi Kumar', email: 'ravi@example.com', role: 'user' };
const ROLES: Role[] = [
  { id: 'super_admin', name: 'Super Admin', description: '', permissions: ['users.view'], rank: 100, system: true, protected: true, userCount: 1, editable: false },
  { id: 'editor', name: 'Editor', description: '', permissions: ['dashboard.view', 'feeds.view'], rank: 50, system: true, protected: false, userCount: 1, editable: true },
];

function authFake(perms: string[]) {
  const set = new Set(perms);
  return { can: (p: string) => set.has(p), me: signal({ uid: 'me', role: 'super_admin' }) };
}

describe('UsersPage', () => {
  let api: Record<string, ReturnType<typeof vi.fn>>;

  beforeEach(() => {
    api = {
      list: vi.fn().mockResolvedValue({ items: [USER, MEMBER], pagination: { page: 1, page_size: 20, total_items: 2, total_pages: 1 } }),
      summary: vi.fn().mockResolvedValue({ total: 1, active: 1, emailVerified: 1, phoneVerified: 0, male: 0, female: 1, otherGenders: 0 }),
      roles: vi.fn().mockResolvedValue({ items: ROLES, yourRank: 100 }),
      bulk: vi.fn().mockResolvedValue({ done: ['u1'], failed: [] }),
    };
    TestBed.configureTestingModule({
      imports: [UsersPage],
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideNoopAnimations(),
        { provide: UsersApi, useValue: api }, { provide: AuthService, useValue: authFake(['users.view', 'users.edit', 'users.create', 'roles.view']) }],
    });
  });

  it('renders users from the API with role names and verification chips', async () => {
    const fixture = TestBed.createComponent(UsersPage);
    await fixture.whenStable();
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent!;
    expect(text).toContain('Asha Rao');
    expect(text).toContain('Editor');
    expect(text).toContain('verified');
    expect(api['list']).toHaveBeenCalledWith(expect.objectContaining({ sort: 'registeredAt', direction: 'desc', page: 1, page_size: 20 }));
    // No export button without users.export
    expect(text).not.toContain('Export');
  });

  it('sends search and filters to the server and resets to the first page', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(UsersPage);
    const page = fixture.componentInstance as unknown as { search: { setValue(v: string): void }; filters: { patchValue(v: object): void } };
    page.search.setValue('asha');
    page.filters.patchValue({ gender: 'female', emailVerified: 'true' });
    await vi.advanceTimersByTimeAsync(400);
    vi.useRealTimers();
    expect(api['list']).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'asha', gender: 'female', emailVerified: 'true', page: 1 }));
  });
});

describe('PermissionsPage', () => {
  it('toggles a permission and saves the role', async () => {
    const updateRole = vi.fn(async (_id: string, body: { permissions: string[] }) => ({ ...ROLES[1], permissions: body.permissions }));
    TestBed.configureTestingModule({
      imports: [PermissionsPage],
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideNoopAnimations(),
        { provide: AuthService, useValue: authFake(['roles.view', 'roles.edit', 'feeds.edit']) },
        { provide: UsersApi, useValue: {
          permissions: vi.fn().mockResolvedValue({ modules: [{ id: 'feeds', label: 'Feeds', actions: ['view', 'edit'] }], all: ['feeds.view', 'feeds.edit'] }),
          roles: vi.fn().mockResolvedValue({ items: ROLES, yourRank: 100 }), updateRole,
        } }],
    });
    const fixture = TestBed.createComponent(PermissionsPage);
    await fixture.whenStable();
    fixture.detectChanges();
    const page = fixture.componentInstance as unknown as { roleId(): string; toggle(p: string, on: boolean): void; dirty(): boolean; save(): Promise<void> };
    expect(page.roleId()).toBe('editor');
    page.toggle('feeds.edit', true);
    expect(page.dirty()).toBe(true);
    await page.save();
    expect(updateRole).toHaveBeenCalledWith('editor', { permissions: expect.arrayContaining(['dashboard.view', 'feeds.view', 'feeds.edit']) });
    expect(page.dirty()).toBe(false);
  });
});

import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { ListParams, PageResult } from '../../core/models/api.models';

export type UserStatus = 'active' | 'inactive' | 'suspended' | 'deleted';
export type Gender = 'male' | 'female' | 'non_binary' | 'other' | 'prefer_not_to_say' | '';

export interface AdminUser {
  id: string;
  displayName: string;
  username: string;
  email: string;
  phone: string;
  gender: Gender;
  photoURL: string;
  role: string;
  status: UserStatus;
  emailVerified: boolean;
  phoneVerified: boolean;
  registeredAt: string | null;
  lastLoginAt: string | null;
  address?: string;
  state?: string;
  postalCode?: string;
  country?: string;
  language?: string;
  timezone?: string;
  source?: string;
}

export interface AuditEntry {
  id: string;
  action: string;
  summary: string;
  actorEmail: string;
  actorUid: string;
  resourceType: string;
  resourceId: string;
  severity: string;
  createdAt: string;
  ip?: string;
}

export interface LoginEntry {
  id: string;
  browser: string;
  os: string;
  device: string;
  method: string;
  createdAt: string;
  lastSeenAt: string;
  revokedAt: string | null;
  ip: string;
}

export interface UserDetail extends AdminUser {
  auth: { disabled: boolean; providers: string[]; emailVerified: boolean; phone: string; lastSignInAt: string | null; createdAt: string | null } | null;
  roleInfo: { id: string; name: string; rank: number; permissionCount: number };
  activity: AuditEntry[];
  logins: LoginEntry[];
}

export interface UserSummary {
  total: number;
  active: number;
  emailVerified: number;
  phoneVerified: number;
  male: number;
  female: number;
  otherGenders: number;
}

export interface Role {
  id: string;
  name: string;
  description: string;
  permissions: string[];
  rank: number;
  system: boolean;
  protected: boolean;
  userCount: number;
  editable: boolean;
}

export interface PermissionModule {
  id: string;
  label: string;
  actions: string[];
}

export const GENDERS: { value: Gender; label: string }[] = [
  { value: 'female', label: 'Female' },
  { value: 'male', label: 'Male' },
  { value: 'non_binary', label: 'Non-binary' },
  { value: 'other', label: 'Other' },
  { value: 'prefer_not_to_say', label: 'Prefer not to say' },
];

export function genderLabel(g: string): string {
  return GENDERS.find((x) => x.value === g)?.label ?? '—';
}

/** Typed client for /users, /roles and /permissions. */
@Injectable({ providedIn: 'root' })
export class UsersApi {
  private readonly api = inject(ApiService);

  list(params: ListParams): Promise<PageResult<AdminUser>> {
    return this.api.get('/users', params);
  }
  summary(): Promise<UserSummary> {
    return this.api.get('/users/summary');
  }
  get(id: string): Promise<UserDetail> {
    return this.api.get(`/users/${id}`);
  }
  create(body: Record<string, unknown>): Promise<AdminUser> {
    return this.api.post('/users', body);
  }
  update(id: string, body: Record<string, unknown>): Promise<AdminUser> {
    return this.api.patch(`/users/${id}`, body);
  }
  setStatus(id: string, status: UserStatus): Promise<AdminUser> {
    return this.api.post(`/users/${id}/status`, { status });
  }
  assignRole(id: string, role: string): Promise<AdminUser> {
    return this.api.post(`/users/${id}/role`, { role });
  }
  remove(id: string): Promise<{ ok: boolean }> {
    return this.api.delete(`/users/${id}`);
  }
  bulk(action: 'activate' | 'deactivate' | 'assign_role' | 'delete', ids: string[], role = ''): Promise<{ done: string[]; failed: { id: string; message: string }[] }> {
    return this.api.post('/users/bulk', { action, ids, role });
  }
  notify(id: string, title: string, body: string): Promise<{ ok: boolean }> {
    return this.api.post(`/users/${id}/notify`, { title, body });
  }
  sync(pageToken?: string): Promise<{ processed: number; created: number; updated: number; nextPageToken: string | null }> {
    return this.api.post(`/users/sync${pageToken ? `?pageToken=${encodeURIComponent(pageToken)}` : ''}`);
  }
  exportCsv(params: ListParams): Promise<Blob> {
    return this.api.download('/users/export', params);
  }

  roles(): Promise<{ items: Role[]; yourRank: number }> {
    return this.api.get('/roles');
  }
  permissions(): Promise<{ modules: PermissionModule[]; all: string[] }> {
    return this.api.get('/permissions');
  }
  createRole(body: Partial<Role>): Promise<Role> {
    return this.api.post('/roles', body);
  }
  updateRole(id: string, body: Partial<Role>): Promise<Role> {
    return this.api.patch(`/roles/${id}`, body);
  }
  deleteRole(id: string): Promise<{ ok: boolean }> {
    return this.api.delete(`/roles/${id}`);
  }
}

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export interface SecurityOverview {
  email: string;
  emailVerified: boolean;
  phone: string;
  phoneVerified: boolean;
  passwordChangedAt: string | null;
  twoFactorEnabled: boolean;
  twoFactorEnabledAt: string | null;
  recoveryCodesRemaining: number;
}

export interface SessionInfo {
  id: string;
  browser: string;
  os: string;
  device: string;
  method: string;
  createdAt: string;
  lastSeenAt: string;
  current: boolean;
  status: 'active' | 'revoked' | 'expired';
}

export function passwordStrength(p: string): { score: number; label: string } {
  let score = 0;
  if (p.length >= 12) score++;
  if (p.length >= 16) score++;
  if (/[A-Z]/.test(p) && /[a-z]/.test(p)) score++;
  if (/\d/.test(p)) score++;
  if (/[^A-Za-z0-9]/.test(p)) score++;
  return { score, label: ['Very weak', 'Weak', 'Fair', 'Good', 'Strong', 'Very strong'][score]! };
}

export const SHARED_STYLES = `
  :host { display: block; }
  .body { display: grid; gap: 12px; }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
  .muted { color: var(--adm-text-muted); margin: 0; }
  .small { font-size: 12.5px; }
  mat-form-field { width: 100%; }
  mat-progress-spinner { display: inline-block; margin-right: 6px; }
`;

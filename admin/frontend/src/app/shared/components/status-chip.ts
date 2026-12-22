import { Component, computed, input } from '@angular/core';

const TONES: Record<string, 'success' | 'warning' | 'error' | 'neutral' | 'primary'> = {
  active: 'success', verified: 'success', published: 'success', paid: 'success', captured: 'success', success: 'success',
  completed: 'success', delivered: 'success', sent: 'success', configured: 'success', enabled: 'success', live: 'success',
  pending: 'warning', scheduled: 'warning', draft: 'neutral', processing: 'warning', queued: 'warning', created: 'neutral',
  unverified: 'warning', trialing: 'primary', test: 'warning', partial: 'warning', refunded: 'neutral',
  inactive: 'neutral', archived: 'neutral', cancelled: 'neutral', canceled: 'neutral', expired: 'neutral', disabled: 'neutral',
  unconfigured: 'neutral', unpublished: 'neutral',
  failed: 'error', error: 'error', suspended: 'error', deleted: 'error', rejected: 'error', overdue: 'error', blocked: 'error',
};

/** Consistent status chip: tone derived from the status word unless given. */
@Component({
  selector: 'adm-status-chip',
  template: `<span class="chip" [attr.data-tone]="toneValue()"><span class="dot" aria-hidden="true"></span>{{ label() || status() }}</span>`,
  styles: `
    .chip { display: inline-flex; align-items: center; gap: 6px; height: 24px; padding: 0 10px; border-radius: 999px;
      font-size: 12px; font-weight: 600; text-transform: capitalize; white-space: nowrap; }
    .dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
    [data-tone='success'] { background: var(--adm-success-soft); color: color-mix(in srgb, var(--adm-success) 80%, var(--adm-text)); }
    [data-tone='warning'] { background: var(--adm-warning-soft); color: color-mix(in srgb, var(--adm-warning) 55%, var(--adm-text)); }
    [data-tone='error'] { background: var(--adm-error-soft); color: color-mix(in srgb, var(--adm-error) 85%, var(--adm-text)); }
    [data-tone='primary'] { background: var(--adm-primary-soft); color: var(--adm-primary-strong); }
    [data-tone='neutral'] { background: var(--adm-neutral-soft); color: var(--adm-text-muted); }
  `,
})
export class StatusChip {
  readonly status = input.required<string>();
  readonly label = input('');
  readonly tone = input<'success' | 'warning' | 'error' | 'neutral' | 'primary' | null>(null);
  protected readonly toneValue = computed(() => this.tone() ?? TONES[(this.status() || '').toLowerCase().replace(/\s+/g, '_')] ?? 'neutral');
}

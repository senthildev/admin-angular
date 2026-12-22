import { Component, DestroyRef, computed, effect, inject, input, output, signal, untracked } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatHint, MatLabel, MatError } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatRadioButton, MatRadioGroup } from '@angular/material/radio';
import { MatIcon } from '@angular/material/icon';
import { MatTabsModule } from '@angular/material/tabs';
import { MatChipRow, MatChipGrid, MatChipRemove } from '@angular/material/chips';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { Audience, CHANNEL_TYPES, ChannelConfig, ChannelMessage, ChannelType, Estimate, MessageTemplate, Recipient, RenderedPreview } from './channels.models';
import { CHANNEL_META } from './channel-fields';
import { ChannelsService } from './channels.service';
import { VARIABLES } from './templates-panel';

const ROLES = [
  { id: '', label: 'Any role' }, { id: 'user', label: 'User' }, { id: 'editor', label: 'Editor' }, { id: 'support_agent', label: 'Support Agent' },
  { id: 'analyst', label: 'Analyst' }, { id: 'admin', label: 'Admin' }, { id: 'super_admin', label: 'Super Admin' },
];

interface Draft {
  templateId: string;
  subject: string;
  body: string;
}

/** Unified composer: channels → recipients → message → schedule & send. */
@Component({
  selector: 'adm-composer',
  imports: [DecimalPipe, ReactiveFormsModule, MatButton, MatFormField, MatHint, MatLabel, MatError, MatInput, MatSelect, MatOption,
    MatCheckbox, MatRadioGroup, MatRadioButton, MatIcon, MatTabsModule, MatChipGrid, MatChipRow, MatChipRemove, MatProgressSpinner],
  templateUrl: './composer.html',
  styleUrl: './composer.scss',
})
export class Composer {
  private readonly svc = inject(ChannelsService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);

  readonly configs = input.required<ChannelConfig[]>();
  readonly sent = output<string>();

  protected readonly meta = CHANNEL_META;
  protected readonly variables = VARIABLES;
  protected readonly roles = ROLES;
  protected readonly title = new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(120)] });
  protected readonly selected = signal<ChannelType[]>([]);

  // Audience
  protected readonly mode = signal<Audience['mode']>('all');
  protected readonly role = signal('');
  protected readonly search = new FormControl('', { nonNullable: true });
  protected readonly searchTerm = signal('');
  protected readonly pickSearch = new FormControl('', { nonNullable: true });
  protected readonly matches = signal<Recipient[]>([]);
  protected readonly picked = signal<Recipient[]>([]);
  protected readonly estimate = signal<Estimate | null>(null);
  protected readonly estimating = signal(false);

  // Messages
  protected readonly templates = signal<MessageTemplate[]>([]);
  protected readonly drafts = signal<Record<string, Draft>>({});
  protected readonly previews = signal<Partial<Record<ChannelType, RenderedPreview>>>({});

  // Schedule
  protected readonly when = signal<'now' | 'later'>('now');
  protected readonly scheduleAt = new FormControl('', { nonNullable: true });
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  protected readonly available = computed(() =>
    CHANNEL_TYPES.map((c) => {
      const cfg = this.configs().find((x) => x.channel === c);
      return { channel: c, ready: !!cfg?.configured && !!cfg?.enabled, cfg };
    }),
  );
  protected readonly audience = computed<Audience>(() => {
    const m = this.mode();
    if (m === 'specific') return { mode: m, uids: this.picked().map((p) => p.uid) };
    if (m === 'filtered') return { mode: m, role: this.role(), search: this.searchTerm() };
    return { mode: 'all' };
  });
  protected readonly totalRecipients = computed(() => (this.estimate()?.channels ?? []).reduce((a, c) => a + c.recipients, 0));
  protected readonly minSchedule = new Date(Date.now() + 5 * 60_000).toISOString().slice(0, 16);

  private estimateTimer: ReturnType<typeof setTimeout> | null = null;
  private pickTimer: ReturnType<typeof setTimeout> | null = null;
  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    void this.svc.templates().then((r) => this.templates.set(r.items)).catch(() => undefined);
    this.search.valueChanges.subscribe((v) => {
      if (this.searchTimer) clearTimeout(this.searchTimer);
      this.searchTimer = setTimeout(() => this.searchTerm.set(v.trim()), 300);
    });
    this.pickSearch.valueChanges.subscribe((v) => {
      if (this.pickTimer) clearTimeout(this.pickTimer);
      this.pickTimer = setTimeout(() => void this.findRecipients(v.trim()), 300);
    });
    // Re-estimate whenever channels or audience change.
    effect(() => {
      const channels = this.selected();
      const audience = this.audience();
      untracked(() => this.scheduleEstimate(channels, audience));
    });
    inject(DestroyRef).onDestroy(() => {
      if (this.estimateTimer) clearTimeout(this.estimateTimer);
      if (this.pickTimer) clearTimeout(this.pickTimer);
      if (this.searchTimer) clearTimeout(this.searchTimer);
    });
  }

  protected toggle(c: ChannelType, on: boolean): void {
    this.selected.update((list) => (on ? [...list, c].filter((v, i, a) => a.indexOf(v) === i) : list.filter((x) => x !== c)));
    if (on && !this.drafts()[c]) this.drafts.update((d) => ({ ...d, [c]: { templateId: '', subject: '', body: '' } }));
  }

  protected templatesFor(c: ChannelType): MessageTemplate[] {
    return this.templates().filter((t) => t.channel === c);
  }

  protected draft(c: ChannelType): Draft {
    return this.drafts()[c] ?? { templateId: '', subject: '', body: '' };
  }

  protected setDraft(c: ChannelType, patch: Partial<Draft>): void {
    this.drafts.update((d) => ({ ...d, [c]: { ...this.draft(c), ...patch } }));
    this.previews.update((p) => ({ ...p, [c]: undefined }));
  }

  protected token(v: string): string {
    return `{{${v}}}`;
  }

  protected insertVar(c: ChannelType, v: string, el: HTMLTextAreaElement): void {
    const body = this.draft(c).body;
    const start = el.selectionStart ?? body.length;
    const end = el.selectionEnd ?? start;
    const token = this.token(v);
    this.setDraft(c, { body: body.slice(0, start) + token + body.slice(end) });
    queueMicrotask(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  }

  private scheduleEstimate(channels: ChannelType[], audience: Audience): void {
    if (this.estimateTimer) clearTimeout(this.estimateTimer);
    if (!channels.length || (audience.mode === 'specific' && !audience.uids?.length)) {
      this.estimate.set(null);
      return;
    }
    this.estimating.set(true);
    this.estimateTimer = setTimeout(async () => {
      try {
        this.estimate.set(await this.svc.estimate(channels, audience));
      } catch (err) {
        this.estimate.set(null);
        this.error.set(err instanceof ApiError ? err.message : 'Could not count recipients.');
      } finally {
        this.estimating.set(false);
      }
    }, 350);
  }

  private async findRecipients(q: string): Promise<void> {
    if (q.length < 2) {
      this.matches.set([]);
      return;
    }
    try {
      const picked = new Set(this.picked().map((p) => p.uid));
      this.matches.set((await this.svc.recipients(q)).items.filter((r) => !picked.has(r.uid)));
    } catch {
      this.matches.set([]);
    }
  }

  protected pick(r: Recipient): void {
    this.picked.update((l) => [...l, r]);
    this.matches.update((l) => l.filter((x) => x.uid !== r.uid));
  }

  protected unpick(r: Recipient): void {
    this.picked.update((l) => l.filter((x) => x.uid !== r.uid));
  }

  private messages(): Partial<Record<ChannelType, ChannelMessage>> {
    const out: Partial<Record<ChannelType, ChannelMessage>> = {};
    for (const c of this.selected()) {
      const d = this.draft(c);
      out[c] = d.templateId ? { templateId: d.templateId } : { subject: d.subject, body: d.body };
    }
    return out;
  }

  private validate(): string {
    if (!this.selected().length) return 'Choose at least one channel.';
    for (const c of this.selected()) {
      const d = this.draft(c);
      if (c === 'whatsapp' && !d.templateId) return 'WhatsApp needs an approved template. Create one under Templates.';
      if (!d.templateId && !d.body.trim()) return `Write the ${this.meta[c].label} message or pick a template.`;
      if (c === 'email' && !d.templateId && !d.subject.trim()) return 'Add an email subject.';
    }
    return '';
  }

  async runPreview(): Promise<void> {
    const problem = this.validate();
    if (problem) {
      this.error.set(problem);
      return;
    }
    try {
      this.previews.set(await this.svc.preview(this.selected(), this.messages()));
      this.error.set('');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Preview failed.');
    }
  }

  async testToMe(): Promise<void> {
    const problem = this.validate();
    if (problem) {
      this.error.set(problem);
      return;
    }
    this.busy.set(true);
    try {
      const { results } = await this.svc.testSend(this.selected(), this.messages());
      const ok = results.filter((r) => r.ok).map((r) => `${this.meta[r.channel].label} → ${r.to}`);
      const bad = results.filter((r) => !r.ok).map((r) => `${this.meta[r.channel].label}: ${r.error}`);
      if (ok.length) this.notify.success(`Test sent: ${ok.join(', ')}`);
      if (bad.length) this.error.set(bad.join(' · '));
      else this.error.set('');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }

  async send(): Promise<void> {
    const problem = this.validate() || (this.title.invalid ? 'Give the campaign a title.' : '') ||
      (this.when() === 'later' && !this.scheduleAt.value ? 'Pick a date and time.' : '') ||
      (!this.totalRecipients() ? 'No eligible recipients for this audience.' : '');
    if (problem) {
      this.title.markAsTouched();
      this.error.set(problem);
      return;
    }
    const scheduledAt = this.when() === 'later' ? new Date(this.scheduleAt.value).toISOString() : null;
    const est = this.estimate()!;
    const lines = est.channels.map((c) => `• ${this.meta[c.channel].label}: ${c.recipients} recipient(s)`).join('\n');
    const r = await this.confirm.ask({
      title: scheduledAt ? 'Schedule this campaign?' : 'Send this campaign now?',
      message: `${lines}\nEstimated cost: ${est.estimatedCost.toFixed(2)}\n${scheduledAt ? 'Sends at ' + new Date(scheduledAt).toLocaleString() : 'Messages start sending immediately and can’t be recalled.'}`,
      confirmLabel: scheduledAt ? 'Schedule' : 'Send now',
    });
    if (!r.confirmed) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const c = await this.svc.createCampaign({ title: this.title.value.trim(), channels: this.selected(), audience: this.audience(), messages: this.messages(), scheduledAt });
      this.notify.success(scheduledAt ? 'Campaign scheduled.' : 'Campaign queued for sending.');
      this.reset();
      this.sent.emit(c.id);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Could not create the campaign.');
    } finally {
      this.busy.set(false);
    }
  }

  private reset(): void {
    this.title.reset();
    this.selected.set([]);
    this.drafts.set({});
    this.previews.set({});
    this.picked.set([]);
    this.mode.set('all');
    this.when.set('now');
    this.scheduleAt.reset();
  }
}

import { Component, computed, inject, signal } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { SecurityOverview } from './security.models';
import { PasswordCard } from './password-card';
import { ContactVerificationCard } from './contact-verification-card';
import { TwoFactorCard } from './two-factor-card';
import { SessionsCard } from './sessions-card';
import { AuditLogCard } from './audit-log-card';

/** Settings → Security. */
@Component({
  selector: 'adm-security-page',
  imports: [PageHeader, StateView, PasswordCard, ContactVerificationCard, TwoFactorCard, SessionsCard, AuditLogCard],
  template: `
    <adm-page-header title="Security" subtitle="Password, verification, two-factor authentication and sign-in activity." />
    @if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" /></div>
    } @else if (!overview()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else {
      <div class="adm-grid adm-grid--2">
        <adm-password-card [changedAt]="overview()!.passwordChangedAt" [canEdit]="canEdit()" (changed)="load()" />
        <div class="adm-stack">
          <adm-contact-verification-card [overview]="overview()!" [canEdit]="canEdit()" (changed)="load()" />
          <adm-two-factor-card [overview]="overview()!" [canEdit]="canEdit()" (changed)="load()" />
        </div>
      </div>
      <adm-sessions-card />
      @if (canAudit()) { <adm-audit-log-card /> }
    }
  `,
  styles: `:host { display: grid; gap: var(--adm-gap); }`,
})
export class SecurityPage {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  protected readonly overview = signal<SecurityOverview | null>(null);
  protected readonly error = signal('');
  protected readonly canEdit = computed(() => this.auth.can('security.edit'));
  protected readonly canAudit = computed(() => this.auth.can('audit.view'));

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    try {
      this.overview.set(await this.api.get<SecurityOverview>('/security'));
      this.error.set('');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Security settings could not be loaded.');
    }
  }
}

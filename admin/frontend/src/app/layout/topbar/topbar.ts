import { Component, inject, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MatIcon } from '@angular/material/icon';
import { MatIconButton } from '@angular/material/button';
import { MatMenu, MatMenuItem, MatMenuTrigger } from '@angular/material/menu';
import { MatDivider } from '@angular/material/divider';
import { MatTooltip } from '@angular/material/tooltip';
import { AuthService } from '../../core/auth/auth.service';
import { ThemeService } from '../../core/services/theme.service';
import { ApiService } from '../../core/services/api.service';
import { ThemeMode } from '../../core/models/site.models';
import { GlobalSearch } from './global-search';
import { NotificationsMenu } from './notifications-menu';

@Component({
  selector: 'adm-topbar',
  imports: [RouterLink, MatIcon, MatIconButton, MatMenu, MatMenuItem, MatMenuTrigger, MatDivider, MatTooltip, GlobalSearch, NotificationsMenu],
  templateUrl: './topbar.html',
  styleUrl: './topbar.scss',
})
export class Topbar {
  protected readonly auth = inject(AuthService);
  protected readonly theme = inject(ThemeService);
  private readonly api = inject(ApiService);
  readonly compact = input(false);
  readonly menuClick = output<void>();

  protected readonly modes: { mode: ThemeMode | null; label: string; icon: string }[] = [
    { mode: 'light', label: 'Light', icon: 'light_mode' },
    { mode: 'dark', label: 'Dark', icon: 'dark_mode' },
    { mode: 'system', label: 'System', icon: 'computer' },
    { mode: null, label: 'Site default', icon: 'restart_alt' },
  ];

  protected themeIcon(): string {
    return this.theme.mode() === 'system' ? 'computer' : this.theme.isDark() ? 'dark_mode' : 'light_mode';
  }

  protected setMode(mode: ThemeMode | null): void {
    this.theme.setUserMode(mode);
    // Per-user preference; never changes the site-wide default.
    void this.api.patch('/profile/preferences', { theme: mode }).catch(() => undefined);
  }

  protected initials(): string {
    const name = this.auth.me()?.displayName || this.auth.me()?.email || '?';
    return name.split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('');
  }
}

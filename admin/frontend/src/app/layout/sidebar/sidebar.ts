import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive } from '@angular/router';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { toSignal } from '@angular/core/rxjs-interop';
import { filter, map } from 'rxjs';
import { AuthService } from '../../core/auth/auth.service';
import { SiteService } from '../../core/services/site.service';
import { NAVIGATION, NavItem } from '../navigation';

@Component({
  selector: 'adm-sidebar',
  imports: [RouterLink, RouterLinkActive, MatIcon, MatTooltip],
  templateUrl: './sidebar.html',
  styleUrl: './sidebar.scss',
  host: { '[class.is-collapsed]': 'collapsed()' },
})
export class Sidebar {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  protected readonly site = inject(SiteService).site;

  readonly collapsed = input(false);
  readonly navigate = output<void>();

  private readonly url = toSignal(this.router.events.pipe(filter((e) => e instanceof NavigationEnd), map(() => this.router.url)), {
    initialValue: this.router.url,
  });
  private readonly settingsToggled = signal<boolean | null>(null);
  protected readonly settingsOpen = computed(() => this.settingsToggled() ?? this.url().startsWith('/settings'));

  protected readonly items = computed(() => {
    const permitted = (n: NavItem) => !n.permission || (Array.isArray(n.permission) ? n.permission.some((p) => this.auth.can(p)) : this.auth.can(n.permission));
    const allowed = (n: NavItem) => permitted(n) && this.auth.featureOn(n.feature);
    return NAVIGATION.filter(allowed).map((n) => (n.children ? { ...n, children: n.children.filter(allowed) } : n));
  });

  protected toggleSettings(): void {
    this.settingsToggled.set(!this.settingsOpen());
  }

  protected run(item: NavItem): void {
    if (item.action === 'logout') void this.auth.logout();
    this.navigate.emit();
  }
}

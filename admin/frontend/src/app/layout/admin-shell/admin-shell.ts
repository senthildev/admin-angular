import { Component, DOCUMENT, effect, inject, signal } from '@angular/core';
import { BreakpointObserver } from '@angular/cdk/layout';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterOutlet } from '@angular/router';
import { MatSidenav, MatSidenavContainer, MatSidenavContent } from '@angular/material/sidenav';
import { filter, map } from 'rxjs';
import { Sidebar } from '../sidebar/sidebar';
import { Topbar } from '../topbar/topbar';
import { Footer } from '../footer/footer';
import { Breadcrumbs } from '../breadcrumbs/breadcrumbs';

const COLLAPSE_KEY = 'adm-sidebar-collapsed';

/**
 * Desktop (≥1024px): sidebar docked and expanded by default; the menu button collapses it
 * to icons. Tablet and mobile: sidebar hidden; the menu button opens a drawer with a
 * backdrop that closes on navigation, outside click or Escape.
 */
@Component({
  selector: 'adm-admin-shell',
  imports: [RouterOutlet, MatSidenav, MatSidenavContainer, MatSidenavContent, Sidebar, Topbar, Footer, Breadcrumbs],
  template: `
    <mat-sidenav-container class="shell" [hasBackdrop]="!desktop()" (backdropClick)="drawerOpen.set(false)">
      <mat-sidenav class="shell__nav" [mode]="desktop() ? 'side' : 'over'" [opened]="desktop() || drawerOpen()"
        [class.is-collapsed]="desktop() && collapsed()" (closedStart)="drawerOpen.set(false)" [autoFocus]="false"
        [fixedInViewport]="!desktop()">
        <adm-sidebar [collapsed]="desktop() && collapsed()" (navigate)="onNavigate()" />
      </mat-sidenav>
      <mat-sidenav-content class="shell__main">
        <adm-topbar [compact]="!wide()" (menuClick)="toggle()" />
        <main class="shell__page" id="main" tabindex="-1">
          <adm-breadcrumbs />
          <router-outlet />
        </main>
        <adm-footer />
      </mat-sidenav-content>
    </mat-sidenav-container>
  `,
  host: { '(document:keydown.escape)': 'drawerOpen.set(false)' },
  styles: `
    :host { display: block; height: 100dvh; }
    .shell { height: 100%; background: transparent; }
    .shell__nav { width: var(--adm-sidebar-w); border: 0 !important; border-radius: 0 !important; background: transparent; transition: width 200ms var(--adm-ease); }
    .shell__nav.is-collapsed { width: var(--adm-sidebar-collapsed-w); }
    .shell__main { display: flex; flex-direction: column; min-height: 100%; min-width: 0; }
    .shell__page { flex: 1; width: 100%; max-width: 1480px; margin: 0 auto; padding: 20px 24px; outline: none; display: grid;
      grid-template-columns: minmax(0, 1fr); gap: 16px; align-content: start; }
    /* Routed pages can never be wider than the column (wide tables scroll inside their card). */
    .shell__page > * { min-width: 0; }
    @media (max-width: 599px) { .shell__page { padding: 16px 12px; } }
  `,
})
export class AdminShell {
  private readonly doc = inject(DOCUMENT);
  private readonly bp = inject(BreakpointObserver);
  protected readonly desktop = toSignal(this.bp.observe('(min-width: 1024px)').pipe(map((s) => s.matches)), { initialValue: true });
  protected readonly wide = toSignal(this.bp.observe('(min-width: 1200px)').pipe(map((s) => s.matches)), { initialValue: true });
  protected readonly drawerOpen = signal(false);
  protected readonly collapsed = signal(readCollapsed());

  constructor() {
    // Close the drawer when navigating, and when switching to desktop.
    inject(Router).events.pipe(filter((e) => e instanceof NavigationEnd)).subscribe(() => this.drawerOpen.set(false));
    effect(() => {
      if (this.desktop()) this.drawerOpen.set(false);
    });
    // Prevent background scrolling under the mobile drawer.
    effect(() => {
      this.doc.body.style.overflow = this.drawerOpen() && !this.desktop() ? 'hidden' : '';
    });
  }

  protected toggle(): void {
    if (this.desktop()) {
      this.collapsed.update((c) => !c);
      try {
        localStorage.setItem(COLLAPSE_KEY, String(this.collapsed()));
      } catch {
        /* ignore */
      }
    } else {
      this.drawerOpen.update((o) => !o);
    }
  }

  protected onNavigate(): void {
    if (!this.desktop()) this.drawerOpen.set(false);
  }
}

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === 'true';
  } catch {
    return false;
  }
}

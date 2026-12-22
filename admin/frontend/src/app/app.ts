import { Component, DOCUMENT, inject } from '@angular/core';
import { NavigationCancel, NavigationCancellationCode, NavigationEnd, NavigationError, Router, RouterOutlet } from '@angular/router';

/** Must match the fade-in delay of #adm-splash in index.html. */
const SPLASH_APPEARS_MS = 300;
/** Once visible, the welcome screen stays until at least this long after page start. */
const SPLASH_MIN_VISIBLE_UNTIL_MS = 1800;

@Component({
  selector: 'adm-root',
  imports: [RouterOutlet],
  template: `<router-outlet />`,
})
export class App {
  constructor() {
    // The loading splash in index.html stays until the first page is actually on screen
    // (guards and lazy code included), so the user never stares at a blank page.
    const doc = inject(DOCUMENT);
    const sub = inject(Router).events.subscribe((e) => {
      const settled =
        e instanceof NavigationEnd ||
        e instanceof NavigationError ||
        (e instanceof NavigationCancel && e.code !== NavigationCancellationCode.Redirect && e.code !== NavigationCancellationCode.SupersededByNewNavigation);
      if (!settled) return;
      sub.unsubscribe();
      const splash = doc.getElementById('adm-splash');
      if (!splash) return;
      // The welcome screen fades in after 300 ms. Ready before that → remove it unseen.
      // Otherwise keep it at least ~1.8 s from page start so it never just flashes.
      const elapsed = performance.now();
      const wait = elapsed < SPLASH_APPEARS_MS ? 0 : Math.max(0, SPLASH_MIN_VISIBLE_UNTIL_MS - elapsed);
      setTimeout(() => {
        splash.classList.add('adm-splash--done');
        setTimeout(() => splash.remove(), 450);
      }, wait);
    });
  }
}

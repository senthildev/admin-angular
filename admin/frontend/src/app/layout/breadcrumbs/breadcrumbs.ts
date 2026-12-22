import { Component, inject } from '@angular/core';
import { ActivatedRoute, ActivatedRouteSnapshot, NavigationEnd, Router, RouterLink } from '@angular/router';
import { toSignal } from '@angular/core/rxjs-interop';
import { filter, map, startWith } from 'rxjs';

interface Crumb {
  label: string;
  url: string;
}

/** Built from route `data.breadcrumb` along the active route. */
@Component({
  selector: 'adm-breadcrumbs',
  imports: [RouterLink],
  template: `
    @if (crumbs().length > 1) {
      <nav aria-label="Breadcrumb">
        <ol>
          @for (c of crumbs(); track c.url; let last = $last) {
            <li>
              @if (last) {
                <span aria-current="page">{{ c.label }}</span>
              } @else {
                <a [routerLink]="c.url">{{ c.label }}</a>
              }
            </li>
          }
        </ol>
      </nav>
    }
  `,
  styles: `
    ol { display: flex; flex-wrap: wrap; gap: 6px; list-style: none; margin: 0; padding: 0; font-size: 12.5px; color: var(--adm-text-muted); }
    li:not(:last-child)::after { content: '/'; margin-left: 6px; opacity: 0.6; }
    a { color: var(--adm-text-muted); text-decoration: none; }
    a:hover { color: var(--adm-primary-strong); }
    span { color: var(--adm-text); font-weight: 550; }
  `,
})
export class Breadcrumbs {
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  protected readonly crumbs = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      startWith(null),
      map(() => build(this.route.snapshot.root)),
    ),
    { initialValue: [] as Crumb[] },
  );
}

function build(root: ActivatedRouteSnapshot): Crumb[] {
  const out: Crumb[] = [{ label: 'Home', url: '/dashboard' }];
  let node: ActivatedRouteSnapshot | null = root;
  let url = '';
  while (node) {
    const seg = node.url.map((s) => s.path).join('/');
    if (seg) url += `/${seg}`;
    const label = node.data['breadcrumb'] as string | undefined;
    const prev = out[out.length - 1];
    if (label && node.routeConfig?.path !== undefined && prev?.label !== label) {
      // The dashboard is Home itself: replace the Home crumb rather than repeating the same URL.
      if (prev?.url === (url || '/')) out[out.length - 1] = { label, url: url || '/' };
      else out.push({ label, url: url || '/' });
    }
    node = node.firstChild;
  }
  return out;
}

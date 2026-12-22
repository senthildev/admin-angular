import { Component, computed, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIcon } from '@angular/material/icon';
import { MatInput } from '@angular/material/input';
import { OpenApiDoc, OpenApiOperation, OpenApiSchema } from './developer.api';

const METHODS = ['get', 'post', 'put', 'patch', 'delete'] as const;
type Filter = 'all' | 'clients' | 'public';

export interface Operation {
  method: string;
  path: string;
  tag: string;
  op: OpenApiOperation;
  key: string;
}

export interface FieldRow {
  name: string;
  type: string;
  required: boolean;
  description: string;
  depth: number;
}

/** Readable type of a schema: refs by name, nullable unions as `X | null`, arrays as `X[]`. */
export function typeLabel(s: OpenApiSchema | undefined, doc: OpenApiDoc): string {
  if (!s) return 'any';
  if (s.$ref) return s.$ref.split('/').pop() ?? 'object';
  const union = s.anyOf ?? s.oneOf;
  if (union) return union.map((u) => typeLabel(u, doc)).join(' | ');
  if (s.allOf?.length === 1) return typeLabel(s.allOf[0], doc);
  if (s.enum) return s.enum.map((e) => JSON.stringify(e)).join(' | ');
  if (s.const !== undefined) return JSON.stringify(s.const);
  const t = Array.isArray(s.type) ? s.type.join(' | ') : s.type;
  if (t === 'array') return `${typeLabel(s.items, doc)}[]`;
  if (t === 'object' && s.additionalProperties && typeof s.additionalProperties === 'object') {
    return `Record<string, ${typeLabel(s.additionalProperties, doc)}>`;
  }
  return (t ?? 'object') + (s.format ? ` (${s.format})` : '');
}

function resolve(s: OpenApiSchema | undefined, doc: OpenApiDoc): OpenApiSchema | undefined {
  let cur = s;
  for (let i = 0; i < 5 && cur?.$ref; i++) cur = doc.components?.schemas?.[cur.$ref.split('/').pop() ?? ''];
  if (cur?.allOf?.length === 1) return resolve(cur.allOf[0], doc);
  const union = cur?.anyOf ?? cur?.oneOf;
  if (union) {
    const nonNull = union.filter((u) => u.type !== 'null');
    if (nonNull.length === 1) return resolve(nonNull[0], doc);
  }
  return cur;
}

function constraints(s: OpenApiSchema): string {
  const out: string[] = [];
  if (s.minLength !== undefined || s.maxLength !== undefined) out.push(`length ${s.minLength ?? 0}–${s.maxLength ?? '∞'}`);
  if (s.minimum !== undefined || s.maximum !== undefined) out.push(`range ${s.minimum ?? '−∞'}–${s.maximum ?? '∞'}`);
  if (s.pattern) out.push(`pattern ${s.pattern}`);
  if (s.default !== undefined && s.default !== null && s.default !== '') out.push(`default ${JSON.stringify(s.default)}`);
  return out.join(' · ');
}

/** Flattens an object schema into rows (nested objects and arrays of objects to `depthLimit`). */
export function fieldRows(schema: OpenApiSchema | undefined, doc: OpenApiDoc, depthLimit = 2, depth = 0, prefix = ''): FieldRow[] {
  const s = resolve(schema, doc);
  if (!s) return [];
  if (s.type === 'array' || (Array.isArray(s.type) && s.type.includes('array'))) {
    return depth === 0 ? fieldRows(s.items, doc, depthLimit, depth, prefix ? `${prefix}[]` : '[]') : [];
  }
  const props = s.properties ?? {};
  const rows: FieldRow[] = [];
  for (const [name, raw] of Object.entries(props)) {
    const full = prefix && prefix !== '[]' ? `${prefix}.${name}` : prefix === '[]' ? `[].${name}` : name;
    const desc = [raw.description ?? resolve(raw, doc)?.description ?? '', constraints(raw)].filter(Boolean).join(' — ');
    rows.push({ name: full, type: typeLabel(raw, doc), required: (s.required ?? []).includes(name), description: desc, depth });
    const inner = resolve(raw, doc);
    if (depth + 1 < depthLimit && inner) {
      const nested = inner.type === 'array' ? resolve(inner.items, doc) : inner;
      if (nested?.properties) rows.push(...fieldRows(nested, doc, depthLimit, depth + 1, inner.type === 'array' ? `${full}[]` : full));
    }
  }
  return rows;
}

export function operations(doc: OpenApiDoc): Operation[] {
  const out: Operation[] = [];
  for (const [path, item] of Object.entries(doc.paths ?? {})) {
    for (const m of METHODS) {
      const op = item[m];
      if (op) out.push({ method: m.toUpperCase(), path, tag: op.tags?.[0] ?? 'other', op, key: `${m} ${path}` });
    }
  }
  return out;
}

/** Searchable, grouped reference of every API operation, annotated with its auth requirements. */
@Component({
  selector: 'adm-api-reference',
  imports: [FormsModule, MatButtonToggle, MatButtonToggleGroup, MatExpansionModule, MatFormFieldModule, MatIcon, MatInput],
  template: `
    <div class="toolbar">
      <mat-form-field class="search" subscriptSizing="dynamic">
        <mat-icon matPrefix>search</mat-icon>
        <mat-label>Search endpoints</mat-label>
        <input matInput [ngModel]="query()" (ngModelChange)="query.set($event)" placeholder="Path, summary, tag or permission" />
      </mat-form-field>
      <mat-button-toggle-group [value]="filter()" (change)="filter.set($event.value)" hideSingleSelectionIndicator aria-label="Filter endpoints">
        <mat-button-toggle value="all">All ({{ all().length }})</mat-button-toggle>
        <mat-button-toggle value="clients">API clients ({{ clientCount() }})</mat-button-toggle>
        <mat-button-toggle value="public">Public ({{ publicCount() }})</mat-button-toggle>
      </mat-button-toggle-group>
    </div>

    @if (!groups().length) {
      <p class="adm-muted empty">No endpoints match.</p>
    }
    @for (g of groups(); track g.tag) {
      <section class="group" [attr.aria-label]="g.tag">
        <h3>{{ g.tag }} <span class="adm-muted">{{ g.ops.length }}</span></h3>
        <mat-accordion multi displayMode="flat">
          @for (o of g.ops; track o.key) {
            <mat-expansion-panel class="op" (opened)="opened.set(o.key)">
              <mat-expansion-panel-header>
                <span class="method" [attr.data-method]="o.method">{{ o.method }}</span>
                <code class="path">{{ shortPath(o.path) }}</code>
                <span class="summary">{{ o.op.summary }}</span>
                @if (o.op['x-auth'] === 'public') { <span class="tag tag--public">Public</span> }
                @else if (o.op['x-api-clients']) { <span class="tag tag--client">API client</span> }
              </mat-expansion-panel-header>
              <ng-template matExpansionPanelContent>
                <div class="body">
                  <p class="full adm-mono">{{ o.method }} {{ o.path }}</p>
                  @if (o.op.description) { <p class="desc">{{ o.op.description }}</p> }

                  <div class="auth">
                    <mat-icon>{{ o.op['x-auth'] === 'public' ? 'lock_open' : 'lock' }}</mat-icon>
                    @switch (o.op['x-auth']) {
                      @case ('public') { <span>No sign-in needed.</span> }
                      @case ('signed-in') { <span>Any signed-in console user{{ o.op['x-api-clients'] ? ' or API client' : '' }}.</span> }
                      @default {
                        <span>Needs
                          @for (p of o.op['x-permissions'] ?? []; track p; let last = $last) { <code>{{ p }}</code>@if (!last) { + } }
                          @if (o.op['x-permissions-any']?.length) { any of @for (p of o.op['x-permissions-any']; track p; let last = $last) { <code>{{ p }}</code>@if (!last) { / } } }
                          .@if (o.op['x-api-clients']) { API clients with this permission can call it. } @else { Console users only. }
                        </span>
                      }
                    }
                  </div>

                  @if (params(o.op); as ps) {
                  @if (ps.length) {
                    <h4>Parameters</h4>
                    <div class="adm-table-wrap">
                      <table>
                        <thead><tr><th>Name</th><th>In</th><th>Type</th><th>Description</th></tr></thead>
                        <tbody>
                          @for (p of ps; track p.name + p.in) {
                            <tr><td><code>{{ p.name }}</code>@if (p.required) { <span class="req" title="Required">*</span> }</td><td>{{ p.in }}</td>
                              <td class="type">{{ type(p.schema) }}</td><td>{{ p.description ?? p.schema?.description ?? '' }}</td></tr>
                          }
                        </tbody>
                      </table>
                    </div>
                  }
                  }

                  @if (bodyRows(o.op); as rows) {
                    @if (rows.length) {
                      <h4>Request body <span class="adm-muted">{{ bodyType(o.op) }}</span></h4>
                      <div class="adm-table-wrap">
                        <table>
                          <thead><tr><th>Field</th><th>Type</th><th>Description</th></tr></thead>
                          <tbody>
                            @for (r of rows; track r.name) {
                              <tr><td [style.padding-left.px]="12 + r.depth * 16"><code>{{ r.name }}</code>@if (r.required) { <span class="req" title="Required">*</span> }</td>
                                <td class="type">{{ r.type }}</td><td>{{ r.description }}</td></tr>
                            }
                          </tbody>
                        </table>
                      </div>
                    }
                  }

                  <h4>Responses</h4>
                  <ul class="responses">
                    @for (r of responses(o.op); track r.code) {
                      <li>
                        <span class="code" [class.ok]="r.code.startsWith('2')">{{ r.code }}</span>
                        <span>{{ r.description }}@if (r.type) { · <span class="type">{{ r.type }}</span> }</span>
                      </li>
                    }
                  </ul>
                </div>
              </ng-template>
            </mat-expansion-panel>
          }
        </mat-accordion>
      </section>
    }
  `,
  styles: `
    .toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 8px; }
    .search { flex: 1 1 280px; }
    .empty { padding: 24px 4px; }
    .group { margin-top: 18px; }
    .group h3 { margin: 0 0 8px; font-size: 15px; text-transform: capitalize; span { font-weight: 400; font-size: 13px; } }
    .op { border: 1px solid var(--adm-border); border-radius: var(--adm-radius) !important; margin-bottom: 6px; box-shadow: none !important; }
    .mat-expansion-panel-header { height: auto !important; min-height: 52px; padding: 8px 16px; gap: 10px; }
    .method { flex: none; margin-right: 12px; min-width: 58px; padding: 2px 0; border-radius: 6px; text-align: center; font: 700 11.5px/1.6 var(--adm-mono);
      color: #fff; background: var(--adm-secondary); }
    .method[data-method='GET'] { background: #188038; }
    .method[data-method='POST'] { background: var(--adm-primary); color: var(--adm-on-primary); }
    .method[data-method='PUT'], .method[data-method='PATCH'] { background: #b06000; }
    .method[data-method='DELETE'] { background: #b3261e; }
    .path { flex: none; margin-right: 14px; font-family: var(--adm-mono); font-size: 13px; color: var(--adm-text); }
    .summary { flex: 1; min-width: 0; margin-right: 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--adm-text-muted); font-size: 13.5px; }
    .tag { flex: none; padding: 1px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 600; }
    .tag--public { background: var(--adm-success-soft); color: var(--adm-success); }
    .tag--client { background: var(--adm-tint); color: var(--adm-primary-strong); }
    @media (max-width: 720px) { .summary { display: none; } .path { flex: 1; min-width: 0; overflow-wrap: anywhere; } }
    .body { display: grid; gap: 10px; padding-top: 4px; }
    .full { margin: 0; font-size: 12.5px; color: var(--adm-text-muted); overflow-wrap: anywhere; }
    .desc { margin: 0; white-space: pre-line; }
    .auth { display: flex; gap: 8px; align-items: flex-start; padding: 10px 12px; border-radius: var(--adm-radius-sm); background: var(--adm-tint); font-size: 13.5px;
      mat-icon { flex: none; font-size: 18px; width: 18px; height: 18px; color: var(--adm-primary-strong); } code { font-family: var(--adm-mono); font-size: 12.5px; } }
    h4 { margin: 6px 0 0; font-size: 13.5px; font-weight: 600; span { font-weight: 400; font-family: var(--adm-mono); font-size: 12.5px; } }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { text-align: left; padding: 6px 12px; border-bottom: 1px solid var(--adm-border); vertical-align: top; }
    th { font-weight: 600; color: var(--adm-text-muted); font-size: 12px; }
    td code { font-family: var(--adm-mono); font-size: 12.5px; }
    .type { font-family: var(--adm-mono); font-size: 12px; color: var(--adm-primary-strong); overflow-wrap: anywhere; }
    .req { color: var(--adm-error); margin-left: 2px; }
    .responses { list-style: none; margin: 0; padding: 0; display: grid; gap: 4px; font-size: 13px; }
    .responses li { display: flex; gap: 10px; align-items: baseline; }
    .code { flex: none; min-width: 40px; font: 700 12px var(--adm-mono); color: var(--adm-error); }
    .code.ok { color: var(--adm-success); }
  `,
})
export class ApiReference {
  readonly doc = input.required<OpenApiDoc>();
  protected readonly query = signal('');
  protected readonly filter = signal<Filter>('all');
  protected readonly opened = signal('');

  protected readonly all = computed(() => operations(this.doc()));
  protected readonly clientCount = computed(() => this.all().filter((o) => o.op['x-api-clients']).length);
  protected readonly publicCount = computed(() => this.all().filter((o) => o.op['x-auth'] === 'public').length);
  private readonly prefix = computed(() => this.doc().info['x-api-prefix'] ?? '');

  protected readonly groups = computed(() => {
    const q = this.query().trim().toLowerCase();
    const f = this.filter();
    const list = this.all().filter((o) => {
      if (f === 'clients' && !o.op['x-api-clients']) return false;
      if (f === 'public' && o.op['x-auth'] !== 'public') return false;
      if (!q) return true;
      const hay = [o.method, o.path, o.tag, o.op.summary, o.op.description, ...(o.op['x-permissions'] ?? [])].join(' ').toLowerCase();
      return q.split(/\s+/).every((w) => hay.includes(w));
    });
    const byTag = new Map<string, Operation[]>();
    for (const o of list) byTag.set(o.tag, [...(byTag.get(o.tag) ?? []), o]);
    return [...byTag.entries()].map(([tag, ops]) => ({ tag, ops }));
  });

  protected shortPath(path: string): string {
    const p = this.prefix();
    return p && path.startsWith(p) ? path.slice(p.length) || '/' : path;
  }

  /** Parameters minus the sign-in headers, which the auth line already covers. */
  protected params(op: OpenApiOperation) {
    return (op.parameters ?? []).filter((p) => !(p.in === 'header' && ['authorization', 'x-session-id'].includes(p.name.toLowerCase())));
  }

  protected type(s: OpenApiSchema | undefined): string {
    return typeLabel(s, this.doc());
  }

  private bodySchema(op: OpenApiOperation): OpenApiSchema | undefined {
    const content = op.requestBody?.content ?? {};
    return (content['application/json'] ?? content['multipart/form-data'] ?? content['application/x-www-form-urlencoded'] ?? Object.values(content)[0])?.schema;
  }

  protected bodyType(op: OpenApiOperation): string {
    const content = op.requestBody?.content ?? {};
    const kind = Object.keys(content)[0] ?? '';
    return [kind, this.type(this.bodySchema(op))].filter(Boolean).join(' · ');
  }

  protected bodyRows(op: OpenApiOperation): FieldRow[] {
    return fieldRows(this.bodySchema(op), this.doc());
  }

  protected responses(op: OpenApiOperation): { code: string; description: string; type: string }[] {
    return Object.entries(op.responses ?? {}).map(([code, r]) => {
      const schema = r.content?.['application/json']?.schema;
      const type = schema && Object.keys(schema).length ? this.type(schema) : '';
      return { code, description: r.description ?? '', type };
    });
  }
}

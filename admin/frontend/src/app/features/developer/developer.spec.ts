import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { Router, provideRouter } from '@angular/router';
import { ActivatedRouteSnapshot, RouterStateSnapshot } from '@angular/router';
import { AuthService } from '../../core/auth/auth.service';
import { permissionGuard } from '../../core/guards/guards';
import { OpenApiDoc } from './developer.api';
import { fieldRows, operations, typeLabel } from './api-reference';

const DOC: OpenApiDoc = {
  openapi: '3.1.0',
  info: { title: 'API', version: '1', 'x-api-prefix': '/admin/api/v1' },
  paths: {
    '/admin/api/v1/feeds': {
      get: { tags: ['feeds'], summary: 'List feeds', 'x-auth': 'permission', 'x-permissions': ['feeds.view'], 'x-api-clients': true },
      post: {
        tags: ['feeds'], summary: 'Create',
        requestBody: { content: { 'application/json': { schema: { $ref: '#/components/schemas/FeedIn' } } } },
      },
    },
  },
  components: {
    schemas: {
      FeedIn: { type: 'object', required: ['title'], properties: {
        title: { type: 'string', maxLength: 200 },
        tags: { type: 'array', items: { type: 'string' } },
        author: { anyOf: [{ $ref: '#/components/schemas/Author' }, { type: 'null' }] },
      } },
      Author: { type: 'object', properties: { name: { type: 'string' } } },
    },
  },
};

describe('API reference helpers', () => {
  it('lists every operation with its tag', () => {
    expect(operations(DOC).map((o) => `${o.method} ${o.tag}`)).toEqual(['GET feeds', 'POST feeds']);
  });

  it('flattens request bodies, resolving refs and nullable unions', () => {
    const rows = fieldRows({ $ref: '#/components/schemas/FeedIn' }, DOC);
    expect(rows.map((r) => [r.name, r.type, r.required])).toEqual([
      ['title', 'string', true], ['tags', 'string[]', false], ['author', 'Author | null', false], ['author.name', 'string', false],
    ]);
    expect(rows[0].description).toContain('length 0–200');
    expect(typeLabel({ type: 'object', additionalProperties: { type: 'boolean' } }, DOC)).toBe('Record<string, boolean>');
  });
});

describe('Feature switches in the route guard', () => {
  function run(features: Record<string, boolean>, data: Record<string, unknown>) {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]),
        { provide: AuthService, useValue: { can: () => true, featureOn: (f?: string) => !f || features[f] !== false } }],
    });
    const route = { data } as unknown as ActivatedRouteSnapshot;
    const out = TestBed.runInInjectionContext(() => permissionGuard(route, {} as RouterStateSnapshot));
    return out === true ? true : TestBed.inject(Router).serializeUrl(out as never);
  }

  it('redirects a switched-off module to the dashboard', () => {
    expect(run({ payment: false }, { permission: 'payment.view', feature: 'payment' })).toBe('/dashboard');
    expect(run({ payment: true }, { permission: 'payment.view', feature: 'payment' })).toBe(true);
  });
});

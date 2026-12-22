import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';

export interface ApiClient {
  id: string;
  clientId: string;
  name: string;
  description: string;
  permissions: string[];
  active: boolean;
  secretHint: string;
  createdAt: string | null;
  createdBy: string;
  updatedAt: string | null;
  lastUsedAt: string | null;
  secretRotatedAt: string | null;
}

export interface ScopeModule {
  module: string;
  label: string;
  permissions: string[];
}

export interface ClientWithSecret {
  client: ApiClient;
  clientSecret: string;
}

// -- OpenAPI (just the parts the reference renders) ------------------------------------------------
export interface OpenApiSchema {
  $ref?: string;
  type?: string | string[];
  format?: string;
  title?: string;
  description?: string;
  enum?: unknown[];
  items?: OpenApiSchema;
  properties?: Record<string, OpenApiSchema>;
  required?: string[];
  anyOf?: OpenApiSchema[];
  oneOf?: OpenApiSchema[];
  allOf?: OpenApiSchema[];
  additionalProperties?: boolean | OpenApiSchema;
  default?: unknown;
  maxLength?: number;
  minLength?: number;
  maximum?: number;
  minimum?: number;
  pattern?: string;
  const?: unknown;
}

export interface OpenApiParameter {
  name: string;
  in: 'path' | 'query' | 'header' | 'cookie';
  required?: boolean;
  description?: string;
  schema?: OpenApiSchema;
}

export interface OpenApiOperation {
  tags?: string[];
  summary?: string;
  description?: string;
  operationId?: string;
  parameters?: OpenApiParameter[];
  requestBody?: { required?: boolean; content?: Record<string, { schema?: OpenApiSchema }> };
  responses?: Record<string, { description?: string; content?: Record<string, { schema?: OpenApiSchema }> }>;
  'x-auth'?: 'public' | 'signed-in' | 'permission';
  'x-permissions'?: string[];
  'x-permissions-any'?: string[];
  'x-api-clients'?: boolean;
}

export interface OpenApiDoc {
  openapi: string;
  info: { title: string; version: string; description?: string; 'x-api-prefix'?: string };
  paths: Record<string, Record<string, OpenApiOperation>>;
  components?: { schemas?: Record<string, OpenApiSchema> };
  tags?: { name: string; description?: string }[];
}

@Injectable({ providedIn: 'root' })
export class DeveloperApi {
  private readonly api = inject(ApiService);

  /** Absolute base URL of this API, for snippets shared with app developers. */
  baseUrl(): string {
    return `${location.origin}${this.api.base}`;
  }

  openapi(): Promise<OpenApiDoc> {
    return this.api.get('/developer/openapi');
  }
  scopes(): Promise<{ modules: ScopeModule[]; tokenTtlSeconds: number }> {
    return this.api.get('/developer/scopes');
  }
  clients(): Promise<{ items: ApiClient[] }> {
    return this.api.get('/developer/clients');
  }
  create(body: { name: string; description: string; permissions: string[] }): Promise<ClientWithSecret> {
    return this.api.post('/developer/clients', body);
  }
  update(id: string, body: Partial<Pick<ApiClient, 'name' | 'description' | 'permissions' | 'active'>>): Promise<ApiClient> {
    return this.api.patch(`/developer/clients/${id}`, body);
  }
  rotate(id: string): Promise<ClientWithSecret> {
    return this.api.post(`/developer/clients/${id}/rotate`);
  }
  remove(id: string): Promise<{ ok: boolean }> {
    return this.api.delete(`/developer/clients/${id}`);
  }
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

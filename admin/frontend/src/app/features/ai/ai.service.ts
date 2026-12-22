import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import {
  AiConfig,
  BudgetStatus,
  FeatureId,
  FeatureRoute,
  Insight,
  InsightKind,
  Observability,
  Price,
  ProviderConfig,
  ProviderId,
  Safety,
  SecurityFinding,
  SecurityScan,
  TestResult,
} from './ai.models';

export interface ConfigPatch {
  providers?: Partial<Record<ProviderId, Pick<ProviderConfig, 'enabled' | 'textModel' | 'imageModel' | 'options'>>>;
  features?: Partial<Record<FeatureId, FeatureRoute>>;
  pricing?: Record<string, Price>;
  safety?: Safety;
}

/** Client for /ai/* (keys are write-only: the API returns masked hints, never the key). */
@Injectable({ providedIn: 'root' })
export class AiService {
  private readonly api = inject(ApiService);

  config(): Promise<AiConfig> {
    return this.api.get('/ai/config');
  }

  saveConfig(patch: ConfigPatch): Promise<AiConfig> {
    return this.api.put('/ai/config', patch);
  }

  setKey(provider: ProviderId, apiKey: string): Promise<ProviderConfig> {
    return this.api.put(`/ai/providers/${provider}/key`, { apiKey });
  }

  clearKey(provider: ProviderId): Promise<ProviderConfig> {
    return this.api.delete(`/ai/providers/${provider}/key`);
  }

  models(provider: ProviderId): Promise<{ models: string[] }> {
    return this.api.get(`/ai/providers/${provider}/models`);
  }

  observability(range: '7d' | '30d' | '90d'): Promise<Observability> {
    return this.api.get('/ai/observability', { range });
  }

  budget(): Promise<BudgetStatus> {
    return this.api.get('/ai/budget');
  }

  saveBudget(body: { monthlyLimit: number; thresholds: number[]; hardStop: boolean }): Promise<BudgetStatus> {
    return this.api.put('/ai/budget', body);
  }

  test(body: { provider: ProviderId; model: string; prompt: string; system?: string; maxTokens?: number; temperature?: number | null; kind: 'text' | 'image' }): Promise<TestResult> {
    return this.api.post('/ai/test', body);
  }

  insights(): Promise<Record<InsightKind, Insight | null>> {
    return this.api.get('/ai/insights');
  }

  generateInsight(kind: InsightKind): Promise<Insight> {
    return this.api.post(`/ai/insights/${kind}`);
  }

  threats(status = ''): Promise<{ findings: SecurityFinding[]; lastScan: SecurityScan | null }> {
    return this.api.get('/ai/threats', { status });
  }

  scan(hours = 24, ai = true): Promise<SecurityScan> {
    return this.api.post(`/ai/threats/scan?hours=${hours}&ai=${ai}`);
  }

  setFindingStatus(id: string, status: SecurityFinding['status']): Promise<SecurityFinding> {
    return this.api.patch(`/ai/threats/${id}`, { status });
  }
}

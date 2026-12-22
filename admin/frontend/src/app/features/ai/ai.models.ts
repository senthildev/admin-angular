export type ProviderId = 'gemini' | 'openai' | 'anthropic' | 'xai' | 'nvidia' | 'openrouter';
export type FeatureId =
  | 'feed_content'
  | 'banner_image'
  | 'avatar_image'
  | 'website_summary'
  | 'payment_summary'
  | 'feeds_summary'
  | 'user_behaviour_summary'
  | 'threat_detection';
export type Capability = 'text' | 'image';

export interface ProviderOptions {
  vertexProject: string;
  vertexLocation: string;
  baseUrl: string;
  siteUrl: string;
  appName: string;
}

export interface ProviderConfig {
  enabled: boolean;
  configured: boolean;
  keyHint: string;
  textModel: string;
  imageModel: string;
  options: ProviderOptions;
}

export interface CatalogEntry {
  label: string;
  capabilities: Capability[];
  defaultTextModel: string;
  defaultImageModel: string;
  keyHelp: string;
  docs: string;
  supportsVertex?: boolean;
  customBaseUrl?: boolean;
}

export interface FeatureRoute {
  provider: ProviderId | '';
  model: string;
  temperature: number | null;
}

export interface Price {
  inputPer1M: number;
  outputPer1M: number;
  perImage: number;
}

export interface Safety {
  maxTokens: number;
  redactPii: boolean;
  logPrompts: boolean;
  dataSharingAcknowledged: boolean;
}

export interface Budget {
  monthlyLimit: number;
  currency: string;
  thresholds: number[];
  hardStop: boolean;
}

export interface AiConfig {
  providers: Record<ProviderId, ProviderConfig>;
  features: Record<FeatureId, FeatureRoute>;
  pricing: Record<string, Price>;
  safety: Safety;
  budget: Budget;
  catalog: Record<ProviderId, CatalogEntry>;
  featureCatalog: Record<FeatureId, { label: string; capability: Capability; temperature?: number }>;
  updatedAt?: string | null;
}

export interface UsageRow {
  name: string;
  calls: number;
  cost: number;
  tokens: number;
}

export interface AiCall {
  id: string;
  createdAt: string;
  feature: string;
  provider: string;
  model: string;
  status: 'ok' | 'error';
  inputTokens: number;
  outputTokens: number;
  images: number;
  estimatedCost: number;
  priced: boolean;
  latencyMs: number;
  errorCode: string;
}

export interface MonthToDate {
  month: string;
  cost: number;
  calls: number;
  notified: number[];
}

export interface Observability {
  rangeDays: number;
  totals: { calls: number; errors: number; errorRate: number; tokens: number; cost: number; unpricedCalls: number; latencyP50: number; latencyP95: number };
  byProvider: UsageRow[];
  byModel: UsageRow[];
  byFeature: UsageRow[];
  daily: { date: string; calls: number; errors: number; cost: number }[];
  recent: AiCall[];
  truncated: boolean;
  monthToDate: MonthToDate;
}

export interface BudgetStatus extends Budget {
  monthToDate: MonthToDate;
  percentUsed: number | null;
  blocked: boolean;
}

export interface TestResult {
  kind: Capability;
  text?: string;
  image?: string;
  inputTokens?: number;
  outputTokens?: number;
  latencyMs: number;
  finishReason?: string;
  estimatedCost: number;
  priced: boolean;
  provider: string;
  model: string;
}

export type InsightKind = 'website' | 'payments' | 'feeds' | 'users';

export interface Insight {
  id: string;
  kind: InsightKind;
  summary: string;
  findings: string[];
  recommendations: string[];
  provider: string;
  model: string;
  createdAt: string;
}

export interface SecurityFinding {
  id: string;
  rule: string;
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info';
  title: string;
  evidence: Record<string, unknown>;
  recommendedAction: string;
  status: 'open' | 'resolved' | 'dismissed';
  lastSeenAt?: string;
  updatedAt?: string;
}

export interface SecurityScan {
  id: string;
  windowHours: number;
  findingCount: number;
  bySeverity: Record<string, number>;
  coverage: Record<string, unknown>;
  triage: { summary: string; priorities: string[]; provider: string; model: string } | null;
  triageError: string;
  mode: 'ai' | 'rules';
  createdAt: string;
}

export const PROVIDER_ORDER: ProviderId[] = ['gemini', 'openai', 'anthropic', 'xai', 'nvidia', 'openrouter'];
export const FEATURE_ORDER: FeatureId[] = [
  'feed_content',
  'banner_image',
  'avatar_image',
  'website_summary',
  'payment_summary',
  'feeds_summary',
  'user_behaviour_summary',
  'threat_detection',
];

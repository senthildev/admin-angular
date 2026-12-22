import { Branding, Footer, Theme, ThemeTokens } from '../../core/models/site.models';

export interface AnalyticsSettings {
  measurementId: string;
  ga4PropertyId: string;
  consentRequired: boolean;
}

export interface GeneralSettings {
  maintenanceMode: boolean;
  allowNotifications: boolean;
  dateFormat: string;
  currency: string;
}

export interface WebsiteSettings {
  branding: Branding;
  theme: Theme;
  footer: Footer;
  analytics: AnalyticsSettings;
  general: GeneralSettings;
  updatedAt?: string;
}

export const TOKEN_FIELDS: { key: keyof ThemeTokens; label: string; hint: string }[] = [
  { key: 'primary', label: 'Primary', hint: 'Buttons, active navigation, links' },
  { key: 'secondary', label: 'Secondary', hint: 'Secondary buttons and neutral accents' },
  { key: 'accent', label: 'Accent', hint: 'Highlights and charts' },
  { key: 'background', label: 'Page background', hint: 'Behind cards' },
  { key: 'surface', label: 'Surface / card', hint: 'Cards, dialogs, menus' },
  { key: 'text', label: 'Main text', hint: 'Headings and body text' },
  { key: 'textMuted', label: 'Secondary text', hint: 'Labels, hints, captions' },
  { key: 'border', label: 'Border', hint: 'Dividers and outlines' },
  { key: 'success', label: 'Success', hint: 'Positive states' },
  { key: 'warning', label: 'Warning', hint: 'Attention states' },
  { key: 'error', label: 'Error', hint: 'Errors and destructive actions' },
];

export const DATE_FORMATS = ['dd MMM yyyy', 'dd/MM/yyyy', 'MM/dd/yyyy', 'yyyy-MM-dd', 'd MMMM yyyy'];
export const CURRENCIES = ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD', 'AUD', 'CAD', 'SAR', 'JPY'];

export const HEX = /^#[0-9a-fA-F]{6}$/;

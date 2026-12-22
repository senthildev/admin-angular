export interface ThemeTokens {
  primary: string;
  secondary: string;
  accent: string;
  background: string;
  surface: string;
  text: string;
  textMuted: string;
  border: string;
  success: string;
  warning: string;
  error: string;
}

export type ThemeMode = 'light' | 'dark' | 'system';
export type ThemePreset = 'default' | 'orange' | 'blue' | 'green' | 'purple' | 'slate' | 'custom';

export interface Theme {
  preset: ThemePreset;
  defaultMode: ThemeMode;
  light: ThemeTokens;
  dark: ThemeTokens;
}

export interface Branding {
  name: string;
  tagline: string;
  logoUrl: string;
  compactLogoUrl: string;
  faviconUrl: string;
  supportEmail: string;
  supportPhone: string;
  publicUrl: string;
  defaultLanguage: string;
  timezone: string;
}

export interface FooterLink {
  label: string;
  url: string;
}

export interface Footer {
  copyrightText: string;
  copyrightYear: number;
  links: FooterLink[];
}

export interface PublicSite {
  branding: Branding;
  theme: Theme;
  footer: Footer;
  analytics?: { measurementId: string; consentRequired: boolean };
}

export interface FirebaseWebConfig {
  apiKey: string;
  authDomain: string;
  projectId: string;
  storageBucket?: string;
  messagingSenderId?: string;
  appId?: string;
  measurementId?: string;
}

export interface InstallStatus {
  installed: boolean;
  state: 'pending' | 'claimed' | 'installed';
  projectId: string;
  ownershipMethods: ('google' | 'setup_code')[];
  webConfig: FirebaseWebConfig | null;
  site?: PublicSite;
}

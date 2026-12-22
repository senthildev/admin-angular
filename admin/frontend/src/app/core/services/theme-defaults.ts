import { PublicSite, Theme, ThemePreset, ThemeTokens } from '../models/site.models';

const ORANGE_LIGHT: ThemeTokens = {
  primary: '#FF3D00', secondary: '#475467', accent: '#7A3CF0', background: '#F5F6F8', surface: '#FFFFFF',
  text: '#1D2939', textMuted: '#667085', border: '#E5E7EB', success: '#16A34A', warning: '#F59E0B', error: '#DC2626',
};
const DARK_BASE = {
  background: '#0F1218', surface: '#171B24', text: '#F2F4F7', textMuted: '#98A2B3', border: '#2A3140',
  success: '#22C55E', warning: '#FBBF24', error: '#F87171',
};

/** Default brand: blue on a cool off-white with an orange accent. */
const DEFAULT_LIGHT: ThemeTokens = {
  primary: '#0B57D0', secondary: '#455369', accent: '#E8710A', background: '#F8FAFF', surface: '#FFFFFF',
  text: '#202124', textMuted: '#505A68', border: '#D7DFEB', success: '#188038', warning: '#B06000', error: '#B3261E',
};
const DEFAULT_DARK: ThemeTokens = {
  primary: '#A8C7FA', secondary: '#A3AFC2', accent: '#F6A35B', background: '#0E1420', surface: '#172033',
  text: '#E8EEF8', textMuted: '#A3AFC2', border: '#2B3850', success: '#6DD58C', warning: '#FFB95C', error: '#F2B8B5',
};

/** Mirrors backend app/services/themes.py (the server's copy is authoritative). */
export const THEME_PRESETS: Record<Exclude<ThemePreset, 'custom'>, { light: ThemeTokens; dark: ThemeTokens }> = {
  default: { light: DEFAULT_LIGHT, dark: DEFAULT_DARK },
  orange: { light: ORANGE_LIGHT, dark: { ...DARK_BASE, primary: '#FF6A3D', secondary: '#98A2B3', accent: '#A78BFA' } },
  blue: { light: { ...ORANGE_LIGHT, primary: '#2563EB', accent: '#0EA5E9' }, dark: { ...DARK_BASE, primary: '#60A5FA', secondary: '#98A2B3', accent: '#38BDF8' } },
  green: { light: { ...ORANGE_LIGHT, primary: '#059669', accent: '#0D9488' }, dark: { ...DARK_BASE, primary: '#34D399', secondary: '#98A2B3', accent: '#2DD4BF' } },
  purple: { light: { ...ORANGE_LIGHT, primary: '#7C3AED', accent: '#DB2777' }, dark: { ...DARK_BASE, primary: '#A78BFA', secondary: '#98A2B3', accent: '#F472B6' } },
  slate: { light: { ...ORANGE_LIGHT, primary: '#334155', accent: '#0EA5E9' }, dark: { ...DARK_BASE, primary: '#CBD5E1', secondary: '#98A2B3', accent: '#38BDF8' } },
};

export function presetTheme(name: Exclude<ThemePreset, 'custom'> = 'default'): Theme {
  const p = THEME_PRESETS[name];
  return { preset: name, defaultMode: 'light', light: { ...p.light }, dark: { ...p.dark } };
}

export const DEFAULT_SITE: PublicSite = {
  branding: {
    name: 'Admin Panel', tagline: '', logoUrl: '/admin/brand/logo.svg', compactLogoUrl: '/admin/brand/logo.svg',
    faviconUrl: '/admin/brand/logo.svg', supportEmail: '', supportPhone: '', publicUrl: '', defaultLanguage: 'en', timezone: 'Asia/Kolkata',
  },
  theme: presetTheme('default'),
  footer: { copyrightText: 'All rights reserved.', copyrightYear: new Date().getFullYear(), links: [] },
};

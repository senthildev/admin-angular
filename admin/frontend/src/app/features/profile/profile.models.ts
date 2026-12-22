export interface Profile {
  uid: string;
  displayName: string;
  username: string;
  email: string;
  emailVerified: boolean;
  pendingEmail: string;
  phone: string;
  phoneVerified: boolean;
  photoURL: string;
  address: string;
  state: string;
  postalCode: string;
  country: string;
  language: string;
  timezone: string;
  role: string;
  status: string;
  createdAt: string | null;
  lastLoginAt: string | null;
}

export const LANGUAGES = [
  { code: 'en', label: 'English' }, { code: 'hi', label: 'हिन्दी (Hindi)' }, { code: 'ta', label: 'தமிழ் (Tamil)' },
  { code: 'te', label: 'తెలుగు (Telugu)' }, { code: 'kn', label: 'ಕನ್ನಡ (Kannada)' }, { code: 'ml', label: 'മലയാളം (Malayalam)' },
  { code: 'mr', label: 'मराठी (Marathi)' }, { code: 'bn', label: 'বাংলা (Bengali)' }, { code: 'fr', label: 'Français' },
  { code: 'de', label: 'Deutsch' }, { code: 'es', label: 'Español' }, { code: 'ar', label: 'العربية' },
];

export const COUNTRIES = [
  'India', 'United States', 'United Kingdom', 'United Arab Emirates', 'Singapore', 'Australia', 'Canada', 'Germany',
  'France', 'Saudi Arabia', 'Malaysia', 'Sri Lanka', 'Nepal', 'Bangladesh', 'Qatar', 'South Africa', 'Japan', 'Other',
];

/** IANA time zones supported by this browser (fallback list for older engines). */
export function timeZones(): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (k: string) => string[] };
  return intl.supportedValuesOf?.('timeZone') ?? ['Asia/Kolkata', 'UTC', 'Europe/London', 'America/New_York', 'Asia/Dubai', 'Asia/Singapore'];
}

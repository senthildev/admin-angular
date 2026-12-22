export const environment = {
  production: false,
  apiBase: '/admin/api/v1',
  emulators: { host: '127.0.0.1', authPort: 9099, storagePort: 9199 } as null | { host: string; authPort: number; storagePort: number },
  /** Emulators only: the setup wizard uses the demo-admin project. */
  firebase: null as null | { apiKey: string; authDomain: string; projectId: string; storageBucket?: string; messagingSenderId?: string; appId?: string },
};

export const environment = {
  production: true,
  /** Same-origin API (Firebase Hosting rewrites /admin/api/** to the backend). */
  apiBase: '/admin/api/v1',
  emulators: null as null | { host: string; authPort: number; storagePort: number },
  /** Optional Firebase web config to pre-fill the setup wizard. Leave null: the wizard reads it from
   *  Hosting's /__/firebase/init.json or asks the installer to paste it. Public identifiers, not secrets. */
  firebase: null as null | { apiKey: string; authDomain: string; projectId: string; storageBucket?: string; messagingSenderId?: string; appId?: string },
};

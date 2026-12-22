import { CheckoutResponse } from './subscription.api';

declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => { open(): void; on(event: string, cb: (r: unknown) => void): void };
  }
}

const RAZORPAY_JS = 'https://checkout.razorpay.com/v1/checkout.js';

function loadScript(src: string): Promise<void> {
  if (document.querySelector(`script[src="${src}"]`)) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = src;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error('The payment window could not be loaded. Check your connection or content blockers.'));
    document.head.appendChild(s);
  });
}

/**
 * Opens the gateway's checkout. The browser outcome is only a hint: the subscription is
 * activated when the server receives the gateway's verified webhook.
 * Resolves when the checkout window closes (Razorpay) or just before redirecting away.
 */
export async function launchCheckout(c: CheckoutResponse, onDismiss: (paid: boolean) => void): Promise<void> {
  switch (c.kind) {
    case 'razorpay_js': {
      await loadScript(RAZORPAY_JS);
      if (!window.Razorpay) throw new Error('Razorpay checkout is unavailable.');
      const rzp = new window.Razorpay({
        ...c.params,
        handler: () => onDismiss(true),
        modal: { ondismiss: () => onDismiss(false) },
        theme: { color: getComputedStyle(document.documentElement).getPropertyValue('--adm-primary').trim() || '#FF3D00' },
      });
      rzp.open();
      return;
    }
    case 'redirect':
      location.assign(String(c.params['url']));
      return;
    case 'form_post': {
      const form = document.createElement('form');
      form.method = 'POST';
      form.action = String(c.params['action']);
      for (const [k, v] of Object.entries((c.params['fields'] ?? {}) as Record<string, string>)) {
        const input = document.createElement('input');
        input.type = 'hidden';
        input.name = k;
        input.value = v;
        form.appendChild(input);
      }
      document.body.appendChild(form);
      form.submit();
      return;
    }
  }
}

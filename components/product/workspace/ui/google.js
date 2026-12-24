import { challengeKey, screen } from './auth.js';

const root = document.querySelector('#app');
const prompts = {
  login: ['Sign in with Google', 'Your first Google sign-in creates a private workspace. Already use a password? Sign in with it first and link Google in your account settings to keep your projects together.'],
  link: ['Link Google', 'Choose the Google account you want to use for this workspace. Your Kestrel password will still work.'],
  delete: ['Verify your account', 'Choose the same Google account you use for Kestrel. You’ll have one more chance to confirm before your projects are deleted.'],
};

// Only this separate page uses Google Identity Services. No workspace or password
// fields are rendered here. Consume the public challenge once per navigation.
function readChallenge() {
  try {
    const data = sessionStorage.getItem(challengeKey);
    sessionStorage.removeItem(challengeKey);
    const challenge = JSON.parse(data);
    if (typeof challenge?.action === 'string' && Object.hasOwn(prompts, challenge.action)
      && typeof challenge.client_id === 'string' && challenge.client_id
      && typeof challenge.nonce === 'string' && challenge.nonce) return challenge;
  } catch { /* Expired or unavailable tab storage. */ }
  return null;
}

function loadGoogle() {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    const timer = setTimeout(reject, 15000);
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.onload = () => { clearTimeout(timer); resolve(window.google?.accounts?.id); };
    script.onerror = () => { clearTimeout(timer); reject(); };
    document.head.append(script);
  });
}

async function request(path, options = {}) {
  const res = await fetch(path, { credentials: 'same-origin', cache: 'no-store', redirect: 'error', ...options });
  if (res.status === 409) throw new Error('This Google identity is already connected. Sign in to the existing workspace or select a different Google account.');
  if (res.status === 403) throw new Error('Use the Google account connected to this workspace and start again.');
  if (res.status === 401) throw new Error('Google verification failed or expired. Return to Kestrel and start again.');
  if (!res.ok) throw new Error('Sign-in request failed. Please try again shortly.');
  return res.json();
}

async function start() {
  const challenge = readChallenge();
  const account = Boolean(challenge && challenge.action !== 'login');
  const [title, detail] = challenge ? prompts[challenge.action] :
    ['Sign-in expired', 'Return to Kestrel and start Google sign-in again.'];
  const panel = screen(root, title, detail, account);
  const box = document.createElement('div');
  box.className = 'ka-google';
  const status = document.createElement('p');
  status.className = 'ka-hint';
  status.setAttribute('role', 'status');
  const error = document.createElement('p');
  error.className = 'ka-error';
  error.setAttribute('role', 'alert');
  const footer = document.createElement('div');
  footer.className = 'ka-footer';
  const back = document.createElement('a');
  back.className = 'ka-link';
  back.href = account ? '/#/account' : '/';
  back.textContent = account ? 'Back to account settings' : 'Back to sign in';
  footer.append(back);
  panel.append(box, status, error, footer);
  if (!challenge) return;

  const { action, client_id, nonce } = challenge;
  const deleting = action === 'delete';
  if (deleting) panel.classList.add('ka-danger');
  const fail = message => {
    box.replaceChildren();
    status.textContent = '';
    error.textContent = message;
    back.focus();
  };

  let session;
  async function finish(credential) {
    box.replaceChildren();
    status.textContent = deleting ? 'Deleting your account…' : 'Verifying your account…';
    try {
      const headers = { 'Content-Type': 'application/json' };
      if (account) headers['X-Kestrel-CSRF'] = session.csrf;
      const result = await request('/api/auth/google', {
        method: 'POST', headers, body: JSON.stringify({ credential }),
      });
      if (result.authenticated !== !deleting) throw new Error('Unexpected session.');
      location.replace(action === 'link' ? '/#/account' : '/');
    } catch (err) {
      fail(err instanceof TypeError ? 'Couldn’t confirm the request. Return to Kestrel to check your account, then try again.' : err.message);
    }
  }

  let received = false;
  function callback(response) {
    if (received) return;
    received = true;
    if (typeof response?.credential !== 'string' || !response.credential) {
      return fail('No account was selected. Return to Kestrel and try again.');
    }
    if (!deleting) return finish(response.credential);
    const confirm = document.createElement('button');
    confirm.type = 'button';
    confirm.className = 'ka-primary';
    confirm.textContent = 'Permanently delete account';
    confirm.addEventListener('click', () => finish(response.credential), { once: true });
    box.replaceChildren(confirm);
    status.textContent = 'This deletes your Kestrel account and every project in it. You can’t undo this action.';
    back.textContent = 'Cancel';
    back.focus();
  }

  status.textContent = 'Preparing Google sign-in…';
  try {
    session = await request('/api/auth/session');
    if (session.authenticated !== account || (account && !session.csrf)) {
      return fail('Your session changed. Return to Kestrel and start again.');
    }
    const google = await loadGoogle();
    google.initialize({ client_id, nonce, callback, auto_select: false, button_auto_select: false, ux_mode: 'popup' });
    google.renderButton(box, {
      type: 'standard', theme: 'outline', size: 'large', shape: 'pill', text: 'continue_with',
      width: Math.min(400, Math.floor(panel.clientWidth)),
    });
    status.textContent = '';
  } catch {
    fail('Google sign-in couldn’t load. Check your connection and allow Google sign-in in your browser, then try again.');
  }
}

window.addEventListener('pageshow', event => { if (event.persisted) location.replace('/'); });
start();

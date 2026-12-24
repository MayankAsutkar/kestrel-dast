const site = '/';
export const challengeKey = 'kestrel.google.challenge';

const screens = {
  login: ['Welcome back', 'Sign in to your Kestrel workspace.', 'Sign in', 'Signing in…'],
  signup: ['Create an account', 'Choose a username and password for your workspace.', 'Create account', 'Creating account…'],
  recover: ['Reset your password', 'Enter the recovery code you saved for this account. You’ll get a new code after the reset.', 'Reset password', 'Resetting password…'],
  password: ['Change password', 'Other sessions will be signed out when you change your password.', 'Change password', 'Changing password…'],
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(text, action, className = 'ka-link') {
  const node = el('button', className, text);
  node.type = 'button';
  node.addEventListener('click', action);
  return node;
}

function externalLink(text, path, className) {
  const link = el('a', className, text);
  link.href = site + path;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

export function screen(root, title, description, account) {
  const shell = el('div', 'ka');
  const header = el('header', 'ka-header');
  const brand = externalLink('KESTREL', '', 'ka-brand');
  brand.removeAttribute('target');
  brand.setAttribute('aria-label', 'Kestrel home');
  const logo = el('img');
  logo.src = '/favicon.svg';
  logo.alt = '';
  brand.prepend(logo);
  const links = el('nav', 'ka-nav');
  links.append(externalLink('Privacy', 'privacy.html', 'ka-tour'), externalLink('Read-only tour', 'demo.html', 'ka-tour'));
  header.append(brand, links);

  const layout = el('div', 'ka-layout');
  const art = el('div', 'ka-art');
  art.setAttribute('aria-hidden', 'true');
  const bird = el('img');
  bird.src = '/bird-blueprint.svg';
  bird.alt = '';
  art.append(bird);
  const panel = el('section', 'ka-panel');
  panel.setAttribute('aria-labelledby', 'ka-title');
  const heading = el('h1', null, title);
  heading.id = 'ka-title';
  heading.tabIndex = -1;
  panel.append(
    el('p', 'ka-kicker', account ? 'Account settings' : 'Workspace access'),
    heading,
    el('p', 'ka-description', description),
  );
  layout.append(art, panel);
  shell.append(header, layout);
  root.replaceChildren(shell);
  heading.focus();
  return panel;
}

function field(form, name, label, autocomplete, hint = '', allowReveal = true) {
  const group = el('div', 'ka-field');
  const caption = el('label', null, label);
  const input = el('input', 'ka-input');
  input.name = name;
  input.id = caption.htmlFor = 'ka-' + name;
  input.type = name === 'username' || name === 'confirm_username' ? 'text' : 'password';
  input.autocomplete = autocomplete;
  input.autocapitalize = 'none';
  input.spellcheck = false;
  input.required = true;
  const row = el('div', 'ka-row');
  row.append(input);
  if (input.type === 'password' && allowReveal) {
    const toggle = button('Show', () => {
      const visible = input.type === 'password';
      input.type = visible ? 'text' : 'password';
      toggle.textContent = visible ? 'Hide' : 'Show';
      toggle.setAttribute('aria-label', toggle.textContent + ' ' + label.toLowerCase());
    }, 'ka-reveal');
    toggle.setAttribute('aria-label', 'Show ' + label.toLowerCase());
    toggle.setAttribute('aria-controls', input.id);
    row.append(toggle);
  }
  group.append(caption, row);
  if (hint) {
    const note = el('p', 'ka-hint', hint);
    note.id = input.id + '-hint';
    input.setAttribute('aria-describedby', note.id);
    group.append(note);
  }
  form.append(group);
  return input;
}

function showRecoveryCode(root, session, onLogin) {
  const { recovery_code: code, ...account } = session;
  const panel = screen(root, 'Save your recovery code',
    'Store this one-time code in a password manager. You’ll need it if you forget your password. You can only view it here.');
  const saved = el('label', 'ka-saved');
  const check = el('input');
  check.type = 'checkbox';
  saved.append(check, 'I’ve saved my recovery code');
  const box = el('div', 'ka-codebox');
  const value = el('code', 'ka-code', code);
  value.setAttribute('data-recovery-code', '');
  const copyStatus = el('p', 'ka-hint');
  copyStatus.setAttribute('role', 'status');
  const copy = button('Copy code', async () => {
    try {
      await navigator.clipboard.writeText(code);
      copyStatus.textContent = 'Code copied. Save it somewhere private.';
    } catch {
      copyStatus.textContent = 'Select the code above and copy it manually.';
    }
  });
  box.append(value, copy);
  const proceed = button('Continue to workspace', () => {
    if (!check.checked || proceed.disabled) return;
    proceed.disabled = true;
    value.textContent = '';
    onLogin(account);
  }, 'ka-primary');
  proceed.disabled = true;
  check.addEventListener('change', () => { proceed.disabled = !check.checked; });
  panel.append(box, copyStatus, saved, proceed);
}

function confirmDeletion(root, api, username, onLogin, cancel) {
  const panel = screen(root, 'Delete your account?',
    'This permanently deletes your Kestrel account and all stored projects. You can’t undo this action.', true);
  panel.classList.add('ka-danger');
  const form = el('form', 'ka-form');
  form.method = 'post';
  const password = field(form, 'password', 'Current password', 'current-password', '', false);
  const confirmation = field(form, 'confirm_username', 'Type username to confirm', 'off', username);
  const error = el('p', 'ka-error');
  error.setAttribute('role', 'alert');
  const submit = el('button', 'ka-primary', 'Permanently delete account');
  submit.type = 'submit';
  const back = button('Cancel', () => {
    form.reset();
    cancel();
  });
  form.append(error, submit, back);
  panel.append(form);

  function update() {
    submit.disabled = !password.value || confirmation.value !== username;
    error.textContent = '';
  }
  update();
  form.addEventListener('input', update);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled || !password.value || confirmation.value !== username) return;
    submit.disabled = back.disabled = password.disabled = confirmation.disabled = true;
    submit.textContent = 'Deleting account…';
    form.setAttribute('aria-busy', 'true');
    try {
      const result = await api('/api/auth/delete', { password: password.value });
      if (result?.authenticated !== false) throw new Error();
    } catch {
      password.value = '';
      back.disabled = password.disabled = confirmation.disabled = false;
      submit.textContent = 'Permanently delete account';
      form.removeAttribute('aria-busy');
      error.textContent = 'Couldn’t confirm deletion. Check your current password and try again.';
      password.focus();
      return;
    }
    form.reset();
    onLogin({ authenticated: false });
  });
}

async function startGoogle(api, body) {
  const { action, nonce, client_id } = await api('/api/auth/google/challenge', body);
  if (action !== body.action || !nonce || !client_id) throw new Error('Couldn’t start Google sign-in. Please retry.');
  try {
    sessionStorage.setItem(challengeKey, JSON.stringify({ action, nonce, client_id }));
  } catch {
    throw new Error('Allow site storage in this browser to continue with Google.');
  }
  location.replace('/google.html');
}

function offerGoogle(panel, form, api, fail) {
  const option = el('div', 'ka-provider');
  const start = button('Continue with Google', async () => {
    if (start.disabled) return;
    const controls = panel.querySelectorAll('button, input');
    for (const control of controls) control.disabled = true;
    start.textContent = 'Opening Google sign-in…';
    try {
      await startGoogle(api, { action: 'login' });
    } catch (err) {
      for (const control of controls) control.disabled = false;
      start.textContent = 'Continue with Google';
      fail(err.message);
    }
  }, 'ka-secondary');
  start.disabled = form.hasAttribute('aria-busy');
  option.append(el('span', 'ka-divider', 'or'), start);
  form.after(option);
}

function confirmGoogle(root, api, session, action, cancel) {
  const deleting = action === 'delete';
  const unlinking = action === 'unlink';
  const [title, detail, label] = {
    link: ['Link Google', 'Enter your current Kestrel password, then choose the Google account you want to use for this workspace.', 'Continue with Google'],
    unlink: ['Unlink Google?', 'You’ll still be able to sign in with your Kestrel username and password.', 'Unlink Google'],
    delete: ['Delete your account?', 'This permanently deletes your Kestrel account and all its projects. You’ll need to sign in with Google again to confirm.', 'Verify with Google'],
  }[action];
  const panel = screen(root, title, detail, true);
  if (deleting) panel.classList.add('ka-danger');
  const form = el('form', 'ka-form');
  form.method = 'post';
  form.append(el('p', 'ka-user', 'Signed in as ' + session.username));
  let input;
  if (deleting) {
    input = field(form, 'confirm_username', 'Type username to confirm', 'off', session.username);
  } else {
    const name = el('input');
    name.type = 'hidden';
    name.name = name.autocomplete = 'username';
    name.value = session.username;
    form.append(name);
    input = field(form, 'password', 'Current password', 'current-password', '', false);
  }
  const error = el('p', 'ka-error');
  error.setAttribute('role', 'alert');
  const submit = el('button', 'ka-primary', label);
  submit.type = 'submit';
  const back = button('Cancel', cancel);
  form.append(error, submit, back);
  panel.append(form);
  const valid = () => deleting ? input.value === session.username : Boolean(input.value);
  submit.disabled = true;
  form.addEventListener('input', () => {
    submit.disabled = !valid();
    error.textContent = '';
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled || !valid()) return;
    submit.disabled = input.disabled = back.disabled = true;
    submit.textContent = unlinking ? 'Unlinking…' : 'Opening Google sign-in…';
    try {
      if (unlinking) {
        await api('/api/auth/google/unlink', { password: input.value });
        location.reload();
      } else {
        await startGoogle(api, deleting ? { action } : { action, password: input.value });
      }
    } catch (err) {
      input.value = '';
      input.disabled = back.disabled = false;
      submit.textContent = label;
      error.textContent = err.message;
      input.focus();
    }
  });
}

function renderForm(root, api, onLogin, mode, username, provider, onBack, session) {
  const [title, description, submitText, busyText] = screens[mode];
  const account = mode === 'password';
  const panel = screen(root, title, description, account);
  const form = el('form', 'ka-form');
  form.method = 'post';
  const switchTo = next => renderForm(root, api, onLogin, next, user.value, provider);
  let user;
  if (account) {
    form.append(el('p', 'ka-user', 'Signed in as ' + username));
    // Associate the new password with the current account in password managers.
    user = el('input');
    user.type = 'hidden';
    user.name = user.autocomplete = 'username';
    form.append(user);
  } else {
    user = field(form, 'username', 'Username', 'username', mode === 'signup'
      ? 'Use 3–32 letters (A–Z), numbers, dots, hyphens or underscores. Start with a letter or number.' : '');
  }
  user.value = username;
  const current = account && field(form, 'current_password', 'Current password', 'current-password');
  const recovery = mode === 'recover' && field(form, 'recovery_code', 'Recovery code', 'off');
  const login = mode === 'login';
  const change = account || mode === 'recover';
  const password = field(form, change ? 'new_password' : 'password', change ? 'New password' : 'Password',
    login ? 'current-password' : 'new-password', login ? '' : 'Use 15–128 characters. Spaces are allowed.');
  const confirm = !login && field(form, 'confirm_password', 'Confirm password', 'new-password');
  if (login) form.append(button('Forgot password?', () => switchTo('recover'), 'ka-link ka-forgot'));

  const error = el('p', 'ka-error');
  error.setAttribute('role', 'alert');
  error.tabIndex = -1;
  const submit = el('button', 'ka-primary', submitText);
  submit.type = 'submit';
  form.append(error, submit);
  const footer = el('div', 'ka-footer');
  if (account) {
    const cancel = () => renderAccount(root, api, session, onLogin, onBack, provider);
    const remove = button('Delete account', () => {
      form.reset();
      confirmDeletion(root, api, username, onLogin, cancel);
    }, 'ka-link ka-delete');
    footer.classList.add('ka-account');
    footer.append(button('Back to workspace', onBack), remove);
    provider.then(enabled => {
      if (!enabled || !panel.isConnected) return;
      const linked = session.google_linked;
      const setting = el('div', 'ka-setting');
      const manage = button(linked ? 'Unlink Google' : 'Link Google', () => {
        form.reset();
        confirmGoogle(root, api, session, linked ? 'unlink' : 'link', cancel);
      });
      manage.disabled = form.hasAttribute('aria-busy');
      setting.append(el('span', '', linked ? 'Google linked' : 'Google sign-in'), manage);
      footer.before(setting);
    });
  } else if (login) {
    footer.append('New to Kestrel?', button('Create account', () => switchTo('signup')));
  } else {
    footer.append(button('Back to sign in', () => switchTo('login')));
  }
  panel.append(form, footer);
  if (login || mode === 'signup') {
    provider.then(enabled => {
      if (enabled && panel.isConnected) offerGoogle(panel, form, api, fail);
    });
  }

  function fail(message, input) {
    error.textContent = message;
    if (input) {
      input.setAttribute('aria-invalid', 'true');
      input.setAttribute('aria-errormessage', 'ka-error');
    }
    (input || error).focus();
  }
  error.id = 'ka-error';
  form.addEventListener('input', () => {
    error.textContent = '';
    for (const input of form.querySelectorAll('[aria-invalid]')) {
      input.removeAttribute('aria-invalid');
      input.removeAttribute('aria-errormessage');
    }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const name = user.value.trim();
    if (!account && !/^[a-zA-Z0-9][a-zA-Z0-9._-]{2,31}$/.test(name)) {
      return fail('Enter a 3–32 character username beginning with a letter or number. Only A–Z, 0–9, dots, hyphens and underscores are allowed.', user);
    }
    if (recovery && !recovery.value.trim()) return fail('Enter your recovery code.', recovery);
    const length = Array.from(password.value).length;
    if (!login && (length < 15 || length > 128)) {
      return fail('Use a password between 15 and 128 characters long.', password);
    }
    if (confirm && password.value !== confirm.value) return fail('The passwords don’t match.', confirm);

    const body = account ? { current_password: current.value } : { username: name };
    if (recovery) body.recovery_code = recovery.value.trim();
    body[password.name] = password.value;
    error.textContent = '';
    form.setAttribute('aria-busy', 'true');
    submit.textContent = busyText;
    const controls = panel.querySelectorAll('button, input');
    for (const control of controls) control.disabled = true;
    let result;
    try {
      result = await api('/api/auth/' + mode, body);
      if (!result?.authenticated) throw new Error('Could not establish a session. Please sign in again.');
      if ((mode === 'signup' || mode === 'recover') && !result.recovery_code) {
        throw new Error('No recovery code was returned. Keep your new password safe and try signing in.');
      }
    } catch (err) {
      // Google controls may finish loading while password verification is in flight.
      for (const control of panel.querySelectorAll('button, input')) control.disabled = false;
      submit.textContent = submitText;
      form.removeAttribute('aria-busy');
      fail(err.message || 'Unable to complete the request. Please try again.');
      return;
    }
    if (!root.contains(panel)) return;
    form.reset();
    if (result.recovery_code) showRecoveryCode(root, result, onLogin);
    else onLogin(result);
  });
}

export function renderAuth(root, api, onLogin, mode = 'login', provider = Promise.resolve(false)) {
  renderForm(root, api, onLogin, ['signup', 'recover'].includes(mode) ? mode : 'login', '', provider);
}

export function renderAccount(root, api, session, onLogin, onBack, provider = Promise.resolve(false)) {
  if (!session.google_only) {
    renderForm(root, api, onLogin, 'password', session.username, provider, onBack, session);
    return;
  }
  const panel = screen(root, 'Your account', 'You sign in with Google. Manage your password and recovery options in your Google account.', true);
  const footer = el('div', 'ka-footer ka-account');
  footer.append(button('Back to workspace', onBack));
  panel.append(el('p', 'ka-user ka-identity', 'Signed in as ' + session.username), footer);
  provider.then(enabled => {
    if (!panel.isConnected) return;
    if (!enabled) {
      panel.append(el('p', 'ka-hint', 'Google verification is temporarily unavailable. Try again later to delete your account.'));
      return;
    }
    const cancel = () => renderAccount(root, api, session, onLogin, onBack, provider);
    footer.append(button('Delete account', () => confirmGoogle(root, api, session, 'delete', cancel), 'ka-link ka-delete'));
  });
}

// Product API client. The CSRF token lives only in this module's memory; no
// credential or token is written to localStorage, sessionStorage or cookies by
// JavaScript. The controller bearer token never reaches the browser.
import { parseEnvelope } from './logic.js';

let csrfToken = null;

export function setCsrf(value) { csrfToken = typeof value === 'string' ? value : null; }

export class ApiError extends Error {
  constructor({ status, code, message, retryable }) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryable = retryable === true;
  }
}

function newIdempotencyKey() {
  if (globalThis.crypto && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
}

export async function request(method, path, body, { idempotencyKey, timeoutMs = 15000 } = {}) {
  const headers = { Accept: 'application/json' };
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json';
    if (csrfToken) headers['X-Kestrel-CSRF'] = csrfToken;
    headers['Idempotency-Key'] = idempotencyKey || newIdempotencyKey();
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response, json;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
      signal: controller.signal,
    });
    json = await response.json();
  } catch (err) {
    if (response && !controller.signal.aborted) {
      throw new ApiError({ status: response.status, code: 'invalid_response', message: 'Non-JSON response', retryable: false });
    }
    throw new ApiError({ status: 0, code: 'network_error', message: 'Product server unreachable or timed out', retryable: true });
  } finally {
    clearTimeout(timer);
  }
  try {
    return parseEnvelope(json, response.status);
  } catch (err) {
    throw new ApiError(err);
  }
}

export const get = (path, options) => request('GET', path, undefined, options);
export const post = (path, body, opts) => request('POST', path, body, opts);
export const del = (path) => request('DELETE', path, undefined);

export const enc = encodeURIComponent;

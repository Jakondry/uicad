// Test helper: sign a licence with the TEST key.  node tests/make_licence.mjs <expires YYYY-MM-DD> [name] [id]
import { TEST_PRIVATE_JWK } from '../worker/test-key.js';
const [expires, name = 'Test Engineer', id = 'UC-TEST000001'] = process.argv.slice(2);
const b64u = b => Buffer.from(b).toString('base64url');
const key = await crypto.subtle.importKey('jwk', TEST_PRIVATE_JWK, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
const info = { v: 1, product: 'UI-CAD Pro', id, name, email: 'test@example.com', issued: new Date().toISOString().slice(0, 10), expires, order: '12345678', test: true };
const payload = b64u(new TextEncoder().encode(JSON.stringify(info)));
const sig = b64u(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, new TextEncoder().encode(payload)));
process.stdout.write(JSON.stringify({ format: 'UI-CAD-LICENCE-1', info, payload, sig }, null, 2) + '\n');

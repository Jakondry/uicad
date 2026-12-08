// uiproject.kz Worker. It runs first for every request (wrangler.jsonc, run_worker_first: true):
//  1. one canonical address: www.uiproject.kz and plain http go to https://uiproject.kz with a 301, path and query kept;
//  2. addresses of the former WordPress site answer 410 Gone (that content has no replacement here);
//  3. /api/feedback is answered here; everything else is a static file from the assets binding;
//  4. the editor itself (/cad/app/) is kept out of search results, so /cad/ stays the page people find.
import { handleFeedback, json } from './feedback.js';
import { route } from './routing.js';

const gone = () => new Response('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><title>Page removed | UI Project</title></head>' +
  '<body><h1>This page was removed</h1><p>The former content of uiproject.kz is no longer available. <a href="https://uiproject.kz/">UI Project</a> now offers engineering tools such as <a href="https://uiproject.kz/cad/">UI-CAD Online</a>.</p></body></html>',
  { status: 410, headers: { 'content-type': 'text/html; charset=utf-8', 'x-robots-tag': 'noindex', 'cache-control': 'public, max-age=3600' } });

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const r = route(url);
    if (r && r.redirect) return new Response(null, { status: 301, headers: { location: r.redirect, 'cache-control': 'public, max-age=86400' } });
    if (r && r.gone) return gone();
    try {
      if (url.pathname === '/api/feedback' || url.pathname.startsWith('/api/feedback/')) return await handleFeedback(req, env, url);
    } catch (e) {
      console.error('feedback', e && e.stack || e);
      return json({ error: 'Something went wrong on the server. Please try again.' }, 500);
    }
    if (url.pathname.startsWith('/api/')) return json({ error: 'Not found.' }, 404);
    const res = await env.ASSETS.fetch(req);
    // the assets binding answers /cad, /index.html, /cad/about.html with a temporary 307: make them permanent
    if (res.status === 307 && res.headers.get('location')) return new Response(null, { status: 301, headers: { location: res.headers.get('location'), 'cache-control': 'public, max-age=86400' } });
    if (url.pathname.startsWith('/cad/app/') && !res.headers.has('x-robots-tag')) {
      const out = new Response(res.body, res);
      out.headers.set('x-robots-tag', 'noindex');
      return out;
    }
    return res;
  },
};

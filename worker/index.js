// uiproject.kz Worker. Static pages are served by the assets binding; this script only answers /api/*.
import { handleFeedback, json } from './feedback.js';

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    try {
      if (url.pathname === '/api/feedback' || url.pathname.startsWith('/api/feedback/')) return await handleFeedback(req, env, url);
    } catch (e) {
      console.error('feedback', e && e.stack || e);
      return json({ error: 'Something went wrong on the server. Please try again.' }, 500);
    }
    if (url.pathname.startsWith('/api/')) return json({ error: 'Not found.' }, 404);
    return env.ASSETS.fetch(req);
  },
};

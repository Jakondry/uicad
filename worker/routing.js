// Routing rules of the uiproject.kz Worker (worker/index.js). Kept apart so tests can import them;
// a Worker's main module may export only handlers.
export const CANONICAL_HOST = 'uiproject.kz';
const OUR_HOSTS = new Set(['uiproject.kz', 'www.uiproject.kz']);

// Paths and query keys that only the old WordPress site ("Проект домов") used.
const WP_PATH = /^\/(?:wp-[a-z0-9-]+(?:\.php|\.xml)?|xmlrpc\.php|sitemap_index\.xml|[a-z_]+-sitemap\d*\.xml|feed|comments\/feed|category|tag|author|page\/\d+|\d{4}\/\d{2}|shop|cart|checkout|my-account|product|product-category|product-tag)(?:[/?]|$)/i;
const WP_QUERY = ['p', 'page_id', 'cat', 'tag', 'author', 'attachment_id', 'm', 'feed', 'preview', 'post_type', 'product', 'replytocom',
  // WooCommerce shop of the old site; Google still lists /?product_cat=uncategorized and its add-to-cart links.
  'product_cat', 'product_tag', 'add-to-cart', 'orderby', 'paged', 's'];

export function route(url) {
  if (OUR_HOSTS.has(url.hostname) && (url.hostname !== CANONICAL_HOST || url.protocol !== 'https:')) {
    return { redirect: 'https://' + CANONICAL_HOST + url.pathname + url.search };
  }
  if (url.pathname === '/index.php' && !url.search) return { redirect: url.origin + '/' };
  if (WP_PATH.test(url.pathname) || url.pathname.endsWith('.php') ||
      (url.pathname === '/' && WP_QUERY.some(k => url.searchParams.has(k)))) return { gone: true };
  return null;
}


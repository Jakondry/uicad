// Routing rules of the site's Worker (worker/index.js). Kept apart so tests can import them;
// a Worker's main module may export only handlers.
export const CANONICAL_HOST = 'tulbar.com';
const NEW_HOSTS = new Set(['tulbar.com', 'www.tulbar.com']);
// The address of the site until the move to tulbar.com (Dec 2026).
export const OLD_HOST = 'uiproject.kz';
const OLD_HOSTS = new Set(['uiproject.kz', 'www.uiproject.kz']);

// After the move these paths still answer on the old address. A recovery copy of a drawing lives in the browser's storage for
// that address only, so the editor must open there or the copy could never be reached again. cad/app/moved.js sends visitors
// without a copy on to tulbar.com. The editor needs feedback.js and /api/ on its own address.
const STAYS_ON_OLD = /^\/(?:cad\/app(?:\/|$)|api\/|feedback\.js$)/;

// Paths and query keys that only the old WordPress site ("Проект домов") used.
const WP_PATH = /^\/(?:wp-[a-z0-9-]+(?:\.php|\.xml)?|xmlrpc\.php|sitemap_index\.xml|[a-z_]+-sitemap\d*\.xml|feed|comments\/feed|category|tag|author|page\/\d+|\d{4}\/\d{2}|shop|cart|checkout|my-account|product|product-category|product-tag)(?:[/?]|$)/i;
const WP_QUERY = ['p', 'page_id', 'cat', 'tag', 'author', 'attachment_id', 'm', 'feed', 'preview', 'post_type', 'product', 'replytocom',
  // WooCommerce shop of the old site; Google still lists /?product_cat=uncategorized and its add-to-cart links.
  'product_cat', 'product_tag', 'add-to-cart', 'orderby', 'paged', 's'];
const isWordPress = url => WP_PATH.test(url.pathname) || (url.pathname.endsWith('.php') && (url.pathname !== '/index.php' || !!url.search)) ||
  (url.pathname === '/' && WP_QUERY.some(k => url.searchParams.has(k)));

// `moved`: true once uiproject.kz hands its visitors over to tulbar.com (OLD_SITE = "redirect" in wrangler.jsonc).
export function route(url, moved = false) {
  if (moved && OLD_HOSTS.has(url.hostname) && !STAYS_ON_OLD.test(url.pathname)) {
    if (isWordPress(url)) return { gone: true };
    return { redirect: 'https://' + CANONICAL_HOST + (url.pathname === '/index.php' ? '/' : url.pathname) + url.search };
  }
  const home = OLD_HOSTS.has(url.hostname) ? OLD_HOST : NEW_HOSTS.has(url.hostname) ? CANONICAL_HOST : null;
  if (home && (url.hostname !== home || url.protocol !== 'https:')) return { redirect: 'https://' + home + url.pathname + url.search };
  if (isWordPress(url)) return { gone: true };
  if (url.pathname === '/index.php') return { redirect: url.origin + '/' };
  return null;
}

// cad/app/moved.js does its work only on the old address and only after the move; everywhere else the editor gets an empty script.
export const movedScriptIsOff = (url, moved) => url.pathname === '/cad/app/moved.js' && !(moved && url.hostname === OLD_HOST);

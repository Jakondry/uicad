// node tests/seo_test.mjs : routing rules of worker/index.js (no network)
import { route } from '../worker/routing.js';
let fail = 0;
const t = (u, exp) => { const r = JSON.stringify(route(new URL(u))); const e = JSON.stringify(exp); if (r !== e) { fail++; console.log('FAIL', u, r, '!=', e); } else console.log('ok  ', u); };
t('https://uiproject.kz/', null);
t('https://uiproject.kz/cad/', null);
t('https://uiproject.kz/cad/app/?example', null);
t('https://uiproject.kz/?utm_source=x', null);
t('https://www.uiproject.kz/', { redirect: 'https://uiproject.kz/' });
t('https://www.uiproject.kz/cad/?utm_source=li&x=1', { redirect: 'https://uiproject.kz/cad/?utm_source=li&x=1' });
t('http://www.uiproject.kz/cad/app/?example', { redirect: 'https://uiproject.kz/cad/app/?example' });
t('http://uiproject.kz/feedback/', { redirect: 'https://uiproject.kz/feedback/' });
t('https://uicad.example.workers.dev/', null);
t('http://localhost:8787/', null);
t('https://uiproject.kz/index.php', { redirect: 'https://uiproject.kz/' });
for (const p of ['/wp-login.php', '/wp-admin/', '/wp-content/uploads/2024/01/a.jpg', '/wp-json/wp/v2/posts', '/xmlrpc.php', '/feed/', '/category/proekty/', '/tag/dom/', '/author/admin/', '/page/2/', '/2024/05/proekt-doma/', '/wp-sitemap.xml', '/sitemap_index.xml', '/post-sitemap.xml', '/?p=12', '/?page_id=5', '/?cat=3', '/index.php?p=4', '/old.php', '/?product_cat=uncategorized', '/?product_cat=uncategorized&add-to-cart=7', '/?add-to-cart=7', '/?product=%D0%B4%D0%BE%D0%BC-10x10', '/?s=dom', '/?orderby=price', '/shop/', '/cart/', '/checkout/', '/my-account/', '/product/dom-10x10/', '/product-category/uncategorized/'])
  t('https://uiproject.kz' + p, { gone: true });
for (const p of ['/sitemap.xml', '/robots.txt', '/favicon.png', '/feedback/', '/cad/about.html', '/api/feedback', '/admin/feedback/', '/site.css', '/.well-known/security.txt'])
  t('https://uiproject.kz' + p, null);
console.log(fail ? fail + ' failed' : 'all passed'); process.exit(fail ? 1 : 0);

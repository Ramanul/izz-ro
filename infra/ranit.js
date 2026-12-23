// Butonul „M-a rănit" (Felia 2, PR 3): primește o sesizare de vătămare, o păstrează în KV și o
// arată proprietarului. NU retrage nimic și NU cere scuze automat: o sesizare declanșează
// examinarea (content/legal/corrections.md), decizia e a unui om.
//
// BUGETUL DE SCRIERI (de ce plafonul e 60, nu 200). KV Free = 1.000 de scrieri pe zi PE CONT
// (documentația Cloudflare, KV pricing), iar `PUSH_SUBS` are deja cazul cel mai rău de
// 200 abonări (`LIMITA_ABONARI_PE_ZI`) x 3 scrieri = 600 (infra/push.js). O sesizare costă 2
// scrieri (înregistrarea + contorul zilei); 60 x 2 = 120, deci în cel mai rău caz
// 600 + 120 = 720 < 1.000. KV nu are increment atomic: plafonul de 60 este best-effort sub
// rafale paralele, dar marja de 280 de scrieri acoperă depășirile scurte fără să atingă cota
// abonărilor. Dacă plafonul urcă, se refac socotelile de aici.
//
// FĂRĂ IP ÎN KV. Turnstile primește IP-ul doar ca `remoteip` pentru verificare; înregistrarea
// nu îl păstrează, iar un contor pe IP ar costa încă o scriere pe sesizare.
//
// Textul liber poate conține date personale (ale autorului sau ale altora): se păstrează 90 de
// zile (TTL din KV) și se citește doar cu tokenul de administrare. Vezi pagina /legal/ranit/.

import { tokenCorect, cheieZi, ipClient } from './push.js';

export const LIMITA_PE_ZI = 60;
export const TTL_SECUNDE = 90 * 24 * 3600;
export const LIMITA_CORP = 8192;
export const HOST_SITE = 'izz.ro';
export const ACTIUNE_TURNSTILE = 'ranit';
const PREFIX_INREGISTRARE = 'rep:';
const PREFIX_ZI = 'rata:zi:';
const SITEVERIFY = 'https://challenges.cloudflare.com/turnstile/v0/siteverify';

export function esteCaleRanit(pathname) {
  return pathname === '/ranit' || pathname.startsWith('/ranit/');
}

function json(date, status = 200) {
  return new Response(JSON.stringify(date), {
    status,
    headers: {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store',
      'x-content-type-options': 'nosniff',
    },
  });
}

/** Citește JSON cu limită strictă pe octeți UTF-8 reali (și pe flux fără Content-Length). */
async function citesteJsonOcteti(request, max = LIMITA_CORP) {
  const declarat = request.headers.get('content-length');
  if (declarat !== null && declarat !== '') {
    const n = Number(declarat);
    if (!Number.isFinite(n) || n < 0 || n > max) {
      return { eroare: 'corp prea mare', status: 413 };
    }
  }
  const bucati = [];
  let total = 0;
  try {
    if (request.body && typeof request.body.getReader === 'function') {
      const reader = request.body.getReader();
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (!value) continue;
        total += value.byteLength;
        if (total > max) {
          void reader.cancel().catch(() => {});
          return { eroare: 'corp prea mare', status: 413 };
        }
        bucati.push(value);
      }
    } else {
      const buf = new Uint8Array(await request.arrayBuffer());
      if (buf.byteLength > max) return { eroare: 'corp prea mare', status: 413 };
      total = buf.byteLength;
      bucati.push(buf);
    }
  } catch {
    return { eroare: 'corp JSON invalid', status: 400 };
  }
  const unit = new Uint8Array(total);
  let offset = 0;
  for (const b of bucati) {
    unit.set(b, offset);
    offset += b.byteLength;
  }
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(unit);
    return { corp: JSON.parse(text) };
  } catch {
    return { eroare: 'corp JSON invalid', status: 400 };
  }
}

/** Doar adrese https://izz.ro/... fără utilizator, fără port: nimic care să arate în altă parte. */
export function urlSite(text) {
  if (typeof text !== 'string') return null;
  const curat = text.trim();
  if (!curat || curat.length > 300) return null;
  let u;
  try { u = new URL(curat); } catch { return null; }
  if (u.protocol !== 'https:' || u.hostname !== HOST_SITE) return null;
  if (u.username || u.password || u.port) return null;
  return u.origin + u.pathname + u.search;
}

/** Validează corpul. Întoarce { ok: {...} } sau { eroare }. */
export function valideaza(corp) {
  if (!corp || typeof corp !== 'object' || Array.isArray(corp)) return { eroare: 'corp invalid' };
  const token = corp.token;
  if (typeof token !== 'string' || token.length < 1 || token.length > 2048) {
    return { eroare: 'verificarea anti-roboți lipsește' };
  }
  const url = urlSite(corp.url);
  if (!url) return { eroare: 'adresa trebuie să fie o pagină de pe izz.ro' };
  const ce = typeof corp.ce === 'string' ? corp.ce.trim() : '';
  if (ce.length < 10 || ce.length > 2000) return { eroare: 'descrierea are între 10 și 2000 de caractere' };
  let contact = '';
  if (corp.contact !== undefined && corp.contact !== null && corp.contact !== '') {
    if (typeof corp.contact !== 'string' || corp.contact.trim().length > 200) {
      return { eroare: 'contactul are cel mult 200 de caractere' };
    }
    contact = corp.contact.trim();
  }
  return { ok: { token, url, ce, contact } };
}

/** Verificare Turnstile cu eșec închis: orice abatere (rețea, timp, corp ciudat) = respins. */
export async function verificaTurnstile(token, secret, ip, fetchFn = fetch) {
  const formular = new URLSearchParams({ secret, response: token });
  if (ip) formular.set('remoteip', ip);
  try {
    const r = await fetchFn(SITEVERIFY, { method: 'POST', body: formular, signal: AbortSignal.timeout(5000) });
    if (!r.ok) return false;
    const raspuns = await r.json();
    return !!raspuns
      && raspuns.success === true
      && raspuns.hostname === HOST_SITE
      && raspuns.action === ACTIUNE_TURNSTILE;
  } catch {
    return false;
  }
}

function sufixAleator() {
  const octeti = crypto.getRandomValues(new Uint8Array(4));
  return Array.from(octeti).map((b) => b.toString(16).padStart(2, '0')).join('');
}

export async function raspunsRanit(request, env, url, fetchFn = fetch) {
  const kv = env.HARM_REPORTS;

  if (url.pathname === '/ranit/trimite') {
    if (request.method !== 'POST') return json({ eroare: 'metoda neacceptată' }, 405);
    const tip = (request.headers.get('content-type') || '').split(';', 1)[0].trim().toLowerCase();
    if (tip !== 'application/json') {
      const accept = (request.headers.get('accept') || '').toLowerCase();
      const mod = (request.headers.get('sec-fetch-mode') || '').toLowerCase();
      if (accept.includes('text/html') || mod === 'navigate') {
        return Response.redirect(new URL('/legal/ranit/#ranit-fara-js', url).toString(), 303);
      }
      return json({ eroare: 'tipul conținutului trebuie să fie application/json' }, 415);
    }
    if (!kv || !env.TURNSTILE_SECRET) return json({ eroare: 'sesizările nu sunt configurate pe acest deployment' }, 503);
    const citit = await citesteJsonOcteti(request, LIMITA_CORP);
    if (citit.eroare) return json({ eroare: citit.eroare }, citit.status);
    const v = valideaza(citit.corp);
    if (v.eroare) return json({ eroare: v.eroare }, 400);

    const acum = new Date();
    const cheieContor = PREFIX_ZI + cheieZi(acum);
    let folosite;
    try { folosite = Number(await kv.get(cheieContor)) || 0; }
    catch { return json({ eroare: 'păstrarea sesizărilor nu răspunde acum' }, 503); }
    if (folosite >= LIMITA_PE_ZI) {
      return json({ eroare: 'plafonul zilnic de sesizări a fost atins; scrie la contact@izz.ro' }, 429);
    }

    const valid = await verificaTurnstile(v.ok.token, env.TURNSTILE_SECRET, ipClient(request), fetchFn);
    if (!valid) return json({ eroare: 'verificarea anti-roboți a eșuat; încearcă din nou' }, 403);

    try {
      // Contorul se scrie ÎNAINTE de înregistrare: dacă ceva cade între ele, greșim spre plafon.
      await kv.put(cheieContor, String(folosite + 1), { expirationTtl: 2 * 24 * 3600 });
      await kv.put(PREFIX_INREGISTRARE + acum.toISOString() + ':' + sufixAleator(), JSON.stringify({
        la: acum.toISOString(), url: v.ok.url, ce: v.ok.ce, contact: v.ok.contact,
      }), { expirationTtl: TTL_SECUNDE });
    } catch {
      return json({ eroare: 'păstrarea sesizărilor nu răspunde acum; scrie la contact@izz.ro' }, 503);
    }
    return json({ ok: true }, 201);
  }

  if (url.pathname === '/ranit/lista') {
    if (request.method !== 'GET') return json({ eroare: 'metoda neacceptată' }, 405);
    const primit = (request.headers.get('authorization') || '').replace(/^Bearer\s+/i, '');
    if (!tokenCorect(primit, env.PUSH_ADMIN_TOKEN)) return json({ eroare: 'lipsa autorizare' }, 401);
    if (!kv) return json({ eroare: 'sesizările nu sunt configurate pe acest deployment' }, 503);
    const cerut = Number(url.searchParams.get('limita'));
    // Plafon 40, nu 50: pe Workers Free o invocare are 50 de subcereri, iar listarea e una din ele.
    const limita = Number.isInteger(cerut) && cerut >= 1 && cerut <= 40 ? cerut : 20;
    const cursor = url.searchParams.get('cursor') || undefined;
    try {
      const pagina = await kv.list({ prefix: PREFIX_INREGISTRARE, limit: limita, cursor });
      const rapoarte = (await Promise.all(pagina.keys.map((k) => kv.get(k.name, 'json'))))
        .filter(Boolean);
      return json({ rapoarte, cursor_urmator: pagina.list_complete ? null : pagina.cursor });
    } catch {
      return json({ eroare: 'păstrarea sesizărilor nu răspunde acum' }, 503);
    }
  }

  return json({ eroare: 'rută necunoscută' }, 404);
}

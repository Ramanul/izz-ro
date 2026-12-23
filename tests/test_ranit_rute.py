"""Ruta „M-a rănit” (`infra/ranit.js`), rulată în Node cu KV și `fetch` SIMULATE.

Ce apără (fiecare punct e un mod de a greși care nu se vede în browser):
  · validarea adresei: doar https://izz.ro/..., fără utilizator, fără port, fără subdomeniu
    păcălitor (izz.ro.evil.com);
  · Turnstile cu eșec închis: success=false, hostname greșit, action greșit, HTTP 500, corp
    ne-JSON și cădere de rețea => 403, niciodată 201, și 0 scrieri în KV;
  · plafonul zilnic (60) și bugetul de scrieri KV: 2 scrieri pe sesizare;
  · corp maximal valid în română cu diacritice (2000 caractere) + URL 300 + contact 200 +
    token 2048 trece (201); corp peste 8192 octeți UTF-8 => 413;
  · content-type non-JSON => 415 JSON (sau 303 spre #ranit-fara-js din navigare HTML);
  · orice altă rută `/ranit/*` => 404 JSON direct din Worker fără apel la oglindă;
  · KV care cade la `put` => 503 curat, nu 500;
  · lista: fără token 401, cu token greșit 401, paginare, `no-store`, `nosniff`.

Rulare: `python -m pytest tests/test_ranit_rute.py -q -p no:randomly`
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tests.test_push_rute import _ruleaza  # copiaza infra/ ca ESM si ruleaza scriptul in Node

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node lipseste")

ROOT = Path(__file__).resolve().parents[1]

PRELUDIU_RANIT = r"""
import * as ranit from './infra/ranit.mjs';
import * as worker from './infra/worker.mjs';

class KV {
  constructor() { this.date = new Map(); this.scrieri = 0; this.pica_la_put = false; }
  async get(cheie, tip) {
    const v = this.date.get(cheie);
    if (v === undefined) return null;
    return tip === 'json' ? JSON.parse(v) : v;
  }
  async put(cheie, valoare, opt) {
    if (this.pica_la_put) throw new Error('KV put limit exceeded');
    this.scrieri++; this.date.set(cheie, valoare); this.ultima_opt = opt;
  }
  async list({ prefix = '', cursor, limit = 1000 } = {}) {
    const toate = [...this.date.keys()].filter((k) => k.startsWith(prefix)).sort();
    const start = cursor ? Number(cursor) : 0;
    const bucata = toate.slice(start, start + limit);
    const urmator = start + bucata.length;
    return { keys: bucata.map((name) => ({ name })), list_complete: urmator >= toate.length, cursor: String(urmator) };
  }
}

const valid = { success: true, hostname: 'izz.ro', action: 'ranit' };
function stubTurnstile(raspuns, { status = 200, text = null, arunca = false } = {}) {
  const apeluri = [];
  const f = async (url, opt) => {
    apeluri.push({ url, corp: String(opt.body) });
    if (arunca) throw new Error('retea');
    return new Response(text !== null ? text : JSON.stringify(raspuns), { status });
  };
  f.apeluri = apeluri;
  return f;
}
const URL_BUN = 'https://izz.ro/politica/un-articol/';
function cerere(corp, extra = {}) {
  return new Request('https://izz.ro/ranit/trimite', {
    method: 'POST', headers: { 'content-type': 'application/json', ...(extra.antete || {}) },
    body: typeof corp === 'string' ? corp : JSON.stringify(corp),
  });
}
function corpBun(extra = {}) { return { token: 'tok', url: URL_BUN, ce: 'Articolul publică numele meu complet.', ...extra }; }
async function trimite(env, corp, f, extra) {
  const r = await ranit.raspunsRanit(cerere(corp, extra), env, new URL('https://izz.ro/ranit/trimite'), f);
  return { status: r.status, corp: await r.json(), antete: Object.fromEntries(r.headers) };
}
"""


def _ruleaza_ranit(script: str) -> dict:
    return _ruleaza(PRELUDIU_RANIT + script)


def test_sesizare_buna_scrie_doua_chei_cu_ttl_si_nu_pastreaza_ip():
    out = _ruleaza_ranit(r"""
const kv = new KV(); const env = { HARM_REPORTS: kv, TURNSTILE_SECRET: 's' };
const f = stubTurnstile(valid);
const r = await trimite(env, corpBun({ contact: 'a@b.ro' }), f, { antete: { 'cf-connecting-ip': '203.0.113.7' } });
const chei = [...kv.date.keys()];
const inreg = JSON.parse(kv.date.get(chei.find((k) => k.startsWith('rep:'))));
console.log(JSON.stringify({ status: r.status, scrieri: kv.scrieri, chei: chei.map((k) => k.split(':')[0]),
  ip_in_kv: JSON.stringify([...kv.date.values()]).includes('203.0.113.7'),
  ttl: kv.ultima_opt.expirationTtl, inreg, corp_siteverify: f.apeluri[0].corp,
  nostore: r.antete['cache-control'], nosniff: r.antete['x-content-type-options'] }));
""")
    assert out["status"] == 201
    assert out["scrieri"] == 2 and sorted(out["chei"]) == ["rata", "rep"]
    assert out["ip_in_kv"] is False
    assert out["ttl"] == 90 * 24 * 3600
    assert out["inreg"]["url"] == "https://izz.ro/politica/un-articol/" and out["inreg"]["contact"] == "a@b.ro"
    assert "remoteip=203.0.113.7" in out["corp_siteverify"] and "secret=s" in out["corp_siteverify"]
    assert out["nostore"] == "no-store"
    assert out["nosniff"] == "nosniff"


@pytest.mark.parametrize("url_rau", [
    "http://izz.ro/a", "https://izz.ro.evil.com/a", "https://izz.ro:8443/a", "https://user@izz.ro/a",
    "https://www.izz.ro/a", "https://exemplu.ro/a", "javascript:alert(1)", "nu-e-url", "", 5,
])
def test_adresa_in_afara_izz_ro_e_respinsa_inainte_de_turnstile(url_rau):
    out = _ruleaza_ranit(f"""
const kv = new KV(); const f = stubTurnstile(valid);
const r = await trimite({{ HARM_REPORTS: kv, TURNSTILE_SECRET: 's' }}, corpBun({{ url: {json.dumps(url_rau)} }}), f);
console.log(JSON.stringify({{ status: r.status, apeluri: f.apeluri.length, scrieri: kv.scrieri }}));
""")
    assert out == {"status": 400, "apeluri": 0, "scrieri": 0}


@pytest.mark.parametrize("nume,setare", [
    ("success_false", "stubTurnstile({ success: false })"),
    ("hostname_gresit", "stubTurnstile({ success: true, hostname: 'evil.example', action: 'ranit' })"),
    ("fara_hostname", "stubTurnstile({ success: true, action: 'ranit' })"),
    ("action_gresit", "stubTurnstile({ success: true, hostname: 'izz.ro', action: 'altceva' })"),
    ("fara_action", "stubTurnstile({ success: true, hostname: 'izz.ro' })"),
    ("http_500", "stubTurnstile({}, { status: 500 })"),
    ("corp_ne_json", "stubTurnstile(null, { text: '<html>' })"),
    ("retea_cazuta", "stubTurnstile(null, { arunca: true })"),
])
def test_turnstile_esueaza_inchis(nume, setare):
    out = _ruleaza_ranit(f"""
const kv = new KV(); const f = {setare};
const r = await trimite({{ HARM_REPORTS: kv, TURNSTILE_SECRET: 's' }}, corpBun(), f);
console.log(JSON.stringify({{ status: r.status, scrieri: kv.scrieri }}));
""")
    assert out == {"status": 403, "scrieri": 0}, nume


def test_plafonul_zilnic_opreste_la_60_si_costa_120_de_scrieri():
    out = _ruleaza_ranit(r"""
const kv = new KV(); const env = { HARM_REPORTS: kv, TURNSTILE_SECRET: 's' }; const f = stubTurnstile(valid);
const coduri = [];
for (let i = 0; i < 62; i++) coduri.push((await trimite(env, corpBun(), f)).status);
console.log(JSON.stringify({ ok: coduri.filter((c) => c === 201).length, refuzate: coduri.filter((c) => c === 429).length,
  scrieri: kv.scrieri, siteverify: f.apeluri.length }));
""")
    assert out == {"ok": 60, "refuzate": 2, "scrieri": 120, "siteverify": 60}


def test_kv_care_cade_la_put_da_503_nu_500():
    out = _ruleaza_ranit(r"""
const kv = new KV(); kv.pica_la_put = true;
const r = await trimite({ HARM_REPORTS: kv, TURNSTILE_SECRET: 's' }, corpBun(), stubTurnstile(valid));
console.log(JSON.stringify({ status: r.status }));
""")
    assert out == {"status": 503}


def test_fara_kv_sau_fara_secret_da_503_si_corp_prea_mare_413():
    out = _ruleaza_ranit(r"""
const f = stubTurnstile(valid);
const a = await trimite({ TURNSTILE_SECRET: 's' }, corpBun(), f);
const b = await trimite({ HARM_REPORTS: new KV() }, corpBun(), f);
const c = await trimite({ HARM_REPORTS: new KV(), TURNSTILE_SECRET: 's' }, corpBun({ ce: 'x'.repeat(9000) }), f);
const d = await trimite({ HARM_REPORTS: new KV(), TURNSTILE_SECRET: 's' }, '{nu e json', f);
console.log(JSON.stringify({ a: a.status, b: b.status, c: c.status, d: d.status, apeluri: f.apeluri.length }));
""")
    assert out == {"a": 503, "b": 503, "c": 413, "d": 400, "apeluri": 0}


def test_text_cu_diacritice_la_limita_trece_si_peste_limita_nu():
    out = _ruleaza_ranit(r"""
const env = { HARM_REPORTS: new KV(), TURNSTILE_SECRET: 's' }; const f = stubTurnstile(valid);
const urlMax = 'https://izz.ro/' + 'a'.repeat(285);
const la = await trimite(env, corpBun({
  url: '  ' + urlMax + '  ',
  ce: 'ăîșțâ'.repeat(400),
  contact: 'ă'.repeat(200),
  token: 't'.repeat(2048),
}), f);
const peste = await trimite(env, corpBun({ ce: 'ăîșțâ'.repeat(400) + 'x' }), f);
const scurt = await trimite(env, corpBun({ ce: 'scurt' }), f);
const octetiMult = await trimite(env, corpBun({ ce: 'ă'.repeat(4500) }), f);
console.log(JSON.stringify({ la: la.status, peste: peste.status, scurt: scurt.status, octetiMult: octetiMult.status }));
""")
    assert out == {"la": 201, "peste": 400, "scurt": 400, "octetiMult": 413}


def test_content_type_non_json_si_fallback_fara_js():
    out = _ruleaza_ranit(r"""
const env = { HARM_REPORTS: new KV(), TURNSTILE_SECRET: 's' }; const f = stubTurnstile(valid);
const reqApi = new Request('https://izz.ro/ranit/trimite', {
  method: 'POST', headers: { 'content-type': 'multipart/form-data; boundary=x' }, body: 'x',
});
const rApi = await ranit.raspunsRanit(reqApi, env, new URL('https://izz.ro/ranit/trimite'), f);
const reqHtml = new Request('https://izz.ro/ranit/trimite', {
  method: 'POST',
  headers: { 'content-type': 'application/x-www-form-urlencoded', 'accept': 'text/html' },
  body: 'url=https%3A%2F%2Fizz.ro%2F&ce=test',
});
const rHtml = await ranit.raspunsRanit(reqHtml, env, new URL('https://izz.ro/ranit/trimite'), f);
console.log(JSON.stringify({
  api: rApi.status,
  htmlStatus: rHtml.status,
  location: rHtml.headers.get('location'),
  apeluri: f.apeluri.length,
}));
""")
    assert out == {
        "api": 415,
        "htmlStatus": 303,
        "location": "https://izz.ro/legal/ranit/#ranit-fara-js",
        "apeluri": 0,
    }


def test_lista_cere_token_si_pagineaza_fara_sa_depaseasca_40():
    out = _ruleaza_ranit(r"""
const kv = new KV(); const env = { HARM_REPORTS: kv, TURNSTILE_SECRET: 's', PUSH_ADMIN_TOKEN: 'secret-admin' };
for (let i = 0; i < 45; i++) kv.date.set('rep:2026-12-06T00:00:' + String(i).padStart(2, '0') + ':aa', JSON.stringify({ n: i }));
const aut = { authorization: 'Bearer secret-admin' };
const cere = (antet, q = '') => worker.default.fetch(new Request('https://izz.ro/ranit/lista' + q, { headers: antet }), env, {});
const fara = await cere({}); const gresit = await cere({ authorization: 'Bearer altceva' });
const bun = await cere(aut, '?limita=999');
const corp = await bun.json();
const p1 = await (await cere(aut, '?limita=40')).json();
const p2 = await (await cere(aut, '?limita=40&cursor=' + p1.cursor_urmator)).json();
console.log(JSON.stringify({ fara: fara.status, gresit: gresit.status, bun: bun.status,
  nostore: bun.headers.get('cache-control'), nosniff: bun.headers.get('x-content-type-options'),
  pe_pagina: corp.rapoarte.length, p1: p1.rapoarte.length, p2: p2.rapoarte.length, ultima_null: p2.cursor_urmator }));
""")
    assert out == {"fara": 401, "gresit": 401, "bun": 200, "nostore": "no-store", "nosniff": "nosniff",
                   "pe_pagina": 20, "p1": 40, "p2": 5, "ultima_null": None}


def test_worker_ruteaza_ranit_fara_oglinda_si_lasa_push_neatins():
    out = _ruleaza_ranit(r"""
let assetsCalls = 0;
const env = { HARM_REPORTS: new KV(), TURNSTILE_SECRET: 's', ASSETS: { fetch: async () => { assetsCalls++; return new Response('nope', { status: 404 }); } } };
const get = await worker.default.fetch(new Request('https://izz.ro/ranit/trimite'), env, {});
const necunoscut = await worker.default.fetch(new Request('https://izz.ro/ranit/altceva'), env, {});
const slash = await worker.default.fetch(new Request('https://izz.ro/ranit/trimite/'), env, {});
const push = await worker.default.fetch(new Request('https://izz.ro/push/cheie'), { VAPID_PUBLIC_KEY: 'abc' }, {});
console.log(JSON.stringify({ get: get.status, necunoscut: necunoscut.status, slash: slash.status, push: push.status, assetsCalls }));
""")
    assert out == {"get": 405, "necunoscut": 404, "slash": 404, "push": 200, "assetsCalls": 0}


def test_csp_turnstile_doar_pe_pagina_ranit_si_asset_versionat(tmp_path, monkeypatch):
    import re

    from generator import render

    monkeypatch.setattr(render, "OUT_DIR", str(tmp_path))
    render._ASSET_VER = None
    render._write_headers()
    hdr = (tmp_path / "_headers").read_text(encoding="utf-8")
    csp_site = re.search(r"Content-Security-Policy: (.+)", hdr).group(1)
    assert "challenges.cloudflare.com" not in csp_site
    bloc = hdr.split("/legal/ranit/*", 1)[1]
    assert "! Content-Security-Policy" in bloc
    csp_ranit = re.search(r"  Content-Security-Policy: (.+)", bloc).group(1)
    for directiva in ("script-src", "connect-src", "frame-src"):
        val = csp_ranit.split(f"{directiva} ", 1)[1].split(";", 1)[0]
        assert "https://challenges.cloudflare.com" in val, directiva
    assert "'unsafe-inline'" not in csp_ranit.split("script-src", 1)[1].split(";", 1)[0]

    render._render_md_dir(render._env(), str(ROOT / "content" / "legal"), "/legal")
    html = (tmp_path / "legal" / "ranit" / "index.html").read_text(encoding="utf-8")
    assert 'method="post"' in html and 'action="/ranit/trimite"' in html
    assert 'data-action="ranit"' in html
    assert 'style="width:100%"' not in html
    assert re.search(r'/static/ranit\.js\?v=[0-9a-f]{8}', html)
    assert "https://challenges.cloudflare.com/turnstile/v0/api.js" in html

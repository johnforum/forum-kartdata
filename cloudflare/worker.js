// faltstod-nmd: NMD-filerna (Naturvårdsverket, CC0) som statiska bitar hos Cloudflare.
// Nås bara från appens Worker (faltstod) via en service binding, aldrig direkt från internet (workers_dev: false).
// Varje COG ligger som bitar om 2 MiB: bitar/<fil>/<n>, som nås på /<fil>/<n> (mappen bitar är roten för de statiska filerna). Cloudflares statiska filer svarar inte på Range,
// så den här Workern hämtar de bitar som behövs och klipper ut de begärda byten (206 Partial Content).
const BIT = 2 * 1024 * 1024;
let storlekar = null; // { fil: byte }

async function storlek(env, fil) {
  if (!storlekar) {
    const r = await env.ASSETS.fetch('https://nmd/storlek.json');
    if (!r.ok) throw new Error('storlek.json saknas (' + r.status + ')');
    storlekar = await r.json();
  }
  return storlekar[fil];
}

async function bit(env, fil, n) {
  const r = await env.ASSETS.fetch('https://nmd/' + fil + '/' + n);
  if (!r.ok) throw new Error('bit ' + fil + '/' + n + ' saknas (' + r.status + ')');
  return new Uint8Array(await r.arrayBuffer());
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const fil = url.pathname.replace(/^\/+/, '');
    if (!/^(nmd_[a-z]+(_\d)?\.tif|nmd(_bas)?\.json)$/.test(fil)) return new Response('Otillåten fil', { status: 400 });
    if (request.method !== 'GET' && request.method !== 'HEAD') return new Response('Bara GET', { status: 405 });
    try {
      if (fil.endsWith('.json')) {
        const r = await env.ASSETS.fetch('https://nmd/' + fil);
        if (!r.ok) return new Response('Saknas', { status: 404 });
        return new Response(request.method === 'HEAD' ? null : r.body, { headers: { 'content-type': 'application/json; charset=utf-8' } });
      }
      const tot = await storlek(env, fil);
      if (!tot) return new Response('Saknas', { status: 404 });
      const rh = request.headers.get('Range');
      let a = 0, b = tot - 1, delvis = false;
      if (rh) {
        const m = /^bytes=(\d*)-(\d*)$/.exec(rh.trim());
        if (!m || (m[1] === '' && m[2] === '')) return new Response('Ogiltig Range', { status: 416, headers: { 'content-range': 'bytes */' + tot } });
        if (m[1] === '') { a = Math.max(0, tot - Number(m[2])); }
        else { a = Number(m[1]); if (m[2] !== '') b = Math.min(tot - 1, Number(m[2])); }
        if (a > b || a >= tot) return new Response('Utanför filen', { status: 416, headers: { 'content-range': 'bytes */' + tot } });
        delvis = true;
      }
      // Skydd: hela filer (upp till 1,8 GB) lämnas inte ut, bara delar om högst 32 MiB.
      if (b - a + 1 > 32 * 1024 * 1024) return new Response('Begär en del av filen (Range, högst 32 MiB)', { status: 416, headers: { 'content-range': 'bytes */' + tot } });
      const h = { 'content-type': 'image/tiff', 'accept-ranges': 'bytes', 'content-length': String(b - a + 1) };
      if (delvis) h['content-range'] = 'bytes ' + a + '-' + b + '/' + tot;
      if (request.method === 'HEAD') return new Response(null, { status: delvis ? 206 : 200, headers: h });
      const ut = new Uint8Array(b - a + 1);
      const n0 = Math.floor(a / BIT), n1 = Math.floor(b / BIT);
      const bitar = await Promise.all(Array.from({ length: n1 - n0 + 1 }, (_, i) => bit(env, fil, n0 + i)));
      for (let i = 0; i < bitar.length; i++) {
        const start = (n0 + i) * BIT, d = bitar[i];
        const fr = Math.max(a, start) - start, till = Math.min(b + 1, start + d.length) - start;
        ut.set(d.subarray(fr, till), start + fr - a);
      }
      return new Response(ut, { status: delvis ? 206 : 200, headers: h });
    } catch (e) {
      return new Response('NMD-bitarna kunde inte läsas: ' + (e && e.message || e), { status: 502 });
    }
  }
};

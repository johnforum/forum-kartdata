"""Gör om skikt i NMD2023:s zip-filer (Naturvårdsverket) till COG-filer under 1,9 GB var och laddar upp dem till en release.
Zip-filerna är 2–10 GB. För att inte fylla GitHubs disk hämtas bara en post i taget ur zipen (HTTP Range) och packas upp
direkt till disk; varje färdig fil laddas upp och tas bort innan nästa skikt.
Anrop: nmd_cog.py <zip-url> <manifest.json> <tagg> nyckel=filnamn_i_zip [...]"""
import json, math, os, struct, subprocess, sys, urllib.request, zlib
from osgeo import gdal

URL, MANIFEST, TAGG = sys.argv[1], sys.argv[2], sys.argv[3]
POSTER = dict(x.split('=', 1) for x in sys.argv[4:])
TMP = '/mnt/nmd' if os.access('/mnt', os.W_OK) or os.path.isdir('/mnt/nmd') else '/tmp/nmd'
os.makedirs(TMP, exist_ok=True)
MAX = 1_900_000_000
CO = ['-of', 'COG', '-co', 'COMPRESS=DEFLATE', '-co', 'PREDICTOR=2', '-co', 'LEVEL=9',
      '-co', 'BLOCKSIZE=256', '-co', 'OVERVIEWS=NONE', '-co', 'BIGTIFF=YES', '-co', 'NUM_THREADS=ALL_CPUS']

def hamta(a, b):
    req = urllib.request.Request(URL, headers={'Range': f'bytes={a}-{b}'})
    return urllib.request.urlopen(req, timeout=120).read()

def katalog():
    storlek = int(urllib.request.urlopen(urllib.request.Request(URL, method='HEAD'), timeout=60).headers['Content-Length'])
    svans = hamta(storlek - 70000, storlek - 1)
    i = svans.rfind(b'PK\x06\x06')
    if i >= 0:
        cd_n, cd_s, cd_o = struct.unpack('<QQQ', svans[i + 32:i + 56])
    else:
        i = svans.rfind(b'PK\x05\x06')
        cd_n, cd_s, cd_o = struct.unpack('<HII', svans[i + 10:i + 20])
    cd = hamta(cd_o, cd_o + cd_s - 1)
    poster, k = {}, 0
    while k < len(cd) and cd[k:k + 4] == b'PK\x01\x02':
        meth = struct.unpack('<H', cd[k + 10:k + 12])[0]
        cs, us = struct.unpack('<II', cd[k + 20:k + 28])
        nl, el, kl = struct.unpack('<HHH', cd[k + 28:k + 34])
        off = struct.unpack('<I', cd[k + 42:k + 46])[0]
        namn = cd[k + 46:k + 46 + nl].decode('cp437')
        ex = cd[k + 46 + nl:k + 46 + nl + el]
        j = 0
        while j < len(ex):  # zip64-fält
            hid, hs = struct.unpack('<HH', ex[j:j + 4])
            if hid == 1:
                v, p = [], j + 4
                while p < j + 4 + hs:
                    v.append(struct.unpack('<Q', ex[p:p + 8])[0]); p += 8
                if us == 0xFFFFFFFF: us = v.pop(0)
                if cs == 0xFFFFFFFF: cs = v.pop(0)
                if off == 0xFFFFFFFF: off = v.pop(0)
            j += 4 + hs
        poster[namn] = (meth, cs, us, off)
        k += 46 + nl + el + kl
    return poster

def packa_upp(post, ut):
    meth, cs, us, off = post
    lh = hamta(off, off + 29)
    nl, el = struct.unpack('<HH', lh[26:30])
    start = off + 30 + nl + el
    d = zlib.decompressobj(-15) if meth == 8 else None
    with subprocess.Popen(['curl', '-sSfL', '--retry', '5', '-r', f'{start}-{start + cs - 1}', URL], stdout=subprocess.PIPE) as p, open(ut, 'wb') as f:
        while True:
            bit = p.stdout.read(8 << 20)
            if not bit: break
            f.write(d.decompress(bit) if d else bit)
        if d: f.write(d.flush())
    if p.returncode: raise SystemExit(f'curl misslyckades ({p.returncode})')
    if os.path.getsize(ut) != us: raise SystemExit(f'fel storlek {os.path.getsize(ut)} != {us}')

def ladda_upp(fil):
    subprocess.check_call(['gh', 'release', 'upload', TAGG, fil, '--clobber'])

poster = katalog()
man = {'kalla': 'NMD2023, Naturvårdsverket (CC0)', 'zip': URL, 'arter': {}}
for nyckel, namn in POSTER.items():
    src = os.path.join(TMP, nyckel + '_src.tif')
    print('==', nyckel, namn, poster[namn], flush=True)
    packa_upp(poster[namn], src)
    ds = gdal.Open(src)
    W, H, gt, b = ds.RasterXSize, ds.RasterYSize, ds.GetGeoTransform(), ds.GetRasterBand(1)
    print(W, H, gt, gdal.GetDataTypeName(b.DataType), 'nodata', b.GetNoDataValue(), flush=True)
    delar = 1
    while True:
        bitar, ok = [], True
        h = math.ceil(H / delar)
        for i in range(delar):
            y0, hh = i * h, min(h, H - i * h)
            fil = f'nmd_{nyckel}.tif' if delar == 1 else f'nmd_{nyckel}_{i + 1}.tif'
            ut = os.path.join(TMP, fil)
            subprocess.check_call(['gdal_translate', '-q', *CO, '-srcwin', '0', str(y0), str(W), str(hh), src, ut])
            s = os.path.getsize(ut)
            print(' ', fil, s, flush=True)
            bitar.append({'fil': fil, 'ymax': gt[3] + gt[5] * y0, 'ymin': gt[3] + gt[5] * (y0 + hh), 'storlek': s, 'ut': ut})
            if s > MAX:
                ok = False
                break
        if ok: break
        for x in bitar: os.remove(x['ut'])
        delar += 1
    for x in bitar:
        ladda_upp(x.pop('ut') if False else x['ut']); os.remove(x['ut']); del x['ut']
    klasser = {}
    rat = b.GetDefaultRAT()
    if rat:
        cols = [rat.GetNameOfCol(c) for c in range(rat.GetColumnCount())]
        for i in range(rat.GetRowCount()):
            klasser[i] = {cols[c]: rat.GetValueAsString(i, c) for c in range(len(cols))}
    man['arter'][nyckel] = {'nodata': b.GetNoDataValue(), 'bitar': bitar, 'klasser': klasser}
    ds = None
    os.remove(src)
mf = os.path.join(TMP, MANIFEST)
json.dump(man, open(mf, 'w'), ensure_ascii=False, indent=1)
ladda_upp(mf)
print(json.dumps(man, ensure_ascii=False)[:3000])

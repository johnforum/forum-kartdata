"""Gör om NMD2023:s trädslagsskikt (zip) till COG-filer under 1,9 GB var.
Varje trädslag delas vid behov i norr-söder-bitar. nmd.json beskriver bitarna."""
import json, math, os, subprocess, sys
from osgeo import gdal

# Anrop: nmd_cog.py <zip> <utmapp> [manifest.json nyckel=filnamn_i_zip ...]. Utan nycklar: trädslagsskikten.
ZIP, UT = sys.argv[1], sys.argv[2]
os.makedirs(UT, exist_ok=True)
MANIFEST = sys.argv[3] if len(sys.argv) > 3 else 'nmd.json'
EGNA = dict(x.split('=', 1) for x in sys.argv[4:])
ARTER = list(EGNA) or ['tall', 'gran', 'contorta', 'lark', 'trivial', 'ekovradel', 'bok']
MAX = 1_900_000_000
CO = ['-of', 'COG', '-co', 'COMPRESS=DEFLATE', '-co', 'PREDICTOR=2', '-co', 'LEVEL=9',
      '-co', 'BLOCKSIZE=256', '-co', 'OVERVIEWS=NONE', '-co', 'BIGTIFF=YES', '-co', 'NUM_THREADS=ALL_CPUS']
namn = EGNA or {a: n for n in subprocess.check_output(['unzip', '-Z1', ZIP], text=True).split('\n')
        for a in ARTER if n.lower() == f'nmd2023_tradslag_{a}_v1_2.tif'}
man = {'kalla': 'NMD2023, Naturvårdsverket (CC0)', 'arter': {}}
for a in ARTER:
    src = os.path.join(os.path.dirname(ZIP), f'{a}_src.tif')
    print('==', a, namn[a], flush=True)
    with open(src, 'wb') as f:
        subprocess.check_call(['unzip', '-p', ZIP, namn[a]], stdout=f)
    ds = gdal.Open(src)
    W, H = ds.RasterXSize, ds.RasterYSize
    gt = ds.GetGeoTransform()
    b = ds.GetRasterBand(1)
    print(W, H, gt, gdal.GetDataTypeName(b.DataType), 'nodata', b.GetNoDataValue(), flush=True)
    delar = 1
    while True:
        bitar, ok = [], True
        h = math.ceil(H / delar)
        for i in range(delar):
            y0 = i * h
            hh = min(h, H - y0)
            fil = f'nmd_{a}.tif' if delar == 1 else f'nmd_{a}_{i + 1}.tif'
            ut = os.path.join(UT, fil)
            subprocess.check_call(['gdal_translate', '-q', *CO, '-srcwin', '0', str(y0), str(W), str(hh), src, ut])
            s = os.path.getsize(ut)
            print(' ', fil, s, flush=True)
            bitar.append({'fil': fil, 'ymax': gt[3] + gt[5] * y0, 'ymin': gt[3] + gt[5] * (y0 + hh), 'storlek': s})
            if s > MAX:
                ok = False
                break
        if ok:
            break
        for f in os.listdir(UT):
            if f.startswith(f'nmd_{a}'):
                os.remove(os.path.join(UT, f))
        delar += 1
    rat = b.GetDefaultRAT()
    klasser = {}
    if rat:
        cols = [rat.GetNameOfCol(c) for c in range(rat.GetColumnCount())]
        for i in range(rat.GetRowCount()):
            rad = {cols[c]: rat.GetValueAsString(i, c) for c in range(len(cols))}
            klasser[i] = rad
    man['arter'][a] = {'nodata': b.GetNoDataValue(), 'bitar': bitar, 'klasser': klasser}
    ds = None
    os.remove(src)
json.dump(man, open(os.path.join(UT, MANIFEST), 'w'), ensure_ascii=False, indent=1)
print(json.dumps(man, ensure_ascii=False, indent=1))

"""CHIRPS v2.0 ward-mean extraction (CHC/UCSB, public, no auth). Usage: 02_chirps.py <outdir> <kind> <start> <end>
kind: daily (africa final, falls back to global prelim) | monthly (africa)"""
import sys,os,gzip,io,datetime as dt,requests,numpy as np,pandas as pd,geopandas as gpd,rasterio
from rasterio.mask import mask
from concurrent.futures import ThreadPoolExecutor
out,kind,s,e=sys.argv[1:5]
w=gpd.read_file(f'{out}/wards.geojson')
B='https://data.chc.ucsb.edu/products/CHIRPS-2.0/'
def urls(d):
  if kind=='monthly': return [(f'{d:%Y-%m}','final',B+f'africa_monthly/tifs/chirps-v2.0.{d:%Y.%m}.tif.gz')]
  return [(f'{d:%Y-%m-%d}','final',B+f'africa_daily/tifs/p05/{d:%Y}/chirps-v2.0.{d:%Y.%m.%d}.tif.gz'),
          (f'{d:%Y-%m-%d}','prelim',B+f'prelim/global_daily/tifs/p05/{d:%Y}/chirps-v2.0.{d:%Y.%m.%d}.tif.gz')]
def one(d):
  for key,status,u in urls(d):
    for t in range(3):
      try:
        r=requests.get(u,timeout=120)
        if r.status_code==404: break
        r.raise_for_status()
        with rasterio.MemoryFile(gzip.decompress(r.content)) as mf0, mf0.open() as s0:
          prof=s0.profile.copy();arr=s0.read()
          if s0.transform.is_identity:  # global prelim tifs ship without geotransform
            from rasterio.transform import from_origin
            prof.update(transform=from_origin(-180,50,0.05,0.05),crs='EPSG:4326')
          mf=rasterio.MemoryFile();src=mf.open(**prof);src.write(arr)
        if True:
          rows=[]
          for _,x in w.iterrows():
            a,_=mask(src,[x.geometry],crop=True,all_touched=True,nodata=-9999,filled=True)
            v=a[0].astype(float);v=v[v>=0]
            rows.append((x.ward_id,key,round(float(v.mean()),2) if v.size else None,status))
          return rows
      except Exception as ex: err=ex
  print('MISSING',d,flush=True);return []
s=dt.date.fromisoformat(s);e=dt.date.fromisoformat(e)
if kind=='monthly':
  ds=pd.date_range(s,e,freq='MS').date
else: ds=pd.date_range(s,e).date
with ThreadPoolExecutor(8) as ex: res=[r for rr in ex.map(one,ds) for r in rr]
col='month' if kind=='monthly' else 'feature_date'
df=pd.DataFrame(res,columns=['ward_id',col,'rain_mm','chirps_status']).sort_values(['ward_id',col])
fn=f'{out}/raw_chirps_{kind}_{s}_{e}.csv';df.to_csv(fn,index=False);print(fn,len(df))

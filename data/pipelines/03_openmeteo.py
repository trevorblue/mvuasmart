"""Open-Meteo (CC-BY 4.0, no key): ERA5-Land daily, GFS/ECMWF forecasts, GloFAS. Usage: 03_openmeteo.py <outdir> <start> <end> [forecast]"""
import sys,time,requests,pandas as pd
out,s,e=sys.argv[1:4];fc=len(sys.argv)>4
w=pd.read_csv(f'{out}/wards.csv')
def get(url,params,chunk=10):
  frames=[]
  for i in range(0,len(w),chunk):
    sub=w.iloc[i:i+chunk];p=dict(params,latitude=','.join(map(str,sub.centroid_lat)),longitude=','.join(map(str,sub.centroid_lon)))
    for t in range(5):
      r=requests.get(url,params=p,timeout=180)
      if r.status_code==429: time.sleep(65);continue
      r.raise_for_status();break
    js=r.json();js=js if isinstance(js,list) else [js]
    for wid,j in zip(sub.ward_id,js):
      d=pd.DataFrame(j['daily']);d.insert(0,'ward_id',wid);frames.append(d)
    time.sleep(2)
  return pd.concat(frames)
# ERA5-Land (soil, temp, humidity) + ERA5 precip
land=get('https://archive-api.open-meteo.com/v1/archive',dict(start_date=s,end_date=e,models='era5_land',timezone='Africa/Nairobi',
  daily='soil_moisture_0_to_7cm_mean,soil_moisture_28_to_100cm_mean,temperature_2m_mean,temperature_2m_max,relative_humidity_2m_mean'))
pr=get('https://archive-api.open-meteo.com/v1/archive',dict(start_date=s,end_date=e,models='era5',timezone='Africa/Nairobi',daily='precipitation_sum'))
m=land.merge(pr,on=['ward_id','time']).rename(columns={'time':'feature_date','soil_moisture_0_to_7cm_mean':'soil_moist_top','soil_moisture_28_to_100cm_mean':'soil_moist_root',
  'temperature_2m_mean':'t2m_mean_c','temperature_2m_max':'t2m_max_c','relative_humidity_2m_mean':'rh_mean_pct','precipitation_sum':'era5_rain_mm'})
m.to_csv(f'{out}/era5_land_daily.csv',index=False);print('era5',len(m))
# GloFAS v4 (reanalysis+forecast) at ward centroid grid cell
g=get('https://flood-api.open-meteo.com/v1/flood',dict(start_date=s,end_date=e,daily='river_discharge'),chunk=30).rename(columns={'time':'feature_date','river_discharge':'river_discharge_m3s'})
g.to_csv(f'{out}/glofas_daily.csv',index=False);print('glofas',len(g))
if fc:
  rows=[]
  for model,src in [('gfs_seamless','GFS'),('ecmwf_ifs025','ECMWF')]:
    f=get('https://api.open-meteo.com/v1/forecast',dict(models=model,forecast_days=16,timezone='Africa/Nairobi',daily='precipitation_sum,precipitation_probability_max'))
    issue=pd.Timestamp.now(tz='Africa/Nairobi').date()
    f['source']=src;f['issue_date']=issue;f['available_date']=issue
    f['lead_day']=(pd.to_datetime(f.time).dt.date-issue).apply(lambda x:x.days)+1
    rows.append(f.rename(columns={'precipitation_sum':'rain_mm','time':'valid_date'}))
  ens=get('https://flood-api.open-meteo.com/v1/flood',dict(forecast_days=30,ensemble='true',daily='river_discharge'),chunk=30)
  ens.to_csv(f'{out}/glofas_ensemble_forecast_30d.csv',index=False)
  F=pd.concat(rows);F[['ward_id','source','issue_date','lead_day','available_date','valid_date','rain_mm','precipitation_probability_max']].to_csv(f'{out}/forecasts_16d.csv',index=False);print('fc',len(F))

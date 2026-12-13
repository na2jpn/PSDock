"""Read-only model facts extracted from bundled Hamlib 4.7.2, not hardware certification."""
import json,math
from pathlib import Path
DATA=json.loads(Path(__file__).with_name('radio_caps.json').read_text(encoding='utf-8'))
BANDS={'1.8':1810000,'3.5':3510000,'7':7100000,'10':10120000,'14':14200000,'18':18100000,'21':21200000,'24':24920000,'28':28500000,'50':50100000,'144':145000000,'430':433000000,'1200':1295000000,'2400':2427000000,'5600':5759600000,'10000':10240000000}
AGC_NAMES={0:'OFF',1:'SUPERFAST',2:'FAST',3:'SLOW',4:'USER',5:'MID',6:'AUTO',7:'LONG',8:'SLOPE'}
MODE_NAMES={'CWR':'CW-R','RTTYR':'RTTY-R','PKTUSB':'USB-D','DSTAR':'DV','D-STAR':'DV','USBD1':'USB-D'}

def facts(profile):return DATA.get(profile.get('model',''),{})
def available_bands(profile):
    ranges=facts(profile).get('tx_ranges',[])
    bands={b:hz for b,hz in BANDS.items() if any(lo<=hz<=hi for lo,hi,_ in ranges)}
    # Upstream IC-7100 caps include an impossible 23cm option copied from IC-9100.
    if profile.get('model')=='IC-7100':bands.pop('1200',None)
    if profile.get('model')=='IC-9100' and not profile.get('option_1200',False):bands.pop('1200',None)
    if profile.get('model')=='IC-905' and not profile.get('option_10g',False):bands.pop('10000',None)
    return bands
def available_modes(profile):
    values=[MODE_NAMES.get(x,x) for x in facts(profile).get('modes',[]) if MODE_NAMES.get(x,x) in ('LSB','USB','AM','CW','CW-R','RTTY','RTTY-R','FM','DV','USB-D')]
    model=profile.get('model','')
    # TX-range mode masks are incomplete in several Hamlib descriptions. Common
    # controls are offered only when both the model and the live backend allow them.
    if model and model!='IC-7200' and 'USB' in values:values.append('USB-D')
    if model in ('FT-991','FT-991A'):values.extend(['RTTY','RTTY-R','CW-R'])
    if model.startswith('FTX-1'):values=[v for v in values if v!='DV'] # C4FM is not D-STAR
    return list(dict.fromkeys(values))
def max_power(profile,hz):
    ranges=facts(profile).get('tx_ranges',[])
    # Scale to the band's rated maximum; use no guessed watt conversion for unknown radios.
    watts=max((p for lo,hi,p in ranges if lo<=hz<=hi and p>0),default=0)
    model=profile.get('model')
    if model in ('FT-710','FTDX10','FTDX3000'):watts=min(watts,100)
    if model in ('FT-991','FT-991A') and hz>=144e6:watts=50
    if model=='IC-7100':watts=50 if 144e6<=hz<148e6 else 35 if 430e6<=hz<450e6 else min(watts,100)
    if model=='IC-905':watts=10 if hz<2e9 else 2 if hz<6e9 else .5
    if model=='FTX-1 Field':watts=min(watts,10)
    return watts or None

def choice_options(profile,key,session=None,preview=False):
    f=facts(profile);ham=profile.get('backend')!='civ'
    if key in ('preamp','attenuator'):
        vals=list(f.get(key,[]))
        if session and ham and session.online:
            raw=session.capabilities.get('caps',{}).get(key)
            if raw is not None:vals=[int(x) for x in raw.replace(',',' ').split() if x.isdigit() and int(x)>0]
        if not vals and preview and not f:vals=[1,2] if key=='preamp' else [6,12,18]
        if key=='preamp':return [('OFF',0)]+[(f'P.AMP{i+1}',v if ham else i+1) for i,v in enumerate(vals)]
        return [('OFF',0)]+[(f'{v} dB',v) for v in vals]
    if key=='agc':
        vals=f.get('agc',[])
        if profile.get('model') in ('FT-991','FT-991A'):vals=[v for v in vals if v!=6]
        if not vals and preview and not f:vals=[2,5,3]
        if not ham:
            # CI-V AGC uses 1/2/3 for FAST/MID/SLOW; OFF is not this command.
            return [(AGC_NAMES[v],{2:1,5:2,3:3}[v]) for v in vals if v in (2,5,3)]
        return [(AGC_NAMES.get(v,str(v)),v) for v in vals]
    return []

def interpolate(raw,table):
    if not table or raw is None:return None
    if not math.isfinite(float(raw)):return None
    if raw<=table[0][0]:return table[0][1]
    for (x0,y0),(x1,y1) in zip(table,table[1:]):
        if raw<=x1:return y0+(y1-y0)*(raw-x0)/(x1-x0)
    return table[-1][1]
def meter_values(profile,state,preview=False):
    result={k:state.get(k) for k in ('swr','alc','pwr_w')};result['s_db']=state.get('s_meter')
    if profile.get('backend')=='civ' and not preview:
        f=facts(profile)
        for dest,source,cal in [('s_db','s_meter','str_cal'),('swr','swr_raw','swr_cal'),('alc','alc_raw','alc_cal'),('pwr_w','pwr_raw','power_cal')]:
            result[dest]=interpolate(state.get(source),f.get(cal,[]))
        # IC-9700 power calibration is 100W on 144, 75W on 430, 10W on 1200.
        if profile.get('model') in ('IC-9700','IC-9100') and result['pwr_w'] is not None:
            rated=max_power(profile,state.get('frequency',profile['frequency']))
            if rated:result['pwr_w']*=rated/100
    return result

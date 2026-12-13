"""IC-7300 CI-V codecs. Icom Full Manual §19, firmware 1.40 table.

VFO A/B selection is write-only; read selected/unselected frequency instead.
RIT and delta-TX share one signed offset register. NOTCH is a position, not Hz.
"""
SIMPLE={'split':b'\x0f','tuner':b'\x1c\x01','rit':b'\x21\x01','xit':b'\x21\x02',
        'ip_plus':b'\x1a\x07','tbw':b'\x16\x58','tone':b'\x16\x42'}
READABLE=list(SIMPLE)+['mode','bandwidth','rit_offset','notch','notch_freq','tone_freq','other_frequency']
WRITABLE=set(READABLE)-{'other_frequency'}|{'filter','vfo','vfo_copy','rit_clear','tune'}
TONES=[670,693,719,744,770,797,825,854,885,915,948,974,1000,1035,1072,1109,1148,1188,1230,1273,1318,1365,1413,1462,1514,1567,1598,1622,1655,1679,1713,1738,1773,1799,1835,1862,1899,1928,1966,1995,2035,2065,2107,2181,2257,2291,2336,2418,2503,2541]

def bandwidths(mode):
    if mode=='AM':return list(range(200,10001,200))
    if mode=='FM':return []
    return list(range(50,501,50))+list(range(600,2701 if mode in ('RTTY','RTTY-R') else 3601,100))

def encode(key,value,setting,state):
    from .radio import bcd_encode,bcd_level,MODE_CODES
    if key in SIMPLE:
        if key=='tbw' and setting:value={'wide':0,'mid':1,'narrow':2}[value]
        return SIMPLE[key]+(bytes([int(value)]) if setting else b'')
    if key in ('mode','filter'):
        if not setting:return b'\x26\x00'
        mode=value if key=='mode' else state.get('mode')
        if mode is None:raise ValueError('Read mode before setting filter')
        data=1 if mode=='USB-D' else int(state.get('data_mode',0)) if key=='filter' else 0
        raw=MODE_CODES['USB' if mode=='USB-D' else mode]
        return b'\x26\x00'+bytes([raw,data,int(value if key=='filter' else state.get('filter',1))])
    if key=='bandwidth':
        if not setting:return b'\x1a\x03'
        choices=bandwidths(state.get('mode',''))
        if not choices:raise ValueError('Filter width is fixed in FM')
        index=min(range(len(choices)),key=lambda i:abs(choices[i]-value))
        return b'\x1a\x03'+bcd_encode(index,1)
    if key in ('rit_offset','xit_offset','rit_clear'):
        if key=='rit_clear':value=0
        return b'\x21\x00'+(bcd_encode(abs(int(value)),2)+bytes([int(value<0)]) if setting else b'')
    if key=='notch_freq':return b'\x14\x0d'+(bcd_level(round(max(0,min(100,value))*255/100)) if setting else b'')
    if key=='notch':
        if setting:raise ValueError('Notch selection uses two confirmed function commands')
        return b'\x16\x41'
    if key=='tone_freq':
        if setting:value=min(TONES,key=lambda x:abs(x-value))
        return b'\x1b\x00'+(bcd_encode(value,3)[::-1] if setting else b'')
    if key=='vfo':return b'\x07'+bytes([{'VFOA':0,'VFOB':1}[value]])
    if key=='vfo_copy':return b'\x07\xa0'
    if key=='tune':return b'\x1c\x01\x02'
    if key=='other_frequency':return b'\x25\x01'
    return None

def decode(data,state):
    from .radio import MODES,bcd_decode
    if data[:2]==b'\x26\x00' and len(data)>=5:
        mode=MODES.get(data[2],'UNKNOWN');mode='USB-D' if mode=='USB' and data[3] else mode
        return {'mode':mode,'data_mode':data[3],'filter':data[4]}
    if data[:2]==b'\x25\x01' and len(data)==7:return {'other_frequency':bcd_decode(data[2:])}
    if data[:2]==b'\x21\x00' and len(data)==5:
        value=bcd_decode(data[2:4])*(-1 if data[4] else 1);return {'rit_offset':value,'xit_offset':value}
    if data[:2]==b'\x1a\x03' and len(data)==3:
        index=bcd_decode(data[2:]);choices=bandwidths(state.get('mode',''))
        if index<len(choices):return {'bandwidth':choices[index]}
        return {}
    if data[:2]==b'\x14\x0d' and len(data)==4:return {'notch_freq':round(bcd_decode(data[2:][::-1])*100/255)}
    if data[:2]==b'\x1b\x00' and len(data)==5:return {'tone_freq':bcd_decode(data[2:][::-1])}
    for key,prefix in SIMPLE.items():
        if data.startswith(prefix) and len(data)==len(prefix)+1:
            value=data[-1]
            if key=='tbw':value={0:'wide',1:'mid',2:'narrow'}.get(value)
            elif key in ('split','rit','xit','ip_plus','tone'):value=bool(value)
            return {key:value}
    return None

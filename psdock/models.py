"""Planned targets, not a record of PSDock hardware validation.
Bundled Hamlib IDs live in hamlib_dll.py and are verified against the pinned upstream headers.
"""
CATALOG = {
    'ICOM': ['IC-705','IC-7100','IC-7200','IC-7300','IC-7300MK2','IC-7410','IC-7600','IC-7610','IC-7760','IC-7851','IC-905','IC-9100','IC-9700'],
    'Yaesu': ['FT-710','FT-891','FT-991','FT-991A','FTDX10','FTDX101D','FTDX101MP','FTDX3000','FTX-1 Field','FTX-1 Optima'],
    'Kenwood': ['TS-590SG','TS-890S','TS-990S'],
}

def manufacturer(model):
    return next((brand for brand, names in CATALOG.items() if model in names), '')

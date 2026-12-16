#!/usr/bin/env python3
"""Rough noise sigma per channel at low electronics gain (15 Dec 2026), from baseline_scan.py folders.

    lowgain_fit.py DIR      DIR holds hv0_g1.0, hv0_g1.0_neg, hv0_g0.5, hv0_g0.5_neg

Two points per channel: the highest threshold with > 1 kHz and the next one above it. Assumes a Gaussian centred rate F0 as
in the gain-4.5 fits of 16 Nov. The threshold step (~0.8 mV) is as wide as the noise, so the result is rough; channels that
never reach 1 kHz give nothing.
"""
import json,math,statistics as S,sys,os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(sys.argv[1] if len(sys.argv) > 1 else '.')
import bscan_analyze as B
F0=2.3e6   # zero-crossing rate at the centre, from the 16 Nov gain-4.5 fits
def z(r): return math.sqrt(2*math.log(F0/r)) if r<F0 else 0.
q=lambda v:('med %.2f  p10 %.2f  p90 %.2f'%(S.median(v),sorted(v)[len(v)//10],sorted(v)[len(v)*9//10])) if len(v)>9 else v
for g in ('1.0','0.5'):
    cs={}
    for d in (f'hv0_g{g}',f'hv0_g{g}_neg'):
        if not os.path.isdir(d): continue
        pts=B.load_points(d); print(g,d,len(pts),'points')
        for k,v in B.curves(pts).items(): cs.setdefault(k,[]).extend(v)
    onset=[];sig=[];lim=[];nofire=0
    for k,vs in cs.items():
        m={}
        for dm,r,n,l in vs: a=m.setdefault(round(dm,1),[0,0]); a[0]+=n;a[1]+=l
        c=sorted((dm,n/l,n,l) for dm,(n,l) in m.items())
        hi=[p for p in c if p[1]>1e3]
        if not hi: nofire+=1; continue
        top=hi[-1]; onset.append(top[0]); ab=[p for p in c if p[0]>top[0]+.3]
        if not ab: continue
        d2,r2,n2,l2=ab[0]; r1=min(top[1],2e6)
        if n2>=5: sig.append((d2-top[0])/(z(r2)-z(r1))) if r2<r1 else None
        else: lim.append((d2-top[0])/(z(3/l2)-z(r1)))
    print(g,'channels',len(cs),'never >1kHz',nofire,'| onset mV',q(onset))
    print('  two-point sigma n',len(sig),q(sig)); print('  upper limits n',len(lim),q(lim))

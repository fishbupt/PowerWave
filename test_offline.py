"""Offline independent check using only the standard library."""
import tempfile
from pathlib import Path
import cmath
from power_wave import HERE, CASES, GS, GL, ED, F, validate

def read_pairs(name):
    for line in (HERE/name).read_text().splitlines():
        if line.startswith(('!','#')): continue
        freq,*a=map(float,line.split())
        assert len(a)==8
        yield int(freq),[complex(*a[i:i+2]) for i in range(0,8,2)]

def main():
    d={k:[] for k in ('unity','RESP','ACT','MATC','ACT2')}
    for i,((f,m),(freq,s)) in enumerate(zip(read_pairs('dummy_raw.s2p'),read_pairs('target_corrected.s2p'),strict=True)):
        assert f==freq==F[i] and tuple(s)==CASES[i][1:]
        x,y,z,w=m
        # Recover S from the two independent source states, without using the forward model.
        a,c,b,e=1+GS*(x-ED),GL*y,GS*z,1+GL*w
        det=a*e-b*c
        recovered=[((x-ED)*e-z*c)/det,(y*e-w*c)/det,(a*z-b*(x-ED))/det,(a*w-b*y)/det]
        assert max(abs(p-q) for p,q in zip(s,recovered))<1e-12
        def row(ref,waves,phase):
            return ref+[v*.316*cmath.exp(phase*1j) for v in waves]
        d['unity'].append(row(m,[1,x,0,y],.1))
        d['RESP'].append(row(s,[1,x,0,y],.2))
        d['ACT'].append(row(s,[a,x-ED,c,y],.3))
        d['MATC'].append(row(s,[a,s[0]*a,0,s[1]*a],.4))
        d['ACT2'].append(row(s,[a,x-ED,c,y],.5))
    assert len(d['ACT'])==len(F)
    with tempfile.TemporaryDirectory() as tmp:
        rows=validate(d,Path(tmp))
        assert all(r[2]=='CONSISTENT' for r in rows)
        d['MATC'][7][7]=d['ACT'][7][7]*1.1
        d['unity'][0][5]=0
        rows=validate(d,Path(tmp))
        assert rows[7][2]=='DEVIATION' and rows[0][2]=='CHECK'
        # An independent fixed-generator negative control must reject 7 of the 11 states.
        for i,(_,r,t,u,v) in enumerate(CASES):
            d['MATC'][i]=row([r,t,u,v],[1,r,0,t],.4)
        d['unity'][0][5]=ED*d['unity'][0][4]
        rows=validate(d,Path(tmp))
        assert [i for i,x in enumerate(rows) if x[2]=='DEVIATION']==[1,2,3,7,8,9,10]
    print('Offline checks passed, including negative controls. No simulator used.')
if __name__=='__main__': main()

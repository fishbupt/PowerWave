"""PNA-X Simulator experiment. Offline by default. Python 3.10+."""
import argparse
import csv
from math import log10, isfinite
from pathlib import Path
from datetime import datetime
from uuid import uuid4

HERE = Path(__file__).resolve().parent
GS, GL, ED = .20, .25, .05
# case, S11, S21, S12, S22
CASES = [
    ('control', 0, .5, 0, 0),
    ('in+', .5, .5, 0, 0), ('in-', -.5, .5, 0, 0), ('in_j', .5j, .5, 0, 0),
    ('out+', 0, .5, 0, .4), ('out-', 0, .5, 0, -.4), ('out_j', 0, .5, 0, .4j),
    ('loop+', 0, .5, .5, 0), ('loop-', 0, .5, -.5, 0),
    ('both', .3, .5, 0, -.3), ('complex', .2+.3j, .4-.3j, .3j, -.2+.2j)]
N = len(CASES)
F = [1_000_000_000 + i*100_000_000 for i in range(N)]
PARAMS = ['S11','S21','S12','S22','a1','b1','a2','b2']
TERMS = {'ESRM,1,1':GS, 'ELDM,1,2':GS, 'ESRM,2,2':GL, 'ELDM,2,1':GL, 'EDIR,1,1':ED}
TOL, DBTOL = 1e-4, .01

def db(z):
    return 20*log10(abs(z)) if abs(z) else float('-inf')

def determinant(s):
    r,t,u,v = s
    return (1-GS*r)*(1-GL*v)-GS*GL*t*u

def encode(s):
    r,t,u,v = s
    d = determinant(s)
    return [ED+(r*(1-GL*v)+GL*t*u)/d, t/d, u/d, (v*(1-GS*r)+GS*t*u)/d]

def ri(values):
    return [x for z in values for x in (z.real,z.imag)]

def write_csv(path, cols, data):
    with path.open('w', newline='',encoding='utf-8-sig') as file:
        w = csv.writer(file)
        w.writerow(cols)
        w.writerows(data)

def prepare(base):
    base.mkdir(exist_ok=True,parents=True)
    for name, model in [('dummy_raw',encode),('target_corrected',lambda s:s)]:
        with (base/(name+'.s2p')).open('w',encoding='ascii') as file:
            print('! Synthetic test vectors only. Order S11 S21 S12 S22\n# Hz S RI R 50',file=file)
            for f,(_, *s) in zip(F,CASES):
                print(f,*['%.16g'%x for x in ri(model(s))],file=file)
    data=[]
    for f,(case,*s) in zip(F,CASES):
        r,t,u,v=s
        d=determinant(s)
        g=r+u*GL*t/(1-v*GL)
        # Independent closure from two incident-wave states, B = S A.
        x,y,z,w=encode(s)
        for a1,a2,b1,b2 in [(1+GS*(x-ED),GL*y,x-ED,y),(GS*z,1+GL*w,z,w)]:
            assert abs(r*a1+u*a2-b1)<1e-12 and abs(t*a1+v*a2-b2)<1e-12
        data.append([f,case,*ri(s),*ri([x,y,g,t/(1-v*GL),d]),0.,-db(1-v*GL),db((1-v*GL)/d),-db(d),
                     -db((1-GS*r)*(1-GL*v))])
    names=['S11','S21','S12','S22','RESP_b1_a1','RESP_b2_a1','ACT_b1_a1','ACT_b2_a1','D']
    write_csv(base/'predictions.csv',['Hz','case']+[k+'_'+p for k in names for p in ('re','im')]+
              ['a1_ACT_minus_MATC_dB','b2_ACT_minus_MATC_dB','old_a1_dB','old_b2_dB','old_no_cross_dB'],data)
    setup=['FORM:DATA ASC','SENS1:CORR:MOD TERM10',
           "SENS1:CORR:CSET:CRE:DEF 'PWREPLACE','Full 2P+(1,2)'",
           'SENS1:CORR:CSET:NAME?']
    setup += [term_cmd(k,v) for k,v in TERMS.items()]
    setup += ['SENS1:CORR:CSET:SAVE','SENS1:CORR:STAT OFF','SENS1:CORR:STAT ON',
              'SENS1:CORR:CSET:ETER:CAT?','SENS1:CORR:STAT?','SYST:ERR?']
    (base/'setup_scpi.txt').write_text('\n'.join(setup)+'\n',encoding='ascii')
    print('Verified all two-direction synthetic vectors. Files:',base)

def term_cmd(k,v):
    return 'SENS1:CORR:CSET:DATA '+k+','+','.join([f'{v},0']*N)

def validate(data, dest):
    rows=[]
    for i,(case,*s) in enumerate(CASES):
        base,resp,act,mat,repeat=[data[k][i] for k in ['unity','RESP','ACT','MATC','ACT2']]
        x,y,z,w=encode(s)
        r,t,u,v=s
        d=determinant(s)
        if min(abs(row[j]) for row in (base,resp,act,mat,repeat) for j in (4,7))<1e-14:
            raise ValueError(f'{case}: a1 or b2 is zero. Check receiver acquisition.')
        rawerr=max(abs(a-b) for a,b in zip(base[:4],[x,y,z,w]))
        serr=max(abs(a-b) for row in (resp,act,mat,repeat) for a,b in zip(row[:4],s))
        stability=max(abs(db(act[j])-db(repeat[j])) for j in [4,7])
        a_delta,b_delta=[db(act[j])-db(mat[j]) for j in [4,7]]
        a_expect,b_expect=0.,-db(1-GL*v)
        # Remove each sweep's common phase by referencing a1, not relative changes of magnitude.
        qa,qb,qc,qd=(z/act[4] for z in act[4:])
        ma,mb,mc,md=(z/mat[4] for z in mat[4:])
        load_err=abs(qc/qd-GL)
        remove1=abs(mb-(qb-act[2]*qc))
        remove2=abs(md-(qd-act[3]*qc))
        model_err=max(load_err,abs(mc),remove1,remove2)
        legacy_a,legacy_b=db((1-GL*v)/d),-db(d)
        resp_act_a=db(act[4])-db(resp[4])
        # This prediction is specific to the injected unity tracking and the synthetic source.
        act_scale_err=abs(resp_act_a-legacy_a)
        # Independent check that directivity actually appears in the raw response.
        resp_delta=abs(resp[5]/resp[4]-act[5]/act[4]*(1+GS*(resp[5]/resp[4]-ED))-ED)
        
        # Use only within-sweep complex ratios. Across sweeps use magnitudes.
        def err(row,ref1,ref2):
            return max(abs(row[5]/row[4]-ref1),abs(row[7]/row[4]-ref2))
        unity_rx=err(base,x,y)
        resp_err=err(resp,x,y)
        act_err=err(act,r+u*GL*t/(1-v*GL),t/(1-v*GL))
        mat_err=err(mat,r,t)
        alt=-db((1-GS*r)*(1-GL*v))
        status='CHECK' if max(rawerr,serr,unity_rx)>TOL or stability>DBTOL else (
            'CONSISTENT' if max(resp_err,act_err,mat_err,model_err,resp_delta)<=TOL and
            max(abs(a_delta-a_expect),abs(b_delta-b_expect),act_scale_err)<=DBTOL else 'DEVIATION')
        rows.append([F[i],case,status,rawerr,serr,stability,resp_err,act_err,mat_err,
                     a_delta,a_expect,b_delta,b_expect,abs(b_delta-b_expect),load_err,unity_rx,abs(mc),remove1,remove2,
                     resp_act_a,act_scale_err,resp_delta,legacy_a,legacy_b,alt,abs(b_delta-legacy_b)])
        print(f'{case:10s} {status:12s} ACT-MATC dB: a1={a_delta:+.5f}, b2={b_delta:+.5f}, target={b_expect:+.5f}')
    write_csv(dest/'comparison_v2.csv',['Hz','case','status','unity_err','S_err','repeat_dB',
        'RESP_ratio_err','ACT_ratio_err','MATC_ratio_err','a1_obs_dB','a1_pred_dB',
        'b2_obs_dB','b2_pred_dB','b2_abs_err_dB','ACT_load_err','unity_receiver_ratio_err',
        'MATC_a2_over_a1_abs','b1_remove_return_err','b2_remove_return_err',
        'ACT_minus_RESP_a1_dB','ACT_scale_err_dB','directivity_err','old_a1_pred_dB',
        'old_b2_pred_dB','old_no_cross_dB','old_b2_abs_err_dB'],rows)
    return rows

def replay(folder):
    data={}
    for label in ('unity','RESP','ACT','MATC','ACT2'):
        with (folder/(label+'.csv')).open(encoding='utf-8-sig',newline='') as file:
            rows=list(csv.DictReader(file))
        if [float(row['Hz']) for row in rows]!=F:
            raise ValueError('Expected PW01 frequencies 1 to 2 GHz, 11 points: '+label)
        data[label]=[tuple(complex(float(row[k+'_re']),float(row[k+'_im'])) for k in PARAMS)
                     for row in rows]
        if not all(isfinite(abs(x)) and abs(x)<1e20 for row in data[label] for x in row):
            raise ValueError('Invalid data in '+label)
    rows=validate(data,folder)
    print('CONSISTENT:',sum(row[2]=='CONSISTENT' for row in rows),'/',N)
    print('Max |b2 residual| dB:',max(row[13] for row in rows))
    return rows

def run(address):
    import pyvisa
    token='PW'+uuid4().hex[:10].upper()
    dest=Path.cwd()/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+token)
    dest.mkdir()
    print('Output:', dest)
    rm=pyvisa.ResourceManager()
    dev=rm.open_resource(address)
    dev.timeout=15000
    log=(dest/'io.txt').open('w',encoding='utf-8')
    def send(cmd):
        print('>',cmd,file=log,flush=True)
        dev.write(cmd)
    def query(cmd):
        print('>',cmd,file=log,flush=True)
        ans=dev.query(cmd).strip()
        print('<',ans,file=log,flush=True)
        return ans.strip('"').strip("'")
    def check():
        e=query('SYST:ERR?')
        if int(e.split(',')[0])!=0:
            raise RuntimeError(e+'  See io.txt')
    def execute(cmd):
        send(cmd)
        check()
    def vector(cmd):
        a=[float(y) for y in query(cmd).split(',')]
        check()
        if len(a)!=2*N or any(not isfinite(x) or abs(x)>1e20 for x in a):
            raise ValueError('Invalid complex data: '+cmd)
        return [complex(*a[i:i+2]) for i in range(0,len(a),2)]
    try:
        idn=query('*IDN?')
        print(idn)
        if 'N5247B' not in idn.upper():
            raise RuntimeError('Expected N5247B simulator')
        check()
        if query('SYST:SIM:DUT:NOIS:STAT?').upper() not in ['0','1','ON','OFF','+0','+1']:
            raise RuntimeError('Simulator query failed')
        check()
        if query('SENS1:CORR:STAT?').upper() not in ['0','+0','OFF']:
            raise RuntimeError('Use a fresh uncalibrated channel 1')
        check()
        path=HERE/'dummy_raw.s2p'
        if not path.exists():
            raise FileNotFoundError(path)
        for cmd in ['FORM:DATA ASC','SENS1:SWE:MODE HOLD','SENS1:SWE:TYPE LIN',
                    'SENS1:FREQ:STAR 1E9','SENS1:FREQ:STOP 2E9','SENS1:SWE:POIN 11',
                    'SOUR1:POW -10','SENS1:AVER OFF','SENS1:CORR:MOD TERM10',
                    'SYST:SIM:DUT:NOIS:STAT OFF',f'SYST:SIM:DUT:FILE "{path}"']:
            execute(cmd)
        if query('SYST:SIM:DUT:NOIS:STAT?').upper() not in ('0','+0','OFF'):
            raise RuntimeError('Noise still enabled')
        query('*OPC?')
        check()
        names = [token+p for p in PARAMS]
        for name,param in zip(names,PARAMS):
            meas=param if param.startswith('S') else param+',1'
            execute(f"CALC1:PAR:DEF:EXT '{name}','{meas}'")
        execute(f"CALC1:PAR:SEL '{names[0]}'")
        execute(f"SENS1:CORR:CSET:CRE:DEF '{token}','Full 2P+(1,2)'")
        def own():
            if query('SENS1:CORR:CSET:NAME?').upper()!=token:
                raise RuntimeError('Unexpected Cal Set. No write allowed.')
            check()
        own()
        execute('SENS1:CORR:STAT ON')
        query('SENS1:CORR:CSET:ETER:CAT?')
        check()
        data={}
        def capture(label,mode):
            execute('SENS1:CORR:WAVE '+mode)
            if not query('SENS1:CORR:WAVE?').upper().startswith(mode):
                raise RuntimeError('Wave correction did not switch')
            if query('SENS1:CORR:STAT?').upper() not in ('1','+1','ON'):
                raise RuntimeError('Correction off')
            if '10' not in query('SENS1:CORR:MOD?'):
                raise RuntimeError('Expected TERM10')
            check()
            send('SENS1:SWE:MODE SING')
            query('*OPC?')
            check()
            cols=[]
            raw=[]
            for name in names:
                execute(f"CALC1:PAR:SEL '{name}'")
                cols.append(vector('CALC1:DATA? SDATA'))
                raw.append(vector('CALC1:DATA? RDATA'))
            write_csv(dest/(label+'_raw.csv'),['Hz']+[p+'_'+v for p in PARAMS for v in ('re','im')],
                      [[f,*ri(row)] for f,row in zip(F,zip(*raw))])
            data[label]=list(zip(*cols))
            write_csv(dest/(label+'.csv'),['Hz']+[p+'_'+v for p in PARAMS for v in ('re','im')],
                      [[f,*ri(row)] for f,row in zip(F,data[label])])
        capture('unity','RESP')
        for k,v in TERMS.items():
            own()
            execute(term_cmd(k,v))
        own()
        for cmd in ['SENS1:CORR:CSET:SAVE','SENS1:CORR:STAT OFF','SENS1:CORR:STAT ON']:
            execute(cmd)
        own()
        for k,v in TERMS.items():
            if max(abs(z-v) for z in vector('SENS1:CORR:CSET:DATA? '+k))>1e-6:
                raise RuntimeError('Term mismatch '+k)
        for name in ('RESP','ACT','MATC','ACT2'):
            capture(name,'ACT' if name=='ACT2' else name)
        validate(data,dest)
    finally:
        log.close()
        dev.close()
        rm.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--replay',type=Path,help='Offline PW01 capture directory')
    parser.add_argument('--sim',action='store_true',help='Change fresh local N5247B simulator CH1 and create a test Cal Set')
    parser.add_argument('--visa',default='TCPIP0::127.0.0.1::hislip0::INSTR')
    parser.add_argument('--generate',action='store_true',help='Rebuild test vector files in current folder')
    opt=parser.parse_args()
    if opt.replay:
        replay(opt.replay)
    elif opt.sim:
        run(opt.visa)
    elif opt.generate:
        prepare(Path.cwd())
    else:
        for f,(case,*s) in zip(F,CASES):
            d=determinant(s)
            print(f'{f/1e9:.1f} GHz {case:10s} ACT-MATC dB: a1={0.:+.5f}, b2={-db(1-GL*s[3]):+.5f}')

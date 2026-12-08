"""Discrete-event CAC study; standard library only. Units: bytes and seconds.

Author disclosure: I adapted some implementation ideas from online examples
and used ChatGPT for coding assistance. I reviewed and adapted the code for
this assignment."""
from __future__ import annotations
import csv, importlib.util, json, math, random
from collections import deque
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE_MODEL=HERE/'voice_model.py'
SOURCE_SAMPLES=HERE/'voice_model_samples.csv'
CFG=json.loads((HERE/'config.json').read_text(encoding='utf-8'))

def load_model():
    # Local copy of the HW1 model makes the HW3 folder independently runnable.
    path=SOURCE_MODEL; spec=importlib.util.spec_from_file_location('h1voice',path)
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

def source(seed,duration):
    m=load_model(); _,sizes,ia=m.read_trace(SOURCE_SAMPLES)
    # Empirical trace contains packet sizes and inter-arrivals; fitted MWPP On/Off follows HW1.
    threshold=3*m.quantile(ia,.5)
    t,s,*_=m.generate_trace(duration,ia,sizes,threshold,random.Random(seed))
    return [(x,int(y)) for x,y in zip(t,s) if x<=duration]

def shape(pkts,cfg,phase,call_id):
    """Full-start TBF then per-call FIFO LBF, with finite waiting buffers."""
    b,rho=cfg['bucket_bytes'],cfg['token_rate_Bps']; rate=cfg['per_call_lbf_Bps']; bo=cfg['per_call_lbf_buffer_B']
    tokens=b; last=phase; tq=deque(); tqbytes=0; stage=[]
    def refill(t):
        nonlocal tokens,last
        tokens=min(b,tokens+max(0,t-last)*rho); last=t
    def drain(t):
        nonlocal tqbytes
        while tq and last+max(0,tq[0][0]-tokens)/rho<=t+1e-12:
            size,pid,src=tq[0]; ready=last+max(0,size-tokens)/rho; refill(ready); tokens-=size
            tq.popleft(); tqbytes-=size; stage.append((ready,pid,size,src))
        refill(t)
    for pid,(t,size) in enumerate(pkts,1):
        t+=phase; drain(t)
        if size>b: continue
        if tq:
            if tqbytes+size<=bo: tq.append((size,pid,t)); tqbytes+=size
        elif size<=tokens: tokens-=size; stage.append((t,pid,size,t))
        elif size<=bo: tq.append((size,pid,t)); tqbytes+=size
    while tq:
        size,pid,src=tq.popleft(); ready=last+max(0,size-tokens)/rho; refill(ready); tokens-=size; tqbytes-=size; stage.append((ready,pid,size,src))
    stage.sort(); out=[]; finish=phase; wait=deque(); waitbytes=0
    for t,pid,size,src in stage:
        while wait and finish<=t:
            z=wait.popleft(); waitbytes-=z[2]; finish+=z[2]/rate; out.append((finish,z[1],z[2],z[3]))
        if finish<=t: finish=t+size/rate; out.append((finish,pid,size,src))
        elif waitbytes+size<=bo: wait.append((t,pid,size,src)); waitbytes+=size
    while wait:
        z=wait.popleft(); finish+=z[2]/rate; out.append((finish,z[1],z[2],z[3]))
    return [(t,call_id,pid,size,source_t) for t,pid,size,source_t in out]

def replicate(n,seed,cfg,qbytes,sync=False,keep=False):
    duration=cfg['duration_s']; calls=[]
    for i in range(n):
        phase_rng=random.Random(seed*2027+i+17)
        phase=0 if sync else phase_rng.random()*min(duration,1.0)
        tr=source(seed*1009+i,duration)
        calls.extend(shape(tr,cfg,phase,i+1))
    calls.sort(); c=cfg['link_capacity_Bps']; busy=0.; q=deque(); queued=0; drops=0; offered=0; served=0; delays=[]; occ=[]; maxq=0
    shadow_busy=0.; shadow_q=deque(); shadow_queued=0; shadow_occ=[]
    next_sample=cfg['warmup_s']; sample_step=cfg['slot_s']
    def advance_shadow(to_time):
        nonlocal shadow_busy,shadow_queued
        while shadow_busy and shadow_busy<=to_time+1e-12:
            if shadow_q:
                zsize=shadow_q.popleft(); shadow_queued-=zsize; shadow_busy+=zsize/c
            else: shadow_busy=0.
    for arrival,call_id,pid,size,source_t in calls:
        if arrival>duration: break
        while next_sample<=arrival and next_sample<=duration:
            advance_shadow(next_sample); shadow_occ.append(shadow_queued); next_sample+=sample_step
        # Unbounded shadow FIFO estimates the pre-truncation occupancy tail
        # needed to compare P(Q > Bq) directly with the analytical CAC bound.
        advance_shadow(arrival)
        if shadow_busy<=arrival: shadow_busy=arrival+size/c
        else: shadow_q.append(size); shadow_queued+=size
        while busy and busy<=arrival+1e-12:
            if q:
                z=q.popleft(); queued-=z[3]; start=busy; busy+=z[3]/c; served+=c*max(0,min(busy,duration)-max(start,cfg['warmup_s']))
                if z[0]>=cfg['warmup_s']: delays.append((busy-z[4])*1000)
            else: busy=0.
        if arrival>=cfg['warmup_s']: offered+=1
        if busy<=arrival:
            start=arrival; busy=arrival+size/c; served+=c*max(0,min(busy,duration)-max(start,cfg['warmup_s']))
            if arrival>=cfg['warmup_s']: delays.append((busy-source_t)*1000)
        elif queued+size<=qbytes:
            q.append((arrival,call_id,pid,size,source_t)); queued+=size
            if arrival>=cfg['warmup_s']: maxq=max(maxq,queued)
        elif arrival>=cfg['warmup_s']: drops+=1
        if arrival>=cfg['warmup_s']: occ.append(queued)
    while next_sample<=duration:
        advance_shadow(next_sample); shadow_occ.append(shadow_queued); next_sample+=sample_step
    # drain the finite measurement-period tail for packet delay accounting
    while q:
        z=q.popleft(); queued-=z[3]; start=busy; busy=max(busy,0)+z[3]/c; served+=c*max(0,min(busy,duration)-max(start,cfg['warmup_s']))
        if z[0]>=cfg['warmup_s']: delays.append((busy-z[4])*1000)
    return {'loss':drops/max(1,offered),'util':served/(c*max(1e-9,duration-cfg['warmup_s'])),'delays':delays,'occupancy':occ,'shadow_occupancy':shadow_occ,'maxq':maxq,'offered':offered,'drops':drops}

def mgf_bound(n,buffer_B,cfg,trace,epsilon):
    """Lecture effective-bandwidth bound on stationary q>B, with slotted arrivals.
    iid slots and independence across calls are explicit modeling approximations.
    """
    slot=cfg['slot_s']; bins=max(1,int(cfg['duration_s']/slot)); arr=[0]*bins
    for event in trace:
        t,size=event[0],event[3]
        j=min(bins-1,max(0,int(t/slot))); arr[j]+=size
    vals=arr
    best=1.0
    for theta in [10**(-k/4) for k in range(1,33)]:
        # Empirical per-call MGF, as in the lecture. Its validity is limited by
        # the finite calibration trace and the i.i.d.-slot approximation.
        z=max(theta*x for x in vals)
        logm=z+math.log(sum(math.exp(theta*x-z) for x in vals)/len(vals))
        drift=n*logm-theta*cfg['link_capacity_Bps']*slot
        if drift>=0: continue
        bound=math.exp(max(-745,-theta*buffer_B+drift))/(1-math.exp(max(-745,drift)))
        best=min(best,bound)
    return best

def dimensions(cfg):
    c=cfg['link_capacity_Bps']; rho=cfg['token_rate_Bps']; b=cfg['bucket_bytes']; rp=cfg['peak_rate_Bps']
    trace=shape(source(cfg['seed'],cfg['duration_s']),cfg,0.0,1)
    rows=[]
    for B in cfg['queue_bytes']:
        p1=int(c//rp); p2=min(int(c//rho),int(B//b))
        row={'Bq_B':B,'P1_Nmax':p1,'P2_Nmax':p2}
        for eps in cfg['epsilons']:
            feasible=[n for n in range(1,cfg['max_calls']+1) if mgf_bound(n,B,cfg,trace,eps)<=eps]
            row[f'P3_eps_{eps:g}']=max(feasible,default=0)
        rows.append(row)
    return rows

def main():
    cfg=CFG.copy(); model=load_model(); _,sizes,ia=model.read_trace(SOURCE_SAMPLES)
    cfg['peak_rate_Bps']=max(sizes)/cfg['peak_window_s']
    # P1 is a measured peak over fixed 100 ms windows in a long model realization.
    long=source(cfg['seed'],max(600,cfg['duration_s'])); peak=0
    w=cfg['peak_window_s']; q=deque(); total=0
    for t,s in long:
        q.append((t,s)); total+=s
        while q and q[0][0]<t-w: total-=q.popleft()[1]
        peak=max(peak,total/w)
    cfg['peak_rate_Bps']=peak
    d=dimensions(cfg)
    with (HERE/'dimensioning.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.DictWriter(f,fieldnames=d[0].keys()); wr.writeheader(); wr.writerows(d)
    # Simulate below/at/above each policy's largest configured-buffer population.
    B=max(cfg['queue_bytes']); p1=int(cfg['link_capacity_Bps']//peak); p2=min(int(cfg['link_capacity_Bps']//cfg['token_rate_Bps']),B//cfg['bucket_bytes']); p3=max(int(d[-1][f'P3_eps_{e:g}']) for e in cfg['epsilons'])
    rows=[]
    for policy,nmax in [('P1',p1),('P2',p2),('P3',p3)]:
        for n in sorted({max(1,nmax-1),nmax,nmax+1}):
            for rep in range(cfg['replications']):
                z=replicate(n,cfg['seed']+rep,cfg,B)
                rows.append({'policy':policy,'Nmax':nmax,'N':n,'rep':rep,'util':z['util'],'loss':z['loss'],'offered_packets':z['offered'],'dropped_packets':z['drops'],'mean_delay_ms':sum(z['delays'])/max(1,len(z['delays'])),'p95_delay_ms':percentile(z['delays'],.95),'max_queue_B':z['maxq']})
    with (HERE/'validation.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.DictWriter(f,fieldnames=rows[0].keys()); wr.writeheader(); wr.writerows(rows)
    # synchronized vs independent stress at P3 population
    stress=[]
    for sync in (False,True):
        for rep in range(cfg['replications']):
            z=replicate(max(1,p3),cfg['seed']+rep,cfg,B,sync=sync)
            stress.append({'synchronized':sync,'rep':rep,'N':p3,'util':z['util'],'loss':z['loss'],'max_queue_B':z['maxq']})
    with (HERE/'stress.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.DictWriter(f,fieldnames=stress[0].keys()); wr.writeheader(); wr.writerows(stress)
    # Pool unbounded-shadow queue samples at the statistical limit and one above.
    occ_by_n={n:[] for n in (max(1,p3),max(1,p3+1))}
    for n in occ_by_n:
        for rep in range(cfg['replications']):
            occ_by_n[n].extend(replicate(n,cfg['seed']+rep,cfg,B,keep=True)['shadow_occupancy'])
    with (HERE/'occupancy_ccdf.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.writer(f); wr.writerow(['population_N','queue_threshold_B','empirical_P_Q_gt_threshold'])
        for threshold in sorted(set([0]+[int(B*i/20) for i in range(1,21)])):
            for n,occ in occ_by_n.items(): wr.writerow([n,threshold,sum(q>threshold for q in occ)/max(1,len(occ))])
    write_plots(d,cfg)
    (HERE/'run_parameters.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8')
    print(f"Completed: peak={peak:.1f} B/s, P1={p1}, P2={p2}, P3={p3}; files in {HERE}")

def percentile(a,p):
    if not a:return 0
    a=sorted(a); return a[min(len(a)-1,int(p*(len(a)-1)))]

def write_plots(rows,cfg):
    # Compact vector PDFs keep the deliverables reproducible with Python's stdlib.
    def pdf(path,commands):
        stream='\n'.join(commands).encode('latin-1','replace')
        objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
              b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 520 340] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
              b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
              b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream']
        data=bytearray(b'%PDF-1.4\n'); offsets=[0]
        for i,obj in enumerate(objs,1): offsets.append(len(data)); data+=f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
        xref=len(data); data+=f'xref\n0 {len(objs)+1}\n0000000000 65535 f \n'.encode()
        for off in offsets[1:]: data+=f'{off:010d} 00000 n \n'.encode()
        data+=f'trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
        (HERE/path).write_bytes(data)
    def txt(x,y,s,size=10):
        safe=s.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
        return f'BT /F1 {size} Tf {x:.1f} {y:.1f} Td ({safe}) Tj ET'
    def line(x1,y1,x2,y2): return f'{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S'
    colors=[(0.1,0.3,0.8),(0.85,0.2,0.15),(0.1,0.55,0.25),(0.55,0.2,0.7),(0.9,0.55,0.1)]
    commands=['0.4 w','0 0 0 RG',line(55,45,55,300),line(55,45,380,45),txt(125,320,'CAC analytical dimensioning',14),txt(155,20,'Queue buffer Bq (kB)'),txt(8,170,'Calls',10)]
    xmax=max(1,max(r['Bq_B'] for r in rows)); ymax=max(1,max(r[k] for r in rows for k in ['P1_Nmax','P2_Nmax']+[f'P3_eps_{e:g}' for e in cfg['epsilons']])); sx=lambda x:55+325*x/xmax; sy=lambda y:45+245*y/ymax
    keys=[('P1_Nmax','P1 peak'),('P2_Nmax','P2 token bucket')]+[(f'P3_eps_{e:g}',f'P3 eps={e:g}') for e in cfg['epsilons']]
    for k,(key,label) in enumerate(keys):
        cr,cg,cb=colors[k%len(colors)]; commands.append(f'{cr} {cg} {cb} RG'); pts=[(sx(r['Bq_B']),sy(r[key])) for r in rows]
        for a,bp in zip(pts,pts[1:]): commands.extend([line(a[0],a[1],bp[0],a[1]),line(bp[0],a[1],bp[0],bp[1])])
        cr,cg,cb=colors[k%len(colors)]; commands.extend([f'{cr} {cg} {cb} RG',line(390,294-13*k,405,294-13*k),'0 0 0 RG',txt(410,291-13*k,label,8)])
    for tick in range(0,ymax+1): commands.extend(['0 0 0 RG',line(52,sy(tick),55,sy(tick)),txt(35,sy(tick)-3,str(tick),8)])
    for tick in range(0,xmax+1,4800): commands.extend(['0 0 0 RG',line(sx(tick),42,sx(tick),45),txt(sx(tick)-8,31,f'{tick/1000:g}',8)])
    pdf('nmax_vs_buffer.pdf',commands)
    with (HERE/'occupancy_ccdf.csv').open(encoding='utf-8') as f: cc=list(csv.DictReader(f))
    commands=['0.4 w','0 0 0 RG',line(55,45,55,300),line(55,45,380,45),txt(125,320,'Empirical queue occupancy CCDF',14),txt(155,20,'Queue threshold Bq (kB)'),txt(8,170,'-log10 P',10)]
    sx=lambda x:55+325*x/max(1,cfg['queue_bytes'][-1]); sy=lambda y:45+49*min(5,max(0,y))
    population_colors=[(0.1,0.3,0.8),(0.1,0.55,0.25)]
    for k,n in enumerate(sorted(set(int(r['population_N']) for r in cc))):
        subset=[r for r in cc if int(r['population_N'])==n]; pts=[]
        for r in subset:
            p=max(1e-5,float(r['empirical_P_Q_gt_threshold'])); pts.append((sx(int(r['queue_threshold_B'])),sy(-math.log10(p))))
        cr,cg,cb=population_colors[k%len(population_colors)]; commands.append(f'{cr} {cg} {cb} RG')
        for a,bp in zip(pts,pts[1:]): commands.append(line(*a,*bp))
        commands.extend([line(390,294-12*k,405,294-12*k),txt(410,291-12*k,f'N={n}',8)])
    for k,e in enumerate(cfg['epsilons']):
        y=sy(-math.log10(e)); commands.extend(['0.15 0.15 0.15 RG','[3 2] 0 d',line(55,y,380,y),'[] 0 d',txt(390, y+3, f'eps={e:g}',8)])
    for tick in range(0,6): commands.extend(['0 0 0 RG',line(52,sy(tick),55,sy(tick)),txt(35,sy(tick)-3,str(tick),8)])
    for tick in range(0,cfg['queue_bytes'][-1]+1,4800): commands.extend(['0 0 0 RG',line(sx(tick),42,sx(tick),45),txt(sx(tick)-8,31,f'{tick/1000:g}',8)])
    pdf('occupancy_ccdf.pdf',commands)
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return
    x=[r['Bq_B']/1000 for r in rows]; plt.figure()
    for key,label in [('P1_Nmax','P1 peak'),('P2_Nmax','P2 token bucket')]: plt.step(x,[r[key] for r in rows],where='post',label=label)
    for e in cfg['epsilons']:
        key=f'P3_eps_{e:g}'; plt.step(x,[r[key] for r in rows],where='post',label=f'P3 ε={e:g}')
    plt.xlabel('Bq (kB)'); plt.ylabel('Nmax'); plt.grid(True); plt.legend(); plt.tight_layout(); plt.savefig(HERE/'nmax_vs_buffer.png',dpi=180); plt.close()
    cc=[]
    with (HERE/'occupancy_ccdf.csv').open(encoding='utf-8') as f:
        cc=list(csv.DictReader(f))
    plt.figure()
    for n in sorted(set(int(r['population_N']) for r in cc)):
        subset=[r for r in cc if int(r['population_N'])==n]
        plt.semilogy([int(r['queue_threshold_B']) for r in subset],[max(1e-5,float(r['empirical_P_Q_gt_threshold'])) for r in subset],marker='o',label=f'N={n}')
    for e in cfg['epsilons']: plt.axhline(e,linestyle='--',linewidth=.8,color='black',label=f'ε={e:g}')
    plt.xlabel('Queue threshold (B)'); plt.ylabel('Empirical P(Q > threshold)'); plt.grid(True); plt.legend(); plt.tight_layout(); plt.savefig(HERE/'occupancy_ccdf.png',dpi=180); plt.close()

if __name__=='__main__': main()

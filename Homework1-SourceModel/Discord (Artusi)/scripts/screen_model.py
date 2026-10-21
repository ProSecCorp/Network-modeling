"""Empirical batch model and synthetic trace for the screen-sharing candidate."""
import csv
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from voice_model import mean, quantile, read_trace, sd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
INPUT = ROOT / "data" / "private" / "screen_uplink.csv"
OUT = ROOT / "results" / "screen" / "full_flow_candidate"
OUT.mkdir(parents=True, exist_ok=True)
SEED = 20261019
DELTA_MS = 3.0
BLUE, RED = (23, 105, 170), (209, 73, 91)
INK, GRID = (45, 49, 54), (222, 226, 230)


def make_batches(times, sizes, delta_s):
    groups = [[0]]
    for i in range(1, len(times)):
        if times[i] - times[i - 1] <= delta_s:
            groups[-1].append(i)
        else:
            groups.append([i])
    batches = []
    for group in groups:
        start = times[group[0]]
        batches.append({
            "time": start,
            "offsets": [times[i] - start for i in group],
            "sizes": [sizes[i] for i in group],
        })
    gaps = [batches[i]["time"] - batches[i - 1]["time"] for i in range(1, len(batches))]
    return batches, gaps


def synthesize(batches, duration, rng):
    # Permute empirical joint transitions; this preserves trace duration and traffic volume.
    transitions = []
    for i in range(1, len(batches)):
        transitions.append((batches[i]["time"] - batches[i - 1]["time"], batches[i]))
    out_times, out_sizes, out_batch_ids, out_batch_sizes = [], [], [], []
    first = batches[0]
    t = 0.0
    batch_id = 0
    def emit(mark, start, identity):
        n = len(mark["sizes"])
        for offset, size in zip(mark["offsets"], mark["sizes"]):
            packet_time = start + offset
            if packet_time < duration:
                out_times.append(packet_time)
                out_sizes.append(size)
                out_batch_ids.append(identity)
                out_batch_sizes.append(n)
    emit(first, t, batch_id)
    rng.shuffle(transitions)
    for gap, mark in transitions:
        t += gap
        if t >= duration:
            break
        batch_id += 1
        emit(mark, t, batch_id)
    order = sorted(range(len(out_times)), key=out_times.__getitem__)
    return ([out_times[i] for i in order], [out_sizes[i] for i in order],
            [out_batch_ids[i] for i in order], [out_batch_sizes[i] for i in order])


def font(size, bold=False):
    path = r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def draw_axes(draw, box, title, xlabel, ylabel, xmin, xmax, ymin, ymax, xticks, yticks, logx=False):
    x0, y0, x1, y1 = box
    draw.text(((x0+x1)/2, y0-36), title, font=font(18, True), fill=INK, anchor="mt")
    def px(v):
        if logx:
            lo, hi = math.log10(xmin), math.log10(xmax)
            return x0 + (x1-x0)*(math.log10(max(xmin,min(xmax,v)))-lo)/(hi-lo)
        return x0 + (x1-x0)*(v-xmin)/(xmax-xmin)
    def py(v):
        return y1 - (y1-y0)*(v-ymin)/(ymax-ymin)
    for value,label in yticks:
        yy=py(value); draw.line((x0,yy,x1,yy),fill=GRID,width=1); draw.text((x0-7,yy),label,font=font(12),fill=INK,anchor="rm")
    for value,label in xticks:
        xx=px(value); draw.line((xx,y1,xx,y1+5),fill=INK,width=1); draw.text((xx,y1+7),label,font=font(11),fill=INK,anchor="mt")
    draw.line((x0,y0,x0,y1,x1,y1),fill=INK,width=2)
    draw.text(((x0+x1)/2,y1+27),xlabel,font=font(12),fill=INK,anchor="mt")
    draw.text((x0-42,(y0+y1)/2),ylabel,font=font(12),fill=INK,anchor="mm")
    return px,py


def draw_cdf(draw, values, color, px, py):
    data=sorted(values); points=[]; prev=(px(data[0]),py(0))
    for i,val in enumerate(data,1):
        cur=(px(val),py(i/len(data)))
        points.extend([prev,(cur[0],prev[1]),cur]); prev=cur
    draw.line(points,fill=color,width=2,joint="curve")


def draw_figure(obs_t, obs_w, obs_a, obs_b, obs_packet_w, syn_t, syn_w, syn_a, syn_b, duration):
    image=Image.new("RGB",(1500,900),"white"); d=ImageDraw.Draw(image)
    d.text((750,20),"Discord screen-share candidate: empirical vs synthetic",font=font(24,True),fill=INK,anchor="mt")
    panels=[(80,115,700,390),(820,115,1440,390),(80,545,700,820),(820,545,1440,820)]
    px,py=draw_axes(d,panels[0],"Batch inter-arrival CDF","A_i (s, log scale)","CDF",.001,60,0,1,[(.001,".001"),(.01,".01"),(.1,".1"),(1,"1"),(10,"10")],[(0,"0"),(.5,".5"),(1,"1")],True)
    draw_cdf(d,obs_a,BLUE,px,py); draw_cdf(d,syn_a,RED,px,py)
    max_b=max(max(obs_b),max(syn_b)); bx=max(5,math.ceil(max_b/5)*5)
    px,py=draw_axes(d,panels[1],"Batch-size CDF","B_i (packets)","CDF",0,bx,0,1,[(0,"0"),(bx/2,f"{bx/2:.0f}"),(bx,f"{bx:.0f}")],[(0,"0"),(.5,".5"),(1,"1")])
    draw_cdf(d,obs_b,BLUE,px,py); draw_cdf(d,syn_b,RED,px,py)
    max_w=max(max(obs_packet_w),max(syn_w)); lo=min(min(obs_packet_w),min(syn_w)); hi=max_w
    px,py=draw_axes(d,panels[2],"Packet-length CDF","W_ij (bytes)","CDF",lo,hi,0,1,[(lo,f"{lo}"),(quantile(obs_packet_w,.5),f"{quantile(obs_packet_w,.5):.0f}"),(hi,f"{hi}")],[(0,"0"),(.5,".5"),(1,"1")])
    draw_cdf(d,obs_packet_w,BLUE,px,py); draw_cdf(d,syn_w,RED,px,py)
    def rate(times,sizes):
        window=.1; bins=[0.0]*math.ceil(duration/window)
        for t,w in zip(times,sizes): bins[min(int(t/window),len(bins)-1)]+=w*8
        return [x/window/1000 for x in bins]
    rr_obs,rr_syn=rate(obs_t,obs_w),rate(syn_t,syn_w); ymax=max(20,math.ceil(max(rr_obs+rr_syn)/10)*10)
    px,py=draw_axes(d,panels[3],"Uplink bit-rate trace (100 ms)","Time (s)","kbit/s",0,duration,0,ymax,[(0,"0"),(20,"20"),(40,"40"),(60,"60")],[(0,"0"),(ymax/2,f"{ymax/2:.0f}"),(ymax,f"{ymax:.0f}")])
    for values,color in ((rr_obs,BLUE),(rr_syn,RED)):
        d.line([(px(min(i*.1,duration)),py(v)) for i,v in enumerate(values)],fill=color,width=2,joint="curve")
    d.line((650,865,685,865),fill=BLUE,width=4); d.text((695,865),"Observed",font=font(14),fill=INK,anchor="lm")
    d.line((800,865,835,865),fill=RED,width=4); d.text((845,865),"Synthetic",font=font(14),fill=INK,anchor="lm")
    image.save(OUT/"screen_model_comparison.png",format="PNG",dpi=(300,300),optimize=True)


def main():
    times,sizes,_=read_trace(INPUT)
    duration=times[-1]
    delta=DELTA_MS/1000
    batches,batch_gaps=make_batches(times,sizes,delta)
    rng=random.Random(SEED)
    syn_t,syn_w,syn_ids,syn_bs=synthesize(batches,duration,rng)
    syn_batches=max(syn_ids)+1 if syn_ids else 0
    # Reconstruct synthetic cluster events from the resampled batch IDs.
    syn_event_times=[]; syn_event_b=[]
    for batch_id in sorted(set(syn_ids)):
        packet_times=[syn_t[i] for i,bid in enumerate(syn_ids) if bid==batch_id]
        syn_event_times.append(min(packet_times)); syn_event_b.append(len(packet_times))
    syn_a=[syn_event_times[i]-syn_event_times[i-1] for i in range(1,len(syn_event_times))]
    observed_batch_sizes=[len(b["sizes"]) for b in batches]
    with (OUT/"screen_synthetic_trace.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f,delimiter=";"); w.writerow(["time_from_start_s","batch_id","batch_size_B","frame_len_W_bytes"])
        w.writerows(zip((f"{t:.9f}" for t in syn_t),syn_ids,syn_bs,syn_w))

    summary=[
        "Discord screen-sharing candidate: empirical batch model", "Input: data/private/screen_uplink.csv",
        "Flow: UDP stream 150 (candidate local uplink; endpoint identifiers omitted)",
        f"Observed packet trace: {len(sizes)} packets, T={duration:.6f} s, {sum(sizes)*8/duration/1000:.3f} kbit/s",
        f"Batch rule: consecutive packets with gap <= {DELTA_MS:g} ms; heuristic cluster definition, not inferred application frames",
        f"Observed batches: {len(batches)}; mean B={mean(observed_batch_sizes):.3f}, median={quantile(observed_batch_sizes,.5):.3f}, p95={quantile(observed_batch_sizes,.95):.3f}, max={max(observed_batch_sizes)}",
        f"Batch inter-arrivals: n={len(batch_gaps)}, mean={mean(batch_gaps):.6f} s, CV={sd(batch_gaps)/mean(batch_gaps):.3f}; synthetic model: random permutation of empirical joint event transitions",
        f"Packet W: mean={mean(sizes):.3f} B, median={quantile(sizes,.5):.3f} B, SD={sd(sizes):.3f} B, range={min(sizes)}-{max(sizes)} B; resampled within observed batch marks",
        f"Synthetic: {len(syn_w)} packets in {duration:.6f} s, {sum(syn_w)*8/duration/1000:.3f} kbit/s; {syn_batches} batches; seed={SEED}",
        "Threshold sensitivity: see screen_model_summary.txt; 1, 3, and 5 ms produce 130, 105, and 98 batches.",
        "Caveat: one short trace; batch marks preserve empirical within-batch sizes and offsets, not long-range dependence."
    ]
    (OUT/"screen_model_trace_summary.txt").write_text("\n".join(summary)+"\n",encoding="utf-8")
    draw_figure(times,sizes,batch_gaps,observed_batch_sizes,sizes,
                syn_t,syn_w,syn_a,syn_event_b,duration)
    print("\n".join(summary)); print(f"Figure: {OUT/'screen_model_comparison.png'}")


if __name__=="__main__":
    main()

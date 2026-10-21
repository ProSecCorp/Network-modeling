"""Build the report's compact multi-panel empirical/synthetic comparison."""
import csv
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data" / "private"
OBSERVED = DATA / "voice_uplink.csv"
SYNTHETIC = ROOT / "results" / "voice" / "voice_synthetic_trace.csv"
OUTPUT = HERE / "voice_model_figure.png"
W, H = 1800, 1280
BLUE, RED = (23, 105, 170), (209, 73, 91)
INK, GRID = (45, 49, 54), (222, 226, 230)


def font(size, bold=False):
    path = r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def read_csv(path):
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8-sig")
    return list(csv.DictReader(text.splitlines(), delimiter=";"))


def rate_trace(times, sizes, duration, window):
    count = math.ceil(duration / window)
    bins = [0.0] * count
    for t, size in zip(times, sizes):
        bins[min(int(t / window), count - 1)] += size * 8
    return [bits / window / 1000 for bits in bins]


def panel(draw, box, title, xlabel, ylabel, xmin, xmax, ymin, ymax, xticks, yticks,
          logx=False, logy=False, small=False):
    left, top, right, bottom = box
    fs_title, fs_label, fs_tick = (28, 24, 21) if not small else (25, 21, 18)
    x0, x1 = left + (76 if not small else 67), right - 20
    y0, y1 = top + 54, bottom - (62 if not small else 57)
    draw.text(((left + right) / 2, top + 8), title, font=font(fs_title, True), fill=INK, anchor="mt")

    def tx(v):
        if logx:
            v = max(xmin, min(xmax, v))
            return x0 + (x1-x0) * (math.log10(v)-math.log10(xmin)) / (math.log10(xmax)-math.log10(xmin))
        return x0 + (x1-x0) * (v-xmin) / (xmax-xmin)

    def ty(v):
        if logy:
            v = max(ymin, min(ymax, v))
            return y1 - (y1-y0) * (math.log10(v)-math.log10(ymin)) / (math.log10(ymax)-math.log10(ymin))
        return y1 - (y1-y0) * (v-ymin) / (ymax-ymin)

    for v, label in yticks:
        yy = ty(v)
        draw.line((x0, yy, x1, yy), fill=GRID, width=2)
        draw.text((x0-9, yy), label, font=font(fs_tick), fill=INK, anchor="rm")
    for v, label in xticks:
        xx = tx(v)
        draw.line((xx, y1, xx, y1+6), fill=INK, width=2)
        draw.text((xx, y1+8), label, font=font(fs_tick), fill=INK, anchor="mt")
    draw.line((x0, y0, x0, y1, x1, y1), fill=INK, width=2)
    draw.text(((x0+x1)/2, bottom-3), xlabel, font=font(fs_label), fill=INK, anchor="mt")
    if ylabel:
        draw.text((left+8, (y0+y1)/2), ylabel, font=font(fs_label), fill=INK, anchor="mm")
    return tx, ty


def scatter(draw, xs, ys, color, tx, ty, radius=2):
    for x, y in zip(xs, ys):
        px, py = tx(x), ty(y)
        draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=color)


def draw_cdf(draw, values, color, tx, ty):
    data = sorted(values)
    px, py = tx(data[0]), ty(0)
    segments = []
    for i, value in enumerate(data, 1):
        x, y = tx(value), ty(i/len(data))
        segments.extend(((px, py), (x, py), (x, y)))
        px, py = x, y
    draw.line(segments, fill=color, width=3, joint="curve")


def main():
    obs_rows = read_csv(OBSERVED)
    obs_abs = [float(row["frame.time_relative"]) for row in obs_rows]
    obs_w = [int(float(row["frame.len"])) for row in obs_rows]
    origin = obs_abs[0]
    obs_t = [t-origin for t in obs_abs]
    obs_a = [(obs_t[i]-obs_t[i-1])*1000 for i in range(1, len(obs_t))]

    syn_rows = read_csv(SYNTHETIC)
    syn_t = [float(row["time_from_start_s"]) for row in syn_rows]
    syn_w = [int(row["frame_len_W_bytes"]) for row in syn_rows]
    syn_a = [(syn_t[i]-syn_t[i-1])*1000 for i in range(1, len(syn_t))]
    duration = obs_t[-1]

    image = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(image)
    draw.text((W/2, 15), "Discord voice uplink: empirical vs. synthetic", font=font(36, True), fill=INK, anchor="mt")

    # Temporal scatterplots show where packet-size and inter-arrival variability occurs.
    tx, ty = panel(draw, (35, 65, 875, 420), "Inter-arrival scatter A_i (ms, log scale)", "Packet index", "",
                   0, max(len(obs_a),len(syn_a)), .01, 1200,
                   [(0,"0"),(500,"500"),(1000,"1000")],
                   [(.01,".01"),(.1,".1"),(1,"1"),(10,"10"),(100,"100"),(1000,"1000")], logy=True)
    scatter(draw, range(1,len(obs_a)+1), obs_a, BLUE, tx, ty)
    scatter(draw, range(1,len(syn_a)+1), syn_a, RED, tx, ty)

    tx, ty = panel(draw, (925, 65, 1765, 420), "Packet-size scatter W_i (bytes)", "Packet index", "",
                   0, max(len(obs_w),len(syn_w)), 45, 120,
                   [(0,"0"),(500,"500"),(1000,"1000")], [(50,"50"),(70,"70"),(90,"90"),(110,"110")])
    scatter(draw, range(1,len(obs_w)+1), obs_w, BLUE, tx, ty)
    scatter(draw, range(1,len(syn_w)+1), syn_w, RED, tx, ty)

    tx, ty = panel(draw, (35, 440, 875, 795), "Inter-arrival CDF", "A_i (ms, log scale)", "CDF",
                   .01, 1200, 0, 1, [(.01,".01"),(.1,".1"),(1,"1"),(10,"10"),(100,"100"),(1000,"1000")],
                   [(0,"0"),(.5,".5"),(1,"1")], logx=True)
    draw_cdf(draw, obs_a, BLUE, tx, ty)
    draw_cdf(draw, syn_a, RED, tx, ty)

    tx, ty = panel(draw, (925, 440, 1765, 795), "Packet-size CDF", "W_i (bytes)", "CDF",
                   45, 120, 0, 1, [(50,"50"),(70,"70"),(90,"90"),(110,"110")],
                   [(0,"0"),(.5,".5"),(1,"1")])
    draw_cdf(draw, obs_w, BLUE, tx, ty)
    draw_cdf(draw, syn_w, RED, tx, ty)

    windows = ((.020,"20 ms"),(.100,"100 ms"),(1.0,"1 s"))
    for j, (window, label) in enumerate(windows):
        left = 35 + j*590
        box = (left, 815, left+560, 1190)
        obs_rate = rate_trace(obs_t, obs_w, duration, window)
        syn_rate = rate_trace(syn_t, syn_w, duration, window)
        ymax = max(obs_rate+syn_rate)
        tx, ty = panel(draw, box, f"Uplink bit rate ({label})", "Time (s)", "kbit/s",
                       0, duration, 0, ymax,
                       [(0,"0"),(10,"10"),(20,"20"),(30,"30")],
                       [(0,"0"),(ymax/2,f"{ymax/2:.0f}"),(ymax,f"{ymax:.0f}")], small=True)
        for values, color in ((obs_rate,BLUE),(syn_rate,RED)):
            draw.line([(tx(min(i*window,duration)),ty(v)) for i,v in enumerate(values)], fill=color, width=2)

    draw.line((725, 1235, 765, 1235), fill=BLUE, width=5)
    draw.text((778, 1235), "Observed", font=font(20), fill=INK, anchor="lm")
    draw.line((920, 1235, 960, 1235), fill=RED, width=5)
    draw.text((973, 1235), "Synthetic", font=font(20), fill=INK, anchor="lm")
    image.save(OUTPUT, format="PNG", dpi=(300,300), optimize=True)
    print(OUTPUT)


if __name__ == "__main__":
    main()

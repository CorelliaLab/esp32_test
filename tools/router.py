"""A small two-layer grid router (A* maze router) for this board.

Runs inside the KiCad 9 container: python3 router.py <board.kicad_pcb>
Routes every net except GND (GND is done with vias + copper pours in gen_pcb.py finish),
power nets first at 0.4 mm, signals at 0.2 mm. Obstacles are rasterised from the real
pad/track geometry with pcbnew, so the result is checked again by KiCad DRC afterwards.
"""
import heapq
import math
import os
import sys

import numpy as np
import pcbnew
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

FN, OUTFN = sys.argv[1], sys.argv[2]
FIRST = sys.argv[3].split(",") if len(sys.argv) > 3 and sys.argv[3] else []
G = 0.05                      # grid pitch, mm
CLR = 0.23                    # routing clearance (DRC netclass clearance is 0.15-0.2) + grid margin
EDGE = 0.35                   # copper-to-edge clearance used while routing
VIA_D, VIA_DRILL = 0.6, 0.3
VIA_COST = 1.6 / G            # a via costs like 1.6 mm of track
POWER = {"VBUS": 0.4, "+3V3": 0.4, "GND": 0.3}
SIG_W = 0.2

board = pcbnew.LoadBoard(FN)
mm = pcbnew.FromMM
X0, Y0 = D.X0 - 0.5, D.Y0 - 0.5
NX = int(round((D.BOARD_W + 1.0) / G)) + 1
NY = int(round((D.BOARD_H + 1.0) / G)) + 1
LAYERS = [pcbnew.F_Cu, pcbnew.B_Cu]
FREE, HARD = -1, -2


def to_cell(x, y):
    return (x - X0) / G, (y - Y0) / G


def to_mm(i, j):
    return X0 + i * G, Y0 + j * G


def new_img():
    return Image.new("1", (NX, NY), 0)


def arr(img):
    return np.array(img, dtype=bool)


own = [np.full((NY, NX), FREE, dtype=np.int32) for _ in LAYERS]

# board edge: everything outside the outline (inset by nothing) is HARD
inside = new_img()
ImageDraw.Draw(inside).rectangle([to_cell(D.X0, D.Y0), to_cell(D.X0 + D.BOARD_W, D.Y0 + D.BOARD_H)], fill=1)
inside = arr(inside)
for L in range(2):
    own[L][~inside] = HARD


def poly_cells(poly_set):
    img = new_img()
    dr = ImageDraw.Draw(img)
    for k in range(poly_set.OutlineCount()):
        ch = poly_set.Outline(k)
        pts = [to_cell(pcbnew.ToMM(ch.CPoint(i).x), pcbnew.ToMM(ch.CPoint(i).y)) for i in range(ch.PointCount())]
        if len(pts) >= 3:
            dr.polygon(pts, fill=1, outline=1)
    return arr(img)


def circle_cells(x, y, r):
    img = new_img()
    cx, cy = to_cell(x, y)
    rr = r / G
    ImageDraw.Draw(img).ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=1)
    return arr(img)


_disk_cache = {}


def disk(r):
    r = int(math.ceil(r))
    if r not in _disk_cache:
        _disk_cache[r] = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if dx * dx + dy * dy <= r * r]
    return _disk_cache[r]


def dilate(mask, r):
    out = np.zeros_like(mask)
    H, W = mask.shape
    for dx, dy in disk(r):
        xs0, xs1 = max(0, -dx), min(W, W - dx)
        ys0, ys1 = max(0, -dy), min(H, H - dy)
        out[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx] |= mask[ys0:ys1, xs0:xs1]
    return out


def line_cells(pts, w):
    """Exact-ish thick polyline: sample the centreline finely, then dilate by the half width."""
    pm = np.zeros((NY, NX), dtype=bool)
    cpts = [to_cell(*p) for p in pts]
    for a, b in zip(cpts, cpts[1:] or cpts):
        n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) * 3) + 2)
        for t in np.linspace(0, 1, n):
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            pm[int(round(y)), int(round(x))] = True
    return dilate(pm, w / 2 / G + 0.5)


# ---- pads
pad_cells = {}   # (ref, padnum, idx) -> (netcode, [mask_F, mask_B])
nets_pads = {}
for fp in board.GetFootprints():
    for idx, pad in enumerate(fp.Pads()):
        nc = pad.GetNetCode()
        masks = [None, None]
        if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            x, y = pcbnew.ToMM(pad.GetPosition())
            ds = pad.GetDrillSize()
            m = circle_cells(x, y, max(pcbnew.ToMM(ds.x), pcbnew.ToMM(ds.y)) / 2 + 0.1)
            for L in range(2):
                own[L][m] = HARD
            continue
        for L, lid in enumerate(LAYERS):
            if pad.IsOnLayer(lid):
                ps = pad.GetEffectivePolygon(lid, pcbnew.ERROR_INSIDE)
                m = poly_cells(ps)
                if pad.HasHole():
                    x, y = pcbnew.ToMM(pad.GetPosition())
                    m |= circle_cells(x, y, pcbnew.ToMM(pad.GetDrillSize().x) / 2 + 0.05)
                masks[L] = m
                own[L][m] = nc if nc > 0 else HARD
        if nc > 0:
            if fp.GetReference() == "U1" and pad.GetNumber() == "39" and \
                    any(e[0] == "U1" and e[1] == "39" for e in nets_pads.get(nc, [])):
                continue          # the module's ground pad is one pad made of many pieces + its own vias
            nets_pads.setdefault(nc, []).append((fp.GetReference(), pad.GetNumber(), pad, masks))

# ---- existing tracks/vias (e.g. module EPAD vias are pads, already covered)
for t in board.GetTracks():
    nc = t.GetNetCode()
    if t.Type() == pcbnew.PCB_VIA_T:
        x, y = pcbnew.ToMM(t.GetPosition())
        m = circle_cells(x, y, pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2)
        for L in range(2):
            own[L][m] = nc
    else:
        L = LAYERS.index(t.GetLayer())
        m = line_cells([pcbnew.ToMM(t.GetStart()), pcbnew.ToMM(t.GetEnd())], pcbnew.ToMM(t.GetWidth()))
        own[L][m] = nc

# ---- rule area (no F.Cu tracks, no vias)
rule = np.zeros((NY, NX), dtype=bool)
for z in board.Zones():
    if z.GetIsRuleArea():
        rule |= poly_cells(z.Outline())

POWER_CODES = {board.FindNet(n).GetNetCode() for n in ("VBUS", "+3V3", "GND")}


def edge_mask(clear):
    """cells closer than `clear` to the board edge (or outside)."""
    return dilate(~inside, clear / G)


def route(nc, src, dst, w):
    """A* from src cells (list of 2 masks) to dst cells. Returns list of (i,j,L) or None."""
    pw = nc in POWER_CODES

    def rr(width, clr):
        m = 0.12 if width >= VIA_D else 0.07   # vias get a bigger grid margin
        return (width / 2 + clr + m) / G - 0.5

    block = []
    vb = dilate(rule, VIA_D / 2 / G) | edge_mask(EDGE + VIA_D / 2)
    for L in range(2):
        other = (own[L] != FREE) & (own[L] != nc)
        opw = other & np.isin(own[L], list(POWER_CODES))
        if pw:
            b = dilate(other, rr(w, 0.2))
            vb |= dilate(other, rr(VIA_D, 0.2))
        else:
            b = dilate(other & ~opw, rr(w, 0.15)) | dilate(opw, rr(w, 0.2))
            vb |= dilate(other & ~opw, rr(VIA_D, 0.15)) | dilate(opw, rr(VIA_D, 0.2))
        b |= edge_mask(EDGE + w / 2)
        if L == 0:
            b |= dilate(rule, w / 2 / G)
        block.append(b)
    # never drop a via onto a pad of our own net that sits on one layer only (SMD) - fine; allow.
    starts = [(L, np.argwhere(src[L] & ~block[L])) for L in range(2) if src[L] is not None]
    tgt = [dst[L] & ~block[L] if dst[L] is not None else np.zeros((NY, NX), bool) for L in range(2)]
    tc = np.argwhere(tgt[0] | tgt[1])
    if len(tc) == 0 or all(len(s) == 0 for _, s in starts):
        return None
    tj, ti = tc.mean(axis=0)
    tj0, tj1 = tc[:, 0].min(), tc[:, 0].max()
    ti0, ti1 = tc[:, 1].min(), tc[:, 1].max()

    def h(i, j):
        dx = max(ti0 - i, 0, i - ti1)
        dy = max(tj0 - j, 0, j - tj1)
        return max(dx, dy) + 0.4142 * min(dx, dy)

    INF = 1e18
    dist = np.full((2, NY, NX), INF)
    prev = {}
    pq = []
    for L, cells in starts:
        for j, i in cells:
            dist[L, j, i] = 0
            heapq.heappush(pq, (h(i, j), 0.0, int(i), int(j), L))
    steps = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    found = None
    n = 0
    while pq:
        f, gcost, i, j, L = heapq.heappop(pq)
        if gcost > dist[L, j, i]:
            continue
        if tgt[L][j, i]:
            found = (i, j, L)
            break
        n += 1
        if n > 1_500_000:
            break
        pdir = prev.get((i, j, L))
        for dx, dy, c in steps:
            ni, nj = i + dx, j + dy
            if not (0 <= ni < NX and 0 <= nj < NY) or block[L][nj, ni]:
                continue
            cost = c * (1.35 if L == 1 else 1.0)
            if pdir is not None and pdir[3] is not None and (dx, dy) != pdir[3]:
                cost += 0.3       # bend penalty keeps traces straight
            ng = gcost + cost
            if ng < dist[L, nj, ni]:
                dist[L, nj, ni] = ng
                prev[(ni, nj, L)] = (i, j, L, (dx, dy))
                heapq.heappush(pq, (ng + h(ni, nj), ng, ni, nj, L))
        if not vb[j, i]:
            oL = 1 - L
            if not block[oL][j, i]:
                ng = gcost + VIA_COST
                if ng < dist[oL, j, i]:
                    dist[oL, j, i] = ng
                    prev[(i, j, oL)] = (i, j, L, None)
                    heapq.heappush(pq, (ng + h(i, j), ng, i, j, oL))
    if not found:
        return None
    path = [found]
    while path[-1][:3] in prev:
        pi, pj, pL, _ = prev[path[-1][:3]]
        path.append((pi, pj, pL))
    return path[::-1]


def commit(nc, path, w, tree):
    """Turn a cell path into tracks/vias, update obstacle maps and the net's tree."""
    netinfo = board.FindNet(nc)
    # split by layer, simplify collinear runs
    runs = []
    cur = [path[0]]
    for p in path[1:]:
        if p[2] != cur[-1][2]:
            runs.append(cur)
            cur = [p]
        else:
            cur.append(p)
    runs.append(cur)
    for k, run in enumerate(runs):
        L = run[0][2]
        pts = [run[0]]
        for a, b, c in zip(run, run[1:], run[2:]):
            if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
                pts.append(b)
        if len(run) > 1:
            pts.append(run[-1])
        mmpts = [to_mm(p[0], p[1]) for p in pts]
        for a, b in zip(mmpts, mmpts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
            t.SetEnd(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
            t.SetWidth(mm(w))
            t.SetLayer(LAYERS[L])
            t.SetNet(netinfo)
            board.Add(t)
        m = line_cells(mmpts, w) if len(mmpts) > 1 else circle_cells(mmpts[0][0], mmpts[0][1], w / 2)
        own[L][m] = nc
        tree[L] |= m
        if k + 1 < len(runs):
            x, y = to_mm(run[-1][0], run[-1][1])
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
            v.SetWidth(mm(VIA_D))
            v.SetDrill(mm(VIA_DRILL))
            v.SetNet(netinfo)
            board.Add(v)
            vm = circle_cells(x, y, VIA_D / 2)
            for LL in range(2):
                own[LL][vm] = nc
                tree[LL] |= vm


def pad_mask(entry):
    return [m if m is not None else np.zeros((NY, NX), bool) for m in entry[3]]


gnd = board.FindNet("GND").GetNetCode()
order = []
first = {n: k for k, n in enumerate(FIRST)}
for nc, pads in nets_pads.items():
    if len(pads) < 2:
        continue
    name = board.FindNet(nc).GetNetname()
    xs = [pcbnew.ToMM(p[2].GetPosition()) for p in pads]
    span = max(x for x, _ in xs) - min(x for x, _ in xs) + max(y for _, y in xs) - min(y for _, y in xs)
    prio = 0 if name in POWER else (1 if "USB" in name else 2)
    if nc == gnd:
        prio = 50          # ground last: pours do most of the work, tracks guarantee connectivity
    if name in first and nc != gnd:
        prio = -10 + first[name] * 0.01
    order.append((prio, span, nc, name))
order.sort()

failed = []
for prio, span, nc, name in order:
    w = POWER.get(name, SIG_W)
    pads = nets_pads[nc]
    # merge pads that share position (stacked pads)
    tree = pad_mask(pads[0])
    tree = [m.copy() for m in tree]
    done = {0}
    while len(done) < len(pads):
        # nearest unconnected pad to any connected pad
        best = None
        for k, p in enumerate(pads):
            if k in done:
                continue
            px, py = pcbnew.ToMM(p[2].GetPosition())
            dmin = min(math.hypot(px - pcbnew.ToMM(pads[d][2].GetPosition())[0],
                                  py - pcbnew.ToMM(pads[d][2].GetPosition())[1]) for d in done)
            if best is None or dmin < best[0]:
                best = (dmin, k)
        k = best[1]
        dst = pad_mask(pads[k])
        if any((tree[L] & dst[L]).any() for L in range(2)):
            done.add(k)
            continue
        path = route(nc, tree, dst, w)
        if path is None and w > SIG_W:
            path = route(nc, tree, dst, 0.25)
            w2 = 0.25
        else:
            w2 = w
        if path is None:
            failed.append((name, pads[k][0], pads[k][1]))
            print("FAILED", name, pads[k][0], pads[k][1], flush=True)
        else:
            commit(nc, path, w2, tree)
            print("routed", name, "->", pads[k][0], pads[k][1], "len", len(path), flush=True)
        for L in range(2):
            tree[L] |= dst[L]
        done.add(k)

pcbnew.SaveBoard(OUTFN, board)
print("FAILED_TOTAL", len([f for f in failed if f[0] != "GND"]), failed)

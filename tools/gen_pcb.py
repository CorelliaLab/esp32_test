"""Build the PCB from the schematic netlist + design.py placement (runs inside the KiCad 9 container).

  python3 gen_pcb.py place  <hw dir>   -> esp32_min.kicad_pcb (placed, unrouted) + esp32_min.dsn
  python3 gen_pcb.py finish <hw dir>   -> imports esp32_min.ses, adds GND pours, fills zones, saves
"""
import os
import sys
import xml.etree.ElementTree as ET

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

MODE, HW = sys.argv[1], os.path.abspath(sys.argv[2])
PCB_FN = os.path.join(HW, D.PROJECT + ".kicad_pcb")
FPDIR = "/usr/share/kicad/footprints"
mm = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def seg(board, layer, a, b, w=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(V(*a))
    s.SetEnd(V(*b))
    s.SetLayer(layer)
    s.SetWidth(mm(w))
    board.Add(s)


def arc(board, layer, center, start, angle_deg, w=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_ARC)
    s.SetCenter(V(*center))
    s.SetStart(V(*start))
    s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(angle_deg, pcbnew.DEGREES_T))
    s.SetLayer(layer)
    s.SetWidth(mm(w))
    board.Add(s)


def text(board, layer, s, x, y, size=1.0, thick=0.15, mirror=False, bold=False, just=0):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(V(x, y))
    t.SetLayer(layer)
    t.SetTextSize(V(size, size))
    t.SetTextThickness(mm(thick))
    if mirror:
        t.SetMirrored(True)
    if just:
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT if just < 0 else pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    board.Add(t)
    return t


def zone(board, layer, net, pts, rule=False, prio=0):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in pts:
        ol.Append(mm(x), mm(y))
    if rule:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowCopperPour(False)
        z.SetDoNotAllowFootprints(False)
        z.SetZoneName("no top-layer tracks under ESP32 module")
    else:
        z.SetNet(net)
        z.SetAssignedPriority(prio)
        z.SetLocalClearance(mm(0.25))
        z.SetMinThickness(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL)
        z.SetThermalReliefGap(mm(0.3))
        z.SetThermalReliefSpokeWidth(mm(0.4))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    board.Add(z)
    return z


def board_outline(board):
    x0, y0, x1, y1, r = D.X0, D.Y0, D.X0 + D.BOARD_W, D.Y0 + D.BOARD_H, 1.0
    L = pcbnew.Edge_Cuts
    seg(board, L, (x0 + r, y0), (x1 - r, y0))
    seg(board, L, (x1, y0 + r), (x1, y1 - r))
    seg(board, L, (x1 - r, y1), (x0 + r, y1))
    seg(board, L, (x0, y1 - r), (x0, y0 + r))
    arc(board, L, (x1 - r, y0 + r), (x1 - r, y0), 90)
    arc(board, L, (x1 - r, y1 - r), (x1, y1 - r), 90)
    arc(board, L, (x0 + r, y1 - r), (x0 + r, y1), 90)
    arc(board, L, (x0 + r, y0 + r), (x0, y0 + r), 90)


def place():
    xml = ET.parse(os.path.join(HW, "netlist.xml")).getroot()
    board = pcbnew.NewBoard(PCB_FN)
    ds = board.GetDesignSettings()
    board.SetCopperLayerCount(2)
    ds.SetBoardThickness(mm(1.6))
    ds.m_TrackMinWidth = mm(0.15)
    ds.m_MinThroughDrill = mm(0.2)
    ds.m_MinClearance = mm(0.15)
    ds.m_CopperEdgeClearance = mm(0.3)
    ds.m_SolderMaskMinWidth = mm(0)
    tb = board.GetTitleBlock()
    tb.SetTitle(D.TITLE)
    tb.SetRevision(D.REV)
    tb.SetDate(D.DATE)
    tb.SetCompany("CorelliaLab")
    board_outline(board)

    # nets
    nets = {}
    padnet = {}
    for n in xml.iter("net"):
        name = n.get("name")
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        nets[name] = ni
        for node in n.iter("node"):
            padnet[(node.get("ref"), node.get("pin"))] = name

    comps = {c.get("ref"): c for c in xml.iter("comp")}
    for ref, c in comps.items():
        fpid = c.find("footprint").text
        lib, name = fpid.split(":")
        fp = pcbnew.FootprintLoad(os.path.join(FPDIR, lib + ".pretty"), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c.find("value").text)
        tstamp = c.find("tstamps").text.strip()
        fp.SetPath(pcbnew.KIID_PATH("/" + tstamp))
        fp.SetSheetname("/")
        fp.SetSheetfile(D.PROJECT + ".kicad_sch")
        for f in c.iter("field"):
            if f.get("name") in ("MPN", "Description"):
                fp.SetField(f.get("name"), f.text or "")
                fld = fp.GetFieldByName(f.get("name"))
                if fld:
                    fld.SetVisible(False)
                    fld.SetLayer(pcbnew.F_Fab)
        x, y, rot, side = D.PCB[ref]
        board.Add(fp)
        fp.SetPosition(V(x, y))
        fp.SetOrientationDegrees(rot)
        if side == "B":
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        for pad in fp.Pads():
            key = (ref, pad.GetNumber())
            if key in padnet:
                pad.SetNet(nets[padnet[key]])
        # reference designators live on the fab layer (assembly drawing); silk stays clean
        fp.Reference().SetLayer(pcbnew.F_Fab if side == "F" else pcbnew.B_Fab)
        fp.Reference().SetVisible(False)
        fp.Value().SetLayer(pcbnew.F_Fab)
        fp.Value().SetVisible(False)

    # keep top-layer tracks out from under the module (between its pad rows)
    ux, uy = D.PCB["U1"][0], D.PCB["U1"][1]
    zone(board, pcbnew.F_Cu, None, [(ux - 7.6, uy - 4.6), (ux + 7.6, uy - 4.6), (ux + 7.6, uy + 11.4),
                                     (ux - 7.6, uy + 11.4)], rule=True)

    # silkscreen
    F, B = pcbnew.F_SilkS, pcbnew.B_SilkS
    text(board, F, "EN", 109.6, 144.9, 0.9, 0.15)
    text(board, F, "BOOT", 125.0, 144.9, 0.9, 0.15)
    text(board, F, "PWR", 118.8, 123.6, 0.8, 0.13)
    j2 = ["5V", "GND", "3V3", "EN", "36", "39", "34", "35", "32", "33", "25", "26", "27", "14"]
    j3 = ["GND", "23", "22", "TX", "RX", "21", "19", "18", "5", "17", "16", "4", "2", "13"]
    for i, (a, b) in enumerate(zip(j2, j3)):
        y = D.HDR_Y + 2.54 * i
        text(board, B, a, D.X0 + 3.6, y, 0.8, 0.13, mirror=True, just=1)
        text(board, B, b, D.X0 + D.BOARD_W - 3.6, y, 0.8, 0.13, mirror=True, just=-1)
    text(board, B, "ESP32 minimal board", 117.78, 128.0, 1.0, 0.15, mirror=True)
    text(board, B, "rev A  2026-12", 117.78, 130.0, 0.8, 0.13, mirror=True)
    text(board, B, "github.com/CorelliaLab/esp32_test", 117.78, 132.0, 0.8, 0.12, mirror=True)
    pcbnew.SaveBoard(PCB_FN, board)
    pcbnew.ExportSpecctraDSN(board, os.path.join(HW, D.PROJECT + ".dsn"))
    print("placed", len(comps), "footprints")


def _blocked(board, gnd_code, rules, x, y, r):
    pos = V(x, y)
    if not (D.X0 + 0.9 < x < D.X0 + D.BOARD_W - 0.9 and D.Y0 + 0.9 < y < D.Y0 + D.BOARD_H - 0.9):
        return True
    for z in rules:
        if z.Outline().Contains(pos):
            return True
    acc = mm(r)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() == gnd_code and pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                continue
            if pad.HitTest(pos, acc + (mm(0.25) if pad.HasHole() else 0)):
                return True
    for t in board.GetTracks():
        if t.GetNetCode() == gnd_code and t.Type() == pcbnew.PCB_VIA_T:
            if t.HitTest(pos, mm(r + 0.35)):
                return True
            continue
        if t.GetNetCode() == gnd_code:
            continue
        if t.HitTest(pos, acc):
            return True
    return False


def _via(board, net, x, y):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(V(x, y))
    v.SetWidth(mm(0.6))
    v.SetDrill(mm(0.3))
    v.SetNet(net)
    board.Add(v)
    return v


def _track(board, net, a, b, w=0.4):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(a)
    t.SetEnd(V(*b))
    t.SetWidth(mm(w))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNet(net)
    board.Add(t)


def finish():
    import math
    board = pcbnew.LoadBoard(PCB_FN)
    ses = os.path.join(HW, D.PROJECT + ".ses")
    if os.path.exists(ses):
        print("ses import", pcbnew.ImportSpecctraSES(board, ses))
    gnd = board.FindNet("GND")
    gc = gnd.GetNetCode()
    rules = [z for z in board.Zones() if z.GetIsRuleArea()]
    # 1) a GND via next to every top-side SMD GND pad
    added = 0
    for fp in board.GetFootprints():
        if fp.GetReference() == "U1":
            pads = [p for p in fp.Pads() if p.GetNumber() in ("1", "15", "38")]
        else:
            pads = [p for p in fp.Pads() if p.GetNetCode() == gc and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
        for pad in pads:
            px, py = pcbnew.ToMM(pad.GetPosition())
            sz = pad.GetBoundingBox()
            half = max(pcbnew.ToMM(sz.GetWidth()), pcbnew.ToMM(sz.GetHeight())) / 2
            cx, cy = pcbnew.ToMM(fp.GetPosition())
            base = math.atan2(py - cy, px - cx) if (abs(px - cx) + abs(py - cy)) > 0.1 else 0
            done = False
            for dist in (half + 0.6, half + 0.9, half + 1.3):
                for k in range(16):
                    a = base + (k // 2 + 1) // 1 * (1 if k % 2 else -1) * math.pi / 8 if k else base
                    vx, vy = px + dist * math.cos(a), py + dist * math.sin(a)
                    if _blocked(board, gc, rules, vx, vy, 0.3 + 0.2):
                        continue
                    # path from pad edge to via must clear other copper
                    n = 8
                    if any(_blocked(board, gc, [], px + (vx - px) * t / n, py + (vy - py) * t / n, 0.2 + 0.2)
                           for t in range(2, n)):
                        continue
                    _via(board, gnd, vx, vy)
                    _track(board, gnd, pad.GetPosition(), (vx, vy))
                    added += 1
                    done = True
                    break
                if done:
                    break
            if not done:
                print("no via for", fp.GetReference(), pad.GetNumber())
    # 2) stitching grid
    st = 0
    y = D.Y0 + 1.6
    while y < D.Y0 + D.BOARD_H - 1.0:
        x = D.X0 + 1.6
        while x < D.X0 + D.BOARD_W - 1.0:
            if not _blocked(board, gc, rules, x, y, 0.3 + 0.45):
                _via(board, gnd, x, y)
                st += 1
            x += 2.6
        y += 2.6
    print("gnd vias", added, "stitch", st)
    x0, y0, x1, y1 = D.X0, D.Y0, D.X0 + D.BOARD_W, D.Y0 + D.BOARD_H
    pts = [(x0 - 1, y0 - 1), (x1 + 1, y0 - 1), (x1 + 1, y1 + 1), (x0 - 1, y1 + 1)]
    for L in (pcbnew.F_Cu, pcbnew.B_Cu):
        zone(board, L, gnd, pts)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    zF = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetLayer() == pcbnew.F_Cu][0]
    zB = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetLayer() == pcbnew.B_Cu][0]
    # drop GND vias that do not land in copper on both layers (no pad/track of their own)
    removed = 0
    for t in list(board.GetTracks()):
        if t.Type() == pcbnew.PCB_VIA_T and t.GetNetCode() == gc:
            p = t.GetPosition()
            onF = zF.HitTestFilledArea(pcbnew.F_Cu, p)
            onB = zB.HitTestFilledArea(pcbnew.B_Cu, p)
            attached = any(tr.Type() != pcbnew.PCB_VIA_T and tr.GetNetCode() == gc and
                           (tr.GetStart() == p or tr.GetEnd() == p) for tr in board.GetTracks())
            if not onB or (not onF and not attached):
                board.Remove(t)
                removed += 1
    # join pour islands: graph of filled polygons (F and B) linked by GND vias / THT pads
    added = 0
    for it in range(6):
        filler.Fill(board.Zones())
        polys = []
        for L, zz in ((pcbnew.F_Cu, zF), (pcbnew.B_Cu, zB)):
            fl = zz.GetFilledPolysList(L)
            for k in range(fl.OutlineCount()):
                polys.append((L, fl.Outline(k)))
        links = [t.GetPosition() for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T and t.GetNetCode() == gc]
        links += [pad.GetPosition() for f2 in board.GetFootprints() for pad in f2.Pads()
                  if pad.GetNetCode() == gc and pad.HasHole()]
        parent = list(range(len(polys)))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for p in links:
            ids = [k for k, (L, ol) in enumerate(polys) if ol.PointInside(p)]
            for a in ids[1:]:
                parent[find(a)] = find(ids[0])
        comps = {}
        for k in range(len(polys)):
            comps.setdefault(find(k), []).append(k)
        main = max(comps.values(), key=lambda ks: sum(abs(polys[k][1].Area()) for k in ks))
        others = [ks for ks in comps.values() if ks is not main]
        if not others:
            break
        progress = False
        for ks in others:
            done = False
            for k in ks:
                L, ol = polys[k]
                bb = ol.BBox()
                step = mm(0.2)
                yy = bb.GetTop()
                while yy < bb.GetBottom() and not done:
                    xx = bb.GetLeft()
                    while xx < bb.GetRight():
                        pt = pcbnew.VECTOR2I(xx, yy)
                        if ol.PointInside(pt) and ol.SquaredDistance(pt) > mm(0.32) ** 2:
                            tgt = [m for m in main if polys[m][0] != L and polys[m][1].PointInside(pt)
                                   and polys[m][1].SquaredDistance(pt) > mm(0.32) ** 2]
                            if tgt and not _blocked(board, gc, rules, pcbnew.ToMM(xx), pcbnew.ToMM(yy), 0.3 + 0.25):
                                _via(board, gnd, pcbnew.ToMM(xx), pcbnew.ToMM(yy))
                                added += 1
                                done = progress = True
                                break
                        xx += step
                    yy += step
                if done:
                    break
            if not done:
                print("could not join island of", len(ks), "polygons", [polys[k][0] for k in ks])
        if not progress:
            break
    print("removed dangling vias", removed, "island vias", added)
    filler.Fill(board.Zones())
    pcbnew.SaveBoard(PCB_FN, board)
    print("finished")


def annotate():
    """Fabrication dimensions on Dwgs.User (idempotent: removes earlier dims first)."""
    board = pcbnew.LoadBoard(PCB_FN)
    for d in [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Dwgs_User]:
        board.Remove(d)
    x0, y0, x1, y1 = D.X0, D.Y0, D.X0 + D.BOARD_W, D.Y0 + D.BOARD_H

    def dim(a, b, h):
        d = pcbnew.PCB_DIM_ALIGNED(board)
        d.SetLayer(pcbnew.Dwgs_User)
        d.SetStart(V(*a))
        d.SetEnd(V(*b))
        d.SetHeight(mm(h))
        d.SetUnitsMode(pcbnew.DIM_UNITS_MODE_MM)
        d.SetPrecision(pcbnew.DIM_PRECISION_X_XX)
        d.SetLineThickness(mm(0.1))
        d.SetTextSize(V(1.0, 1.0))
        d.SetTextThickness(mm(0.15))
        d.SetArrowLength(mm(1.0))
        d.SetExtensionOffset(mm(0.5))
        board.Add(d)
        d.Update()

    dim((x0, y1), (x1, y1), 5.0)                        # overall width (below)
    dim((x1, y0), (x1, y1), -5.0)                       # overall height (right)
    j2 = D.PCB["J2"]; j3 = D.PCB["J3"]
    dim((j2[0], j2[1]), (j3[0], j3[1]), -13.0)         # header row spacing (above)
    mod_top = D.MOD_Y - 12.75
    dim((x0, mod_top), (x0, y0), -4.0)                  # antenna overhang (left)
    dim((j2[0], j2[1]), (j2[0], j2[1] + 13 * 2.54), 6.5)   # header pin 1 to pin 14
    pcbnew.SaveBoard(PCB_FN, board)
    print("annotated")


{"place": place, "finish": finish, "annotate": annotate}[MODE]()

"""Generate the KiCad 9 schematic, project-local symbol library and project files
from design.py. Usage: python3 gen_sch.py <kicad symbol dir> <out dir>"""
import json
import math
import os
import sys
import uuid as _uuid

sys.path.insert(0, os.path.dirname(__file__))
import design as D
from sexp import Sym, dump, find, find1, parse

LIBDIR, OUT = sys.argv[1], sys.argv[2]
NS = _uuid.UUID("6f1c3a52-6b0e-4c55-9a51-3f7a2b8e9c10")
_uc = {}


def uid(key):
    """Deterministic UUIDs so regenerating keeps PCB links stable."""
    return str(_uuid.uuid5(NS, key))


ROOT = uid("root")
GRID = 1.27


def g(v):
    return round(round(v / GRID) * GRID, 4)


# ---------------------------------------------------------------- symbols
_libs = {}


def lib(name):
    if name not in _libs:
        _libs[name] = parse(open(os.path.join(LIBDIR, name + ".kicad_sym")).read())
    return _libs[name]


def raw_symbol(libname, name):
    for s in find(lib(libname), "symbol"):
        if s[1] == name:
            return s
    raise KeyError((libname, name))


def flat_symbol(libname, name):
    """Return a flattened copy of a library symbol (resolving `extends`)."""
    s = raw_symbol(libname, name)
    ext = find1(s, "extends")
    if not ext:
        return json.loads(json.dumps(s)), s
    parent, _ = flat_symbol(libname, ext[1])
    out = [Sym("symbol"), name]
    child_props = find(s, "property")
    for item in parent[2:]:
        if isinstance(item, list) and item[0] == "property":
            continue
        if isinstance(item, list) and item[0] == "symbol":
            continue
        out.append(item)
    out += [p for p in child_props]
    for item in parent[2:]:
        if isinstance(item, list) and item[0] == "symbol":
            sub = list(item)
            sub[1] = name + sub[1][len(parent[1]):]
            out.append(sub)
    return out, s


def restore_syms(e):
    """json round trip loses Sym type; restore atoms for first elements / known keywords."""
    if isinstance(e, list):
        return [restore_syms(x) if isinstance(x, list) else x for x in e]
    return e


KEYWORDS = {"yes", "no", "hide", "input", "output", "bidirectional", "tri_state", "passive", "free",
            "unspecified", "power_in", "power_out", "open_collector", "open_emitter", "no_connect",
            "line", "inverted", "clock", "inverted_clock", "input_low", "clock_low", "output_low",
            "edge_clock_high", "non_logic", "none", "outline", "background", "color", "default",
            "solid", "dash", "dot", "dash_dot", "left", "right", "top", "bottom", "mirror", "bold",
            "italic", "power", "local", "global"}


def symify(e):
    if isinstance(e, list):
        out = []
        for i, x in enumerate(e):
            if isinstance(x, list):
                out.append(symify(x))
            elif isinstance(x, str) and not isinstance(x, Sym) and (i == 0 or x in KEYWORDS) and not _was_quoted(e, i):
                out.append(Sym(x))
            else:
                out.append(x)
        return out
    return e


def _was_quoted(e, i):
    # property names/values etc. are strings at index>=1 of these heads
    head = e[0]
    if i == 0:
        return False
    if head in ("property", "symbol", "name", "number", "extends", "text", "lib_id", "generator",
                "generator_version", "uuid", "reference", "page", "path", "project", "type") and i in (1, 2):
        if head == "type" and e[i] in KEYWORDS:
            return False
        return True
    return False


def deep_copy_sym(e):
    if isinstance(e, list):
        return [deep_copy_sym(x) for x in e]
    return e


def get_symbol(libname, name):
    """Flattened symbol, keeping Sym atoms intact."""
    s = raw_symbol(libname, name)
    ext = find1(s, "extends")
    if not ext:
        return deep_copy_sym(s)
    parent = get_symbol(libname, ext[1])
    out = [Sym("symbol"), name]
    for item in parent[2:]:
        if isinstance(item, list) and item[0] in ("property", "symbol", "embedded_fonts"):
            continue
        out.append(item)
    out += [deep_copy_sym(p) for p in find(s, "property")]
    for item in parent[2:]:
        if isinstance(item, list) and item[0] == "symbol":
            sub = deep_copy_sym(item)
            sub[1] = name + sub[1][len(parent[1]):]
            out.append(sub)
    fonts = find1(parent, "embedded_fonts")
    if fonts:
        out.append(fonts)
    return out


def pins_of(symexpr):
    pins = []
    for sub in find(symexpr, "symbol"):
        unit = int(sub[1].split("_")[-2])
        if unit not in (0, 1):
            continue
        for p in find(sub, "pin"):
            at = find1(p, "at")
            name = find1(p, "name")[1]
            num = find1(p, "number")[1]
            hidden = Sym("hide") in p or any(isinstance(x, list) and x[0] == "hide" and x[1] == "yes" for x in p)
            pins.append(dict(type=str(p[1]), x=float(at[1]), y=float(at[2]), a=int(float(at[3])),
                             name=name, num=num, hidden=hidden))
    return pins


# local library: CH340C with V3 as power_in (it is tied to VCC at 3.3 V; library marks it power_out,
# which would clash with the regulator output on the +3V3 net)
local_syms = {}
ch = get_symbol("Interface_USB", "CH340C")
for sub in find(ch, "symbol"):
    for p in find(sub, "pin"):
        if find1(p, "number")[1] == "4":
            p[1] = Sym("power_in")
local_syms["CH340C"] = ch
local_syms["MMBT3904"] = get_symbol("Transistor_BJT", "MMBT3904")


def symbol_for(libname, name):
    if libname == "esp32_min":
        return local_syms[name]
    return get_symbol(libname, name)


# ---------------------------------------------------------------- geometry
def xform(px, py, rot):
    """library coords (y up) -> sheet offset (y down) for rotation rot (deg, CCW)."""
    x, y = px, -py
    for _ in range((rot // 90) % 4):
        x, y = y, -x
    return x, y


def outward(a, rot):
    ang = math.radians(a + 180)
    dx, dy = math.cos(ang), -math.sin(ang)
    for _ in range((rot // 90) % 4):
        dx, dy = dy, -dx
    return round(dx), round(dy)


items = []           # schematic body items
lib_symbols = {}     # lib_id -> expr
pwr_count = [0]


def eff(size=1.27, justify=None, hide=False, bold=False):
    font = [Sym("font"), [Sym("size"), size, size]]
    if bold:
        font.append([Sym("bold"), Sym("yes")])
    e = [Sym("effects"), font]
    if justify:
        e.append([Sym("justify")] + [Sym(j) for j in justify])
    if hide:
        e.append([Sym("hide"), Sym("yes")])
    return e


def register(libname, name):
    lid = "%s:%s" % (libname, name)
    if lid not in lib_symbols:
        s = symbol_for(libname, name)
        s = deep_copy_sym(s)
        s[1] = lid
        lib_symbols[lid] = s
    return lid


def wire(x1, y1, x2, y2):
    items.append([Sym("wire"), [Sym("pts"), [Sym("xy"), g(x1), g(y1)], [Sym("xy"), g(x2), g(y2)]],
                  [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
                  [Sym("uuid"), uid("w%d" % len(items))]])


def label(net, x, y, dx, dy):
    ang = {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[(dx, dy)]
    just = ["left", "bottom"] if ang in (0, 90) else ["right", "bottom"]
    items.append([Sym("label"), net, [Sym("at"), g(x), g(y), ang], eff(1.27, just),
                  [Sym("uuid"), uid("l%d" % len(items))]])


def noconn(x, y):
    items.append([Sym("no_connect"), [Sym("at"), g(x), g(y)], [Sym("uuid"), uid("nc%d" % len(items))]])


def place(libname, name, ref, value, x, y, rot=0, fp="", extra_props=(), in_bom=True, key=None, ref_at=None,
          val_at=None, hide_ref=False, power=False):
    lid = register(libname, name)
    key = key or ref
    s = [Sym("symbol"), [Sym("lib_id"), lid], [Sym("at"), g(x), g(y), rot], [Sym("unit"), 1],
         [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes" if in_bom else "no")],
         [Sym("on_board"), Sym("yes" if in_bom else "no")], [Sym("dnp"), Sym("no")],
         [Sym("uuid"), uid("sym:" + key)]]
    ra = ref_at or (x + 2.54, y - 2.54)
    va = val_at or (x + 2.54, y + 2.54)
    fa = rot % 180
    s.append([Sym("property"), "Reference", ref, [Sym("at"), ra[0], ra[1], fa],
              eff(1.27, ["left"], hide=hide_ref)])
    s.append([Sym("property"), "Value", value, [Sym("at"), va[0], va[1], fa], eff(1.27, ["left"])])
    s.append([Sym("property"), "Footprint", fp, [Sym("at"), x, y, 0], eff(1.27, hide=True)])
    s.append([Sym("property"), "Datasheet", "", [Sym("at"), x, y, 0], eff(1.27, hide=True)])
    for k, v in extra_props:
        s.append([Sym("property"), k, v, [Sym("at"), x, y, 0], eff(1.27, hide=True)])
    for p in pins_of(lib_symbols[lid]):
        s.append([Sym("pin"), p["num"], [Sym("uuid"), uid("pin:%s:%s" % (key, p["num"]))]])
    s.append([Sym("instances"), [Sym("project"), D.PROJECT,
                                 [Sym("path"), "/" + ROOT, [Sym("reference"), ref], [Sym("unit"), 1]]]])
    items.append(s)
    return lid


def power_sym(net, x, y, direction):
    """Place a power symbol whose pin is at (x,y) and body points along direction."""
    pwr_count[0] += 1
    ref = "#PWR%02d" % pwr_count[0]
    name = {"GND": "GND", "+3V3": "+3V3", "VBUS": "VBUS"}[net]
    vj = None
    if net == "GND":
        rot = {(0, 1): 0, (1, 0): 90, (0, -1): 180, (-1, 0): 270}[direction]
        va = (x, y + 5.08) if direction == (0, 1) else (x, y - 3.5)
    else:
        rot = {(0, -1): 0, (-1, 0): 90, (0, 1): 180, (1, 0): 270}[direction]
        va = (x, y - 3.81) if direction == (0, -1) else (x, y + 4.5)
    if direction[1] == 0:
        va = (x + direction[0] * (3.2 if net == "GND" else 4.6), y - 0.4)
        vj = ["right", "bottom"] if direction[0] < 0 else ["left", "bottom"]
    lid = register("power", name)
    s = [Sym("symbol"), [Sym("lib_id"), lid], [Sym("at"), g(x), g(y), rot], [Sym("unit"), 1],
         [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes")], [Sym("on_board"), Sym("yes")],
         [Sym("dnp"), Sym("no")], [Sym("uuid"), uid("pwr:" + ref)],
         [Sym("property"), "Reference", ref, [Sym("at"), x, y + 6, 0], eff(1.27, hide=True)],
         [Sym("property"), "Value", net, [Sym("at"), va[0], va[1], rot % 180], eff(1.27, vj)],
         [Sym("property"), "Footprint", "", [Sym("at"), x, y, 0], eff(1.27, hide=True)],
         [Sym("property"), "Datasheet", "", [Sym("at"), x, y, 0], eff(1.27, hide=True)],
         [Sym("pin"), "1", [Sym("uuid"), uid("pwrpin:" + ref)]],
         [Sym("instances"), [Sym("project"), D.PROJECT,
                             [Sym("path"), "/" + ROOT, [Sym("reference"), ref], [Sym("unit"), 1]]]]]
    items.append(s)


def pwr_flag(net, x, y):
    pwr_count[0] += 1
    ref = "#FLG%02d" % pwr_count[0]
    lid = register("power", "PWR_FLAG")
    rot = 0 if net == "GND" else 180
    s = [Sym("symbol"), [Sym("lib_id"), lid], [Sym("at"), g(x), g(y), rot], [Sym("unit"), 1],
         [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes")], [Sym("on_board"), Sym("yes")],
         [Sym("dnp"), Sym("no")], [Sym("uuid"), uid("flg:" + ref)],
         [Sym("property"), "Reference", ref, [Sym("at"), x, y, 0], eff(1.27, hide=True)],
         [Sym("property"), "Value", "PWR_FLAG", [Sym("at"), x + (1.5 if net == "GND" else 1.5), y - 4 if net == "GND" else y + 4, 0], eff(1.27, ["left"])],
         [Sym("property"), "Footprint", "", [Sym("at"), x, y, 0], eff(1.27, hide=True)],
         [Sym("property"), "Datasheet", "", [Sym("at"), x, y, 0], eff(1.27, hide=True)],
         [Sym("pin"), "1", [Sym("uuid"), uid("flgpin:" + ref)]],
         [Sym("instances"), [Sym("project"), D.PROJECT,
                             [Sym("path"), "/" + ROOT, [Sym("reference"), ref], [Sym("unit"), 1]]]]]
    items.append(s)
    if net == "GND":
        wire(x, y, x, y + 5.08)
        power_sym("GND", x, y + 5.08, (0, 1))
    else:
        wire(x, y, x, y - 5.08)
        power_sym(net, x, y - 5.08, (0, -1))


# ---------------------------------------------------------------- build
direct = {}
for a, b in D.DIRECT:
    direct[a] = b
    direct[b] = a

pin_world = {}
STUB = 2.54
for ref, p in D.PARTS.items():
    libname, name = p["sym"]
    x, y, rot = D.SCH[ref]
    lid = register(libname, name)
    pins = pins_of(lib_symbols[lid])
    # label positions for 2-pin parts: put ref/value to the right
    if len(pins) <= 3 and libname == "Device":
        ref_at = (x + 2.54, y - 1.27) if rot == 0 else (x - 2.54, y - 3.81)
        val_at = (x + 2.54, y + 1.27) if rot == 0 else (x - 2.54, y + 3.81)
        if rot:
            ref_at, val_at = (x + 1.27, y - 5.08), (x + 1.27, y + 5.08)
    elif name in ("SW_Push",):
        ref_at, val_at = (x + 3.81, y - 1.27), (x + 3.81, y + 1.27)
    elif name == "MMBT3904":
        ref_at, val_at = (x + 5.08, y - 1.27), (x + 5.08, y + 1.27)
    elif libname == "Connector_Generic":
        ref_at, val_at = (x - 1.27, y - 20.32), (x - 1.27, y + 22.86)
    else:
        top = max(pp["y"] for pp in pins)
        bot = min(pp["y"] for pp in pins)
        ref_at = (x + 3.81, y - top - 2.54)
        val_at = (x + 3.81, y - bot + 2.54)
        if ref == "J1":
            ref_at, val_at = (x - 7.62, y - 26.67), (x - 7.62, y - 24.13)
        if ref == "U2":
            ref_at, val_at = (x - 3.81, y - 6.35), (x + 2.54, y + 5.08)
    place(libname, name, ref, p["value"], x, y, rot, p["fp"],
          extra_props=[("MPN", p["mpn"]), ("Description", p.get("desc", ""))], ref_at=ref_at, val_at=val_at)
    # resolve stacked pins
    bypos = {}
    for pp in pins:
        bypos.setdefault((pp["x"], pp["y"]), []).append(pp)
    for (px, py), group in bypos.items():
        if all(pp["type"] == "no_connect" for pp in group):
            continue
        nets = {p["nets"][pp["num"]] for pp in group if pp["num"] in p["nets"]}
        nums = [pp["num"] for pp in group]
        if not any(n in p["nets"] for n in nums):
            raise SystemExit("unmapped pin %s %s" % (ref, nums))
        assert len(nets) == 1, (ref, nums, nets)
        net = nets.pop()
        for n in nums:
            p["nets"][n] = net
        ox, oy = xform(px, py, rot)
        wx, wy = x + ox, y + oy
        pin_world[(ref, nums[0])] = (wx, wy, outward(group[0]["a"], rot), net)
        for n in nums[1:]:
            pin_world[(ref, n)] = pin_world[(ref, nums[0])]

done_direct = set()
for (ref, num), (wx, wy, (dx, dy), net) in sorted(pin_world.items()):
    if (ref, num) in done_direct:
        continue
    if net is None:
        noconn(wx, wy)
        continue
    if (ref, num) in direct:
        o = direct[(ref, num)]
        ox, oy, _, onet = pin_world[o]
        assert onet == net
        wire(wx, wy, ox, oy)
        done_direct.add(o)
        done_direct.add((ref, num))
        if net != "LED_A":
            continue
        continue
    ex, ey = wx + dx * STUB, wy + dy * STUB
    if ref == "U3" and num == "4":     # V3 joins VCC with a short bridge
        wire(wx, wy, ex, ey)
        vx, vy, _, _ = pin_world[("U3", "16")]
        wire(ex, ey, vx, vy + dy * STUB)
        continue
    wire(wx, wy, ex, ey)
    if net in D.POWER_NETS and dy == 0 and ref not in ("U2", "J1"):
        power_sym(net, ex, ey, (dx, dy))
    elif net in D.POWER_NETS:
        if net == "GND":
            if dy == 0:
                wire(ex, ey, ex, ey + STUB)
                power_sym("GND", ex, ey + STUB, (0, 1))
            else:
                power_sym("GND", ex, ey, (dx, dy))
        else:
            if dy == 0:
                wire(ex, ey, ex, ey - STUB)
                power_sym(net, ex, ey - STUB, (0, -1))
            else:
                power_sym(net, ex, ey, (dx, dy))
    else:
        label(net, ex, ey, dx, dy)

# power flags
pwr_flag("VBUS", 172.72, 101.6)
pwr_flag("GND", 185.42, 101.6)

# block frames + titles + notes
for (x1, y1), (x2, y2), title in D.BLOCKS:
    items.append([Sym("rectangle"), [Sym("start"), x1, y1], [Sym("end"), x2, y2],
                  [Sym("stroke"), [Sym("width"), 0.254], [Sym("type"), Sym("dash")], [Sym("color"), 72, 72, 72, 1]],
                  [Sym("fill"), [Sym("type"), Sym("none")]], [Sym("uuid"), uid("rect" + title)]])
    items.append([Sym("text"), title, [Sym("exclude_from_sim"), Sym("no")], [Sym("at"), x1 + 2.54, y1 + 5.08, 0],
                  eff(2.54, ["left", "bottom"], bold=True), [Sym("uuid"), uid("title" + title)]])
for (x, y), t in D.NOTES:
    items.append([Sym("text"), t, [Sym("exclude_from_sim"), Sym("no")], [Sym("at"), x, y, 0],
                  eff(1.524, ["left", "bottom"]), [Sym("uuid"), uid("note" + t)]])

sch = [Sym("kicad_sch"), [Sym("version"), 20250114], [Sym("generator"), "eeschema"],
       [Sym("generator_version"), "9.0"], [Sym("uuid"), ROOT], [Sym("paper"), "A3"],
       [Sym("title_block"), [Sym("title"), D.TITLE], [Sym("date"), D.DATE], [Sym("rev"), D.REV],
        [Sym("company"), "CorelliaLab"], [Sym("comment"), 1, "ESP32-WROOM-32E + CH340C + AMS1117, USB-C"],
        [Sym("comment"), 2, "Per Espressif ESP32 Hardware Design Guidelines and ESP32-WROOM-32E datasheet"]],
       [Sym("lib_symbols")] + list(lib_symbols.values())]
sch += items
sch += [[Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]],
        [Sym("embedded_fonts"), Sym("no")]]

os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, D.PROJECT + ".kicad_sch"), "w").write(dump(sch) + "\n")

# project-local symbol library
loc = [Sym("kicad_symbol_lib"), [Sym("version"), 20241209], [Sym("generator"), "kicad_symbol_editor"],
       [Sym("generator_version"), "9.0"]] + [deep_copy_sym(s) for s in local_syms.values()]
open(os.path.join(OUT, "esp32_min.kicad_sym"), "w").write(dump(loc) + "\n")
open(os.path.join(OUT, "sym-lib-table"), "w").write(
    '(sym_lib_table\n  (version 7)\n  (lib (name "esp32_min")(type "KiCad")(uri "${KIPRJMOD}/esp32_min.kicad_sym")(options "")(descr "Project symbols"))\n)\n')

# export resolved netlist for the PCB generator
nets = {ref: p["nets"] for ref, p in D.PARTS.items()}
json.dump({"root": ROOT, "parts": {ref: dict(fp=p["fp"], value=p["value"], mpn=p["mpn"], desc=p.get("desc", ""),
                                             uuid=uid("sym:" + ref), nets=p["nets"]) for ref, p in D.PARTS.items()}},
          open(os.path.join(OUT, "netlist.json"), "w"), indent=1)
print("ok", len(items), "items")

# project file with net classes
pro = {
    "meta": {"filename": D.PROJECT + ".kicad_pro", "version": 3},
    "board": {"design_settings": {"defaults": {}, "diff_pair_dimensions": [], "drc_exclusions": [],
                                  "rules": {"min_clearance": 0.15, "min_track_width": 0.15,
                                            "min_via_diameter": 0.5, "min_through_hole_diameter": 0.2,
                                            "min_copper_edge_clearance": 0.3, "min_hole_clearance": 0.25,
                                            "min_hole_to_hole": 0.25, "min_via_annular_width": 0.1,
                                            "min_resolved_spokes": 1, "min_text_height": 0.8,
                                            "min_text_thickness": 0.08, "min_silk_clearance": 0.0},
                                  "track_widths": [0.0, 0.25, 0.4, 0.5], "via_dimensions": []}},
    "boards": [], "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
    "net_settings": {"classes": [
        {"name": "Default", "clearance": 0.15, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3,
         "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
         "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
         "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647},
        {"name": "Power", "clearance": 0.2, "track_width": 0.4, "via_diameter": 0.8, "via_drill": 0.4,
         "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
         "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
         "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 0},
        {"name": "GND", "clearance": 0.2, "track_width": 0.4, "via_diameter": 0.6, "via_drill": 0.3,
         "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
         "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
         "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 1}],
        "meta": {"version": 4}, "net_colors": None,
        "netclass_assignments": None,
        "netclass_patterns": [{"netclass": "Power", "pattern": "VBUS"}, {"netclass": "Power", "pattern": "+3V3"},
                              {"netclass": "GND", "pattern": "GND"}]},
    "pcbnew": {"page_layout_descr_file": ""},
    "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
    "sheets": [[ROOT, "Root"]], "text_variables": {},
}
json.dump(pro, open(os.path.join(OUT, D.PROJECT + ".kicad_pro"), "w"), indent=2)
# pcbnew's SaveBoard rewrites the project file with its own defaults; build.sh restores from this copy
json.dump(pro, open(os.path.join(OUT, "project-settings.json"), "w"), indent=2)

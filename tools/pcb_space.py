"""Free-space search on a KiCad board (our frame: mm from board bottom-left, +y up).

    from pcb_space import Space
    sp = Space(board, size=(89.5, 38.0), ignore_refs={'C32'})   # parts being placed don't block
    spots = sp.find(fp, target=(40, 3), radius=10, rots=(0, 90))

A spot is free when the footprint's courtyard (+margin) misses every other courtyard, stays
inside the board edge, misses the board's rule areas, and its pads clear other-net copper
(tracks, vias, pads) on their layers by `clear` mm.
"""
import math
import pcbnew
from pcbnew import FromMM as mm, ToMM as T

OX, OY = 100.0, 100.0


class Space:
    def __init__(self, board, size, ignore_refs=(), ignore_tracks=(), margin=0.2, clear=0.25, edge=0.5):
        self.b = board
        self.x0, self.y0 = OX, OY                      # board drawn from the sheet point (100, 100)
        self.x1, self.y1 = OX + size[0], OY + size[1]
        self.margin, self.clear, self.edge = margin, clear, edge
        self.boxes = []      # other courtyards, KiCad mm (x0, y0, x1, y1)
        for f in board.GetFootprints():
            if f.GetReference() in ignore_refs:
                continue
            for layer in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                c = f.GetCourtyard(layer)
                if c.OutlineCount():
                    r = c.BBox()
                    self.boxes.append((T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()), f.GetReference()))
        self.copper = []     # (layerset, x0, y0, x1, y1, net)
        for t in board.GetTracks():
            if t.m_Uuid.AsString() in ignore_tracks:
                continue
            r = t.GetBoundingBox()
            self.copper.append((set(t.GetLayerSet().CuStack()), T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()), t.GetNetname()))
        for f in board.GetFootprints():
            if f.GetReference() in ignore_refs:
                continue
            for p in f.Pads():
                r = p.GetBoundingBox()
                self.copper.append((set(p.GetLayerSet().CuStack()), T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()), p.GetNetname()))
        self.rules = []
        for z in board.Zones():
            if z.GetIsRuleArea() and (z.GetDoNotAllowFootprints() or z.GetDoNotAllowPads() or z.GetDoNotAllowVias()):
                r = z.GetBoundingBox()
                self.rules.append((T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()), z.GetZoneName()))

    def to_k(self, x, y):
        return self.x0 + x, self.y1 - y

    def to_ours(self, kx, ky):
        return kx - self.x0, self.y1 - ky

    @staticmethod
    def _hit(a, b, m=0.0):
        return a[0] - m < b[2] and b[0] < a[2] + m and a[1] - m < b[3] and b[1] < a[3] + m

    def check(self, fp, why=False):
        """Footprint at its current position: list of reasons it is not free."""
        bad = []
        crt = None
        for layer in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            c = fp.GetCourtyard(layer)
            if c.OutlineCount():
                r = c.BBox()
                crt = (T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()))
        if crt is None:
            r = fp.GetBoundingBox(False)
            crt = (T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()))
        e = self.edge
        if crt[0] < self.x0 + e or crt[1] < self.y0 + e or crt[2] > self.x1 - e or crt[3] > self.y1 - e:
            bad.append('edge')
        for bx in self.boxes:
            if self._hit(crt, bx, self.margin):
                bad.append('crtyd ' + bx[4])
        for ru in self.rules:
            if self._hit(crt, ru):
                bad.append('rule ' + ru[4])
        for p in fp.Pads():
            r = p.GetBoundingBox()
            pb = (T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()))
            pl = set(p.GetLayerSet().CuStack())
            for ls, *cb, net in self.copper:
                if ls & pl and net != p.GetNetname() and self._hit(pb, cb, self.clear):
                    bad.append(f'copper {net or "-"}')
                    break
        return bad

    def find(self, fp, target, radius=8.0, step=0.25, rots=(0, 90, 180, 270), limit=5):
        tx, ty = target
        out = []
        n = int(radius / step)
        cands = sorted(((i * step, j * step) for i in range(-n, n + 1) for j in range(-n, n + 1)
                        if (i * i + j * j) * step * step <= radius * radius), key=lambda d: d[0] ** 2 + d[1] ** 2)
        for dx, dy in cands:
            for rot in rots:
                kx, ky = self.to_k(tx + dx, ty + dy)
                fp.SetOrientationDegrees(rot)
                fp.SetPosition(pcbnew.VECTOR2I(mm(kx), mm(ky)))
                if not self.check(fp):
                    out.append((round(tx + dx, 2), round(ty + dy, 2), rot))
                    break
            if len(out) >= limit:
                break
        return out


def _seg_dist(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def via_spot(board, pad, size=(89.5, 38.0), via=0.6, stub=0.3, clear=0.25, rmin=0.9, rmax=3.0, avoid=()):
    """KiCad-mm position for a via joined to `pad` by a straight F.Cu stub, clear of other-net
    copper (precise for tracks), inside the board, outside via-forbidding rule areas.
    avoid: extra no-via circles (x, y, r) in KiCad mm, e.g. a keepout not on the board yet.
    Returns (x, y) or None. Read-only."""
    net = pad.GetNetCode()
    px, py = T(pad.GetPosition().x), T(pad.GetPosition().y)
    segs, blobs = [], []      # segs: (layers, a, b, half_width); blobs: (layers, box)
    for t in board.GetTracks():
        if t.GetNetCode() == net:
            continue
        ls = set(t.GetLayerSet().CuStack())
        if t.GetClass() == 'PCB_VIA':
            c = (T(t.GetPosition().x), T(t.GetPosition().y))
            segs.append((ls, c, c, T(t.GetWidth(pcbnew.F_Cu)) / 2))
        else:
            segs.append((ls, (T(t.GetStart().x), T(t.GetStart().y)), (T(t.GetEnd().x), T(t.GetEnd().y)), T(t.GetWidth()) / 2))
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetNetCode() == net and p.GetNetCode() != 0:
                continue
            r = p.GetBoundingBox()
            blobs.append((set(p.GetLayerSet().CuStack()), (T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom()))))
    rules = []
    for z in board.Zones():
        if z.GetIsRuleArea() and z.GetDoNotAllowVias():
            r = z.GetBoundingBox()
            rules.append((T(r.GetLeft()), T(r.GetTop()), T(r.GetRight()), T(r.GetBottom())))
    allcu = set(pcbnew.LSET.AllCuMask().CuStack())

    def free(pt, rad, layers):
        x, y = pt
        for ls, a, b, hw in segs:
            if ls & layers and _seg_dist(pt, a, b) < rad + hw + clear:
                return False
        for ls, (x0, y0, x1, y1) in blobs:
            if ls & layers and x0 - rad - clear < x < x1 + rad + clear and y0 - rad - clear < y < y1 + rad + clear:
                return False
        return True

    best = None
    r = rmin
    while r <= rmax and best is None:
        for k in range(36):
            a = 2 * math.pi * k / 36
            vx, vy = px + r * math.cos(a), py + r * math.sin(a)
            if not (OX + 0.8 < vx < OX + size[0] - 0.8 and OY + 0.8 < vy < OY + size[1] - 0.8):
                continue
            if any(x0 - via / 2 < vx < x1 + via / 2 and y0 - via / 2 < vy < y1 + via / 2 for x0, y0, x1, y1 in rules):
                continue
            if any(math.hypot(vx - cx, vy - cy) < cr + via / 2 for cx, cy, cr in avoid):
                continue
            if not free((vx, vy), via / 2, allcu):
                continue
            # the stub, sampled, on F.Cu, ignoring the first 0.5 mm (inside the pad)
            ok = True
            steps = max(2, int(r / 0.1))
            for i in range(steps + 1):
                s = i / steps
                q = (px + s * (vx - px), py + s * (vy - py))
                if math.hypot(q[0] - px, q[1] - py) < 0.5:
                    continue
                if not free(q, stub / 2, {pcbnew.F_Cu}):
                    ok = False
                    break
            if ok:
                best = (vx, vy)
                break
        r += 0.1
    return best

"""Small helpers for scripted KiCad 10 schematic edits (no GUI API for eeschema).

New parts connect by labels or power symbols placed exactly on their pin ends, so no wires
need routing. Parts are placed unrotated. Check the result with `tools/sch_nets.py` and ERC.

    from sch_edit import Sheet
    sh = Sheet('hw/neural-node/microphone.kicad_sch')
    pins = sh.add_part('Device:R', 'R13', '33Ω', (60.96, 160.02), {'Footprint': ..., 'LCSC': ...})
    sh.label('MIC_BCLK', pins['1'])
    sh.power('GND', pins['2'])
    sh.save()
"""
import re, uuid

STOCK = '/usr/share/kicad/symbols'


def _block(text, start):
    """Return the balanced (...) starting at index start."""
    depth, i = 0, start
    while i < len(text):
        c = text[i]
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        elif c == '"':  # skip the string, parens inside it do not count
            i += 1
            while text[i] != '"':
                i += 2 if text[i] == '\\' else 1
        i += 1
    raise ValueError('unbalanced')


def _find_symbol(text, name):
    m = re.search(r'\n\t\(symbol "%s"\n' % re.escape(name), text)
    if not m:
        raise KeyError(name)
    return _block(text, m.start() + 2)


def stock_symbol(lib_id):
    """Flattened symbol definition named `lib_id`, ready for lib_symbols."""
    lib, name = lib_id.split(':')
    text = open(f'{STOCK}/{lib}.kicad_sym').read()
    sym = _find_symbol(text, name)
    ext = re.search(r'\(extends "([^"]+)"\)', sym)
    if ext:
        parent = _find_symbol(text, ext.group(1))
        # Parent graphics and pins, child properties.
        child_props = re.findall(r'\n\t\t\(property .*?\n\t\t\)', sym, re.S)
        body = re.sub(r'\n\t\t\(property .*?\n\t\t\)', '', parent, flags=re.S)
        body = body.replace(f'"{ext.group(1)}_', f'"{name}_').replace(f'(symbol "{ext.group(1)}"', f'(symbol "{name}"', 1)
        head, rest = body.split('\n', 1)
        sym = head + ''.join(child_props) + '\n' + rest
    sym = sym.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1)
    return '\t' + sym.replace('\n', '\n\t')


def lib_pins(sym):
    """{number: (x, y)} of pin ends in symbol coordinates (y up)."""
    pins = {}
    for m in re.finditer(r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) [-\d.]+\).*?\(number "([^"]+)"', sym, re.S):
        pins[m.group(3)] = (float(m.group(1)), float(m.group(2)))
    return pins


def _u():
    return str(uuid.uuid4())


def _prop(name, value, at, hide=False):
    x, y = at
    return (f'\t\t(property "{name}" "{value}"\n\t\t\t(at {x:g} {y:g} 0)\n'
            + ('\t\t\t(hide yes)\n' if hide else '')
            + '\t\t\t(show_name no)\n\t\t\t(do_not_autoplace no)\n'
            '\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n')


class Sheet:
    def __init__(self, path, project='neural-node'):
        self.path, self.project = path, project
        self.text = open(path).read()
        self.inst_path = re.search(r'\(path "(/[^"]+)"', self.text[self.text.index('\n\t)\n', self.text.index('(lib_symbols')):]).group(1)
        self.items = []

    def _lib(self, lib_id):
        if f'(symbol "{lib_id}"' not in self.text:
            sym = stock_symbol(lib_id)
            i = self.text.index('(lib_symbols') + len('(lib_symbols')
            self.text = self.text[:i] + '\n' + sym + self.text[i:]
        return _block(self.text, self.text.index(f'(symbol "{lib_id}"'))

    def pin_ends(self, ref):
        """Sheet coordinates of an existing part's pin ends (rotation handled, mirror refused)."""
        m = re.search(r'\n\t\(symbol\n\t\t\(lib_id "([^"]+)"\)\n\t\t\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)(?:(?!\n\t\(symbol\n).)*?"Reference" "%s"' % re.escape(ref),
                      self.text, re.S)
        if not m or '(mirror' in m.group(0)[:300]:
            raise ValueError(f'{ref}: not found or mirrored')
        X, Y, rot = float(m.group(2)), float(m.group(3)), int(float(m.group(4)))
        c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[rot % 360]
        out = {}
        for n, (x, y) in lib_pins(self._lib(m.group(1))).items():
            # lib y is up, sheet y is down; rotation is counter-clockwise on screen
            dx, dy = x, -y
            out[n] = (round(X + dx * c + dy * s, 2), round(Y - dx * s + dy * c, 2))
        return out

    def set_props(self, ref, **props):
        """Change property values (Value, Footprint, LCSC, MPN ...) of an existing part."""
        m = re.search(r'\n\t\(symbol\n\t\t\(lib_id "[^"]+"\)(?:(?!\n\t\(symbol\n).)*?"Reference" "%s"' % re.escape(ref), self.text, re.S)
        i = m.start() + 1
        blk = _block(self.text, i)
        new = blk
        for k, v in props.items():
            new, n = re.subn(r'(\(property "%s" )"[^"]*"' % re.escape(k), lambda mm: f'{mm.group(1)}"{v}"', new, count=1)
            if not n:
                raise KeyError(f'{ref}: no property {k}')
        self.text = self.text[:i] + new + self.text[i + len(blk):]

    def add_part(self, lib_id, ref, value, at, props=None, dnp=False, in_bom=True):
        sym = self._lib(lib_id)
        X, Y = at
        pins = lib_pins(sym)
        power = ref.startswith('#')
        props = dict(props or {})
        out = (f'\t(symbol\n\t\t(lib_id "{lib_id}")\n\t\t(at {X:g} {Y:g} 0)\n\t\t(unit 1)\n\t\t(body_style 1)\n'
               f'\t\t(exclude_from_sim no)\n\t\t(in_bom {"yes" if in_bom and not power else "no"})\n\t\t(on_board yes)\n'
               f'\t\t(in_pos_files {"no" if power else "yes"})\n'
               f'\t\t(dnp {"yes" if dnp else "no"})\n\t\t(uuid "{_u()}")\n')
        out += _prop('Reference', ref, (X + 2.54, Y - 1.27), hide=power)
        out += _prop('Value', value, (X + 2.54, Y + 1.27 if not power else Y + 3.81))
        out += _prop('Footprint', props.pop('Footprint', ''), (X, Y), hide=True)
        out += _prop('Datasheet', props.pop('Datasheet', ''), (X, Y), hide=True)
        desc = re.search(r'\(property "Description" "((?:[^"\\]|\\.)*)"', sym)
        out += _prop('Description', props.pop('Description', desc.group(1) if desc else ''), (X, Y), hide=True)
        for k, v in props.items():
            out += _prop(k, v, (X, Y), hide=True)
        for n in pins:
            out += f'\t\t(pin "{n}"\n\t\t\t(uuid "{_u()}")\n\t\t)\n'
        out += (f'\t\t(instances\n\t\t\t(project "{self.project}"\n\t\t\t\t(path "{self.inst_path}"\n'
                f'\t\t\t\t\t(reference "{ref}")\n\t\t\t\t\t(unit 1)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n')
        self.items.append(out)
        return {n: (round(X + x, 2), round(Y - y, 2)) for n, (x, y) in pins.items()}

    def power(self, net, at, ref):
        self.add_part(f'power:{net}', ref, net, at)

    def wire(self, *pts):
        """Polyline through the points, one wire segment per pair."""
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            self.items.append(f'\t(wire\n\t\t(pts\n\t\t\t(xy {x0:g} {y0:g}) (xy {x1:g} {y1:g})\n\t\t)\n'
                              '\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n'
                              f'\t\t(uuid "{_u()}")\n\t)\n')

    def junction(self, at):
        x, y = at
        self.items.append(f'\t(junction\n\t\t(at {x:g} {y:g})\n\t\t(diameter 0)\n\t\t(color 0 0 0 0)\n'
                          f'\t\t(uuid "{_u()}")\n\t)\n')

    def label(self, net, at, glob=False, left=False):
        """left=True: the label text points left of the connection point."""
        x, y = at
        a, j = (180, 'right') if left else (0, 'left')
        if glob:
            self.items.append(
                f'\t(global_label "{net}"\n\t\t(shape bidirectional)\n\t\t(at {x:g} {y:g} {a})\n\t\t(fields_autoplaced yes)\n'
                f'\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify {j})\n\t\t)\n'
                f'\t\t(uuid "{_u()}")\n'
                f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}"\n\t\t\t(at {x:g} {y:g} 0)\n\t\t\t(hide yes)\n'
                '\t\t\t(show_name no)\n\t\t\t(do_not_autoplace no)\n'
                '\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t\t(justify left)\n\t\t\t)\n\t\t)\n\t)\n')
        else:
            self.items.append(
                f'\t(label "{net}"\n\t\t(at {x:g} {y:g} {a})\n\t\t(fields_autoplaced yes)\n'
                f'\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify {j} bottom)\n\t\t)\n'
                f'\t\t(uuid "{_u()}")\n\t)\n')

    def text_note(self, note, at):
        x, y = at
        note = note.replace('"', '\\"').replace('\n', '\\n')
        self.items.append(f'\t(text "{note}"\n\t\t(exclude_from_sim no)\n\t\t(at {x:g} {y:g} 0)\n'
                          '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify left top)\n\t\t)\n'
                          f'\t\t(uuid "{_u()}")\n\t)\n')

    def save(self):
        # Insert before sheet_instances / embedded_fonts, i.e. after the last drawn item.
        m = re.search(r'\n\t\((sheet_instances|embedded_fonts)', self.text)
        i = m.start() + 1 if m else self.text.rstrip().rindex(')')
        self.text = self.text[:i] + ''.join(self.items) + self.text[i:]
        open(self.path, 'w').write(self.text)

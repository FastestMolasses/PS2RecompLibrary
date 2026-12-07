"""Origin: <decomp>/tools/youtube_video/gamelook.py @ 59061b1e
Status: reference
Adapt: this draws ONE game's look: it parses the source port's own exported asset formats
(.emfn font sheet, .emha / .emir sprite atlases, .emmd message colours) and uses colours and
metrics read off that game's status screen. No asset data is embedded: everything is read at
render time from the port's ignored assets/ ([tool.youtube_video].assets), exported from the
user's own disc. For another game keep the idea (captions drawn with the game's own font and
menu art, on a "unit" canvas shown at an integer scale, text outlined the way the game
outlines it) and rewrite the three loaders and the constants below.
Docs: `docs/FULL_RUN_PLAN.md 8.9` and the take names (gNN_...) below are the source project's;
the distilled version is knowledge/emulator/video_compare.md in this library.

gamelook.py - the game's own font and menu art, for the video's side bars.

Everything here is read at render time from the port's ignored assets/ folder
(exported from the user's own disc by the port's exporters; never copied into
this repository, never committed):

  font.emfn                           the two UI fonts (tools/export_font.py's .emfn v1):
                                      the tall 12x20 proportional font of the message
                                      box (advance from 001CBE10) and the small 16x16
                                      font of the status screen's labels
  scene_snow/panel/status_hub_atlas.emha   sprite 0: the status screen's backdrop (128x64)
  scene_snow/panel/item_root.emir          sprite 2: the grey rounded box of the item
                                           screen's pickup message (256x128)
  message/message_data.emmd           the message service's 16 colour words (D_0026EC10)

Text is drawn as the original draws it (001CC3B0, the port's docs/MESSAGE_GLYPH.md):
four passes of the outline colour one pixel up, right, down and left, then the fill.
A GS colour byte of 0x80 is 1.0 under modulate, so a colour word's bytes are doubled.

Drawing happens on a canvas of "units" (one font pixel = one unit); compose.py
shows a unit as 2x2 video pixels, nearest neighbour.
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
import sys  # noqa: E402
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402

# the port's exported assets/ (ignored there; exported from the user's own disc):
# [tool.youtube_video].assets, else <port_dir>/assets
ASSETS = (videocfg.tool_path('youtube_video', 'assets', '') if videocfg.value('youtube_video', 'assets')
          else videocfg.port_dir('youtube_video') / 'assets')      # port_dir: also [tool.video_compare].port_dir
# The four asset files, relative to ASSETS. Extermination example names (the source port's exporters).
NEED = tuple(videocfg.value('youtube_video', 'look_files', [
    'font.emfn', 'scene_snow/panel/status_hub_atlas.emha', 'scene_snow/panel/item_root.emir',
    'message/message_data.emmd']))

# Extermination examples from here on: colours and metrics of that game's menus.
OUTLINE_WORD = 0x100505          # 001CC3B0's outline RGB (0x00BBGGRR)
NAME_BLUE = (17, 180, 255)       # the status screen's name line
BULLET_BLUE = (0, 96, 206)       # the status screen's label squares
LABEL = (240, 240, 240)          # the status screen's labels
LINE = 22                        # tall-font line pitch, units
BACKDROP_INK = 0.5              # the still backdrop's brightness
BACKDROP_LAYERS = ((4.0, 0, 0), (2.5, 37, 91))   # (units per texel, x shift, y shift) per layer (user 2026-12-05: zoomed out like the menus)
PANEL_INK = 0.62                 # the box's weight over the backdrop


def gs_rgb(word: int) -> tuple:
    return tuple(min(255, 2 * ((word >> s) & 0xFF)) for s in (0, 8, 16))


class Look:
    def __init__(self, assets: Path = ASSETS):
        self.assets = Path(assets)
        need = NEED
        missing = [n for n in need if not (self.assets / n).exists()]
        if missing:
            raise SystemExit(f'{self.assets}: missing {", ".join(missing)} (run the port\'s asset exporters '
                             'on your own disc; docs/FULL_RUN_PLAN.md 8.9)')
        self._font((self.assets / need[0]).read_bytes())
        self._hub((self.assets / need[1]).read_bytes())
        self._root((self.assets / need[2]).read_bytes())
        d = (self.assets / need[3]).read_bytes()
        assert d[:4] == b'EMMD'
        words = struct.unpack_from('<16I', d, 36)
        # the message colours: 0 the body grey, 6 the yellow, 5 the cyan of an item's name
        self.colors = dict(text=gs_rgb(words[0]), item=gs_rgb(words[5]), warn=gs_rgb(words[6]),
                           bad=gs_rgb(words[3]), good=gs_rgb(words[2]))
        self.outline = gs_rgb(OUTLINE_WORD)

    # ---- assets ---------------------------------------------------------------------------
    def _font(self, d: bytes) -> None:
        magic, ver, sw, sh, fonts, glyphs = struct.unpack_from('<4s5I', d, 0)
        assert magic == b'EMFN' and ver == 1 and fonts == 2
        heads = [struct.unpack_from('<4I', d, 24 + 16 * i) for i in range(fonts)]
        rec = 24 + 16 * fonts
        sheet = np.frombuffer(d, np.uint8, sw * sh * 4, rec + 8 * glyphs).reshape(sh, sw, 4)[..., 3] > 0
        self.tall, self.small = {}, {}
        for table, (first, count, _cw, _ch) in zip((self.tall, self.small), heads):
            for i in range(count):
                u, v, w, h, adv, _pad = struct.unpack_from('<HHBBBB', d, rec + 8 * (first + i))
                table[i + 0x20] = (sheet[v:v + h, u:u + w], adv)

    def _hub(self, d: bytes) -> None:
        magic, ver, w, h, n, _white, size = struct.unpack_from('<4s6I', d, 0)
        assert magic == b'EMHA' and ver == 1
        _tex0, x, y, sw, sh = struct.unpack_from('<Q4I', d, 28)
        assert (sw, sh) == (128, 64), 'status_hub_atlas.emha: sprite 0 is not the backdrop'
        px = np.frombuffer(d, np.uint8, size, 28 + 24 * n).reshape(h, w, 4)
        self.backdrop_tex = Image.fromarray(px[y:y + sh, x:x + sw, :3].copy())

    def _root(self, d: bytes) -> None:
        head = struct.unpack_from('<4s11I', d, 0)
        assert head[0] == b'EMIR' and head[1] == 2
        w, h = head[2], head[3]
        x, y, sw, sh, _tex0 = struct.unpack_from('<4IQ', d, 48 + 24 * 2)
        assert (sw, sh) == (256, 128), 'item_root.emir: sprite 2 is not the message box'
        px = np.frombuffer(d, np.uint8, w * h * 4, len(d) - w * h * 4).reshape(h, w, 4)[y:y + sh, x:x + sw]
        ys, xs = np.nonzero(px[..., 3])
        box = px[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        self.box_alpha = box[..., 3].astype(np.float32) / 255.0
        self.box_rgb = tuple(int(c) for c in box[box.shape[0] // 2, box.shape[1] // 2, :3])

    # ---- drawing --------------------------------------------------------------------------
    def _tiled(self, texel: float, h: int, w: int, ox: int, oy: int) -> np.ndarray:
        """The backdrop texture repeated over h x w units at `texel` units per texel (bilinear, wrapping
        at the tile edges), shifted by (ox, oy)."""
        th, tw = round(64 * texel), round(128 * texel)
        big = np.tile(np.asarray(self.backdrop_tex), (3, 3, 1))
        tile = np.asarray(Image.fromarray(big).resize((3 * tw, 3 * th), Image.BILINEAR),
                          np.float32)[th:2 * th, tw:2 * tw]
        reps = (-(-(h + oy) // th) + 1, -(-(w + ox) // tw) + 1, 1)
        return np.tile(tile, reps)[oy:oy + h, ox:ox + w]

    def backdrop(self, w: int, h: int, bar: int) -> np.ndarray:
        """The status screen's backdrop for a w x h canvas with two side bars of `bar` units. The game
        draws this 128x64 texture as overlapping, scrolling layers (0020A7A0), so its menus show many
        small streaks rather than one stretched picture. Here it is still: BACKDROP_LAYERS tiles of the
        texture at menu scale, averaged, laid over the whole canvas width (so the two bars differ), and
        darkened so the text boxes stand as they do in the menus."""
        acc = sum(self._tiled(t, h, w, ox, oy) for t, ox, oy in BACKDROP_LAYERS) / len(BACKDROP_LAYERS)
        screen = (acc * BACKDROP_INK + 0.5).astype(np.uint8)
        out = np.zeros((h, w, 3), np.uint8)
        out[:, :bar] = screen[:, :bar]
        out[:, w - bar:] = screen[:, w - bar:]
        return out

    def panel(self, canvas: np.ndarray, x: int, y: int, w: int, h: int, weight: float = PANEL_INK) -> None:
        """The message box, its corners kept and its edges stretched to w x h."""
        a = self.box_alpha
        c = min(12, w // 2, h // 2, a.shape[0] // 2, a.shape[1] // 2)
        rows = np.r_[0:c, np.full(h - 2 * c, a.shape[0] // 2), a.shape[0] - c:a.shape[0]]
        cols = np.r_[0:c, np.full(w - 2 * c, a.shape[1] // 2), a.shape[1] - c:a.shape[1]]
        alpha = (a[rows][:, cols] * weight)[..., None]
        reg = canvas[y:y + h, x:x + w]
        reg[:] = (reg * (1 - alpha) + np.array(self.box_rgb, np.float32) * alpha + 0.5).astype(np.uint8)

    def missing(self, text: str) -> list:
        return sorted({ch for ch in text if ch not in '{}' and (ord(ch) not in self.tall or ch == '$')})

    def width(self, text: str) -> int:
        return sum(self.tall[ord(ch)][1] for ch in text)

    def wrap(self, text: str, width: int) -> list:
        """Lines of (word, colour key) runs. `{...}` marks the game's item-name colour."""
        words, key = [], 'text'
        for part in text.replace('{', '\x01{').replace('}', '}\x01').split('\x01'):
            if part.startswith('{'):
                key, part = 'item', part[1:]
            if part.endswith('}'):
                part, nxt = part[:-1], 'text'
            else:
                nxt = key
            words += [(wd, key) for wd in part.split()]
            key = nxt
        lines, cur, used = [], [], 0
        space = self.tall[0x20][1]
        for wd, key in words:
            wdt = self.width(wd)
            if cur and used + space + wdt > width:
                lines.append(cur)
                cur, used = [], 0
            used += (space if cur else 0) + wdt
            cur.append((wd, key))
        return lines + ([cur] if cur else [])

    def text(self, canvas: np.ndarray, x: int, y: int, line: list, dim: float = 1.0) -> None:
        """One line of tall-font runs at (x, y): outline passes, then the fill."""
        wdt = self.width(' '.join(wd for wd, _ in line)) + 14
        ink = np.zeros((22, wdt), np.uint8)                      # 1 px border for the outline
        keys = []
        cx = 1
        for i, (wd, key) in enumerate(line):
            if key not in keys:
                keys.append(key)
            for ch in (' ' if i else '') + wd:
                glyph, adv = self.tall[ord(ch)]
                reg = ink[1:1 + glyph.shape[0], cx:cx + glyph.shape[1]]
                reg[glyph] = keys.index(key) + 1
                cx += adv
        on = ink > 0
        edge = np.zeros_like(on)
        edge[:-1] |= on[1:]
        edge[1:] |= on[:-1]
        edge[:, :-1] |= on[:, 1:]
        edge[:, 1:] |= on[:, :-1]
        reg = canvas[y - 1:y + 21, x - 1:x - 1 + wdt]
        ink, on, edge = ink[:reg.shape[0], :reg.shape[1]], on[:reg.shape[0], :reg.shape[1]], edge[:reg.shape[0], :reg.shape[1]]
        reg[edge & ~on] = self.outline
        for i, key in enumerate(keys):
            reg[ink == i + 1] = tuple(int(c * dim) for c in self.colors[key])

    def label(self, canvas: np.ndarray, x: int, y: int, text: str, color: tuple, cell: tuple = (12, 12)) -> int:
        """Small-font text in a cell of `cell` units (the status screen scales its 16x16 glyphs the same
        way, bilinear). Returns the x after the text."""
        cw, ch = cell
        for c in text:
            if c != ' ':
                glyph = self.small[ord(c)][0]
                a = np.asarray(Image.fromarray((glyph * 255).astype(np.uint8)).resize((cw, ch), Image.BILINEAR),
                               np.float32)[..., None] / 255.0
                reg = canvas[y:y + ch, x:x + cw]
                a = a[:reg.shape[0], :reg.shape[1]]
                reg[:] = (reg * (1 - a) + np.array(color, np.float32) * a + 0.5).astype(np.uint8)
            x += cw
        return x

    def bullet(self, canvas: np.ndarray, x: int, y: int) -> None:
        canvas[y + 3:y + 9, x:x + 6] = BULLET_BLUE

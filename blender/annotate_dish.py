"""
Label the dish renders: reads renders/dish_anchors.json (written by build_dish.py) and draws a
leader line + caption for every anchor.  Writes renders/dish_0*_labelled.png.

    python blender/annotate_dish.py
"""
import json, os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
REN = os.path.join(HERE, 'renders')
STEPS = {
    'dish_01_overview.png': 'HoloStare-D64 on a 3 m prime-focus dish: the panel replaces the dish\'s stock feed',
    'dish_02_feed_from_dish.png': 'Feed seen from the dish: the 64 dipoles face the reflector, 1.05 m from its vertex',
    'dish_03_back_hub.png': 'Behind the dish: the RFSoC back end in the hub box, 128 coax arrive in one conduit',
    'dish_04_side.png': 'Side view: dipoles on the focal plane, f = 1.05 m, dish depth 0.54 m',
}


def font(size):
    for name in ('segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def main():
    anchors = json.load(open(os.path.join(REN, 'dish_anchors.json')))
    f_lab, f_title = font(26), font(30)
    hide = {'dish_01_overview.png': ('Az-el mount',),           # hidden or off-frame in that view
            'dish_03_back_hub.png': ('Conduit enters hub box', 'Pole + concrete base')}
    for name, pts in anchors.items():
        pts = {k: v for k, v in pts.items() if k not in hide.get(name, ())}
        im = Image.open(os.path.join(REN, name)).convert('RGB')
        W, H = im.size
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 56], fill=(15, 23, 42))
        d.text((20, 12), STEPS.get(name, ''), font=f_title, fill=(240, 240, 240))
        # labels go to the nearer side edge, spread vertically so they never overlap
        items = sorted(pts.items(), key=lambda kv: kv[1][1])
        left = [kv for kv in items if kv[1][0] < W / 2]
        right = [kv for kv in items if kv[1][0] >= W / 2]
        for side, group in (('L', left), ('R', right)):
            n = len(group)
            for i, (lab, (x, y)) in enumerate(group):
                ty = 110 + (H - 200) * (i + 0.5) / max(n, 1)
                tw = d.textlength(lab, font=f_lab)
                tx = 24 if side == 'L' else W - 24 - tw
                ex = tx + tw + 10 if side == 'L' else tx - 10
                d.line([(x, y), (ex, ty + 16)], fill=(250, 204, 21), width=3)
                d.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(250, 204, 21), width=3)
                d.rectangle([tx - 8, ty - 4, tx + tw + 8, ty + 36], fill=(15, 23, 42))
                d.text((tx, ty), lab, font=f_lab, fill=(250, 250, 250))
        im.save(os.path.join(REN, name.replace('.png', '_labelled.png')))
        print('wrote', name.replace('.png', '_labelled.png'))


if __name__ == '__main__':
    main()

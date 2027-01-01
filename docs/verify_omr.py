"""Run with the local Odoo Python, passing the path to NotoSansArabic-Regular.ttf."""
import sys
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import qrcode
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mk_edu_omr'))
import optical as o


def main():
    cv2.setNumThreads(1)
    bad = []
    single = 0
    for i in range(256):
        code = 'MK-%014x' % (i * 1739191297)
        im = Image.new('L', (335, 290), 255)
        im.paste(qrcode.make(code, border=4, box_size=8).convert('L'), (16, 18))
        a = np.array(im)
        if cv2.QRCodeDetector().detectAndDecode(a)[0] != code:
            single += 1
        if o._read_identity(a) != code:
            bad.append(i)
    print('headers 256 single failures', single, 'multiscale failures', bad, flush=True)
    assert not bad, bad
    font = Path(sys.argv[1]).read_bytes()
    for i in range(16):
        code = 'MK-000038b0f1708c' if i == 0 else 'MK-%014x' % (i * 387436901237)
        count = [9, 60, 100, 61][i % 4]
        pdf = o.template(code, 'Exam-MK', 'Student-MK', count, 5, font)
        page = o.read_page(pdf)
        d = ImageDraw.Draw(page)
        for j in range(count):
            x, y = o.center(j, j % 5, count)
            d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=0)
        stream = BytesIO()
        page.rotate(90 * (i % 4), expand=True).save(stream, format='PDF', resolution=200)
        key = ('ABCDE' * 20)[:count]
        assert o.analyze(stream.getvalue(), code, count, 5)[0] == key, i
        if i == 0:
            try:
                o.analyze(stream.getvalue(), 'MK-11111111111111', count, 5)
            except ValueError as ex:
                assert str(ex) == 'identity'
            else:
                raise AssertionError('foreign sheet accepted')
    print('16 PDF pages passed, foreign sheet rejected')


if __name__ == '__main__':
    main()

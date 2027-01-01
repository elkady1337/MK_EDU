"""One personalised A4 sheet, legacy two-column or compact four-column layout."""
from io import BytesIO
from threading import Lock

import arabic_reshaper
import cv2
import numpy as np
import pypdfium2 as pdfium
import qrcode
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT = 1654, 2339
CORNERS = np.float32([(90, 90), (1564, 90), (1564, 2249), (90, 2249)])
PDF_LOCK = Lock()


def center(row, option, count=60):
    # Preserve the physical positions on all previously issued forms.
    if count > 60:
        return 193 + 367 * (row // 25) + 60 * option, 490 + 69 * (row % 25)
    return 325 + 745 * (row // 30) + 108 * option, 475 + 57 * (row % 30)


def template(code, title, pupil, count, choices, font):
    page = Image.new('L', (WIDTH, HEIGHT), 255)
    pen = ImageDraw.Draw(page)

    def label(x, y, text, size, anchor='mm'):
        face = ImageFont.truetype(BytesIO(font), size)
        text = get_display(arabic_reshaper.reshape(text))
        pen.text((x, y), text, font=face, anchor=anchor, fill=0)

    for x, y in CORNERS.astype(int).tolist():
        pen.rectangle((x-34, y-34, x+34, y+34), fill=0)
    qr = qrcode.make(code, border=4, box_size=8).convert('L')
    page.paste(qr, (141, 118))
    label(1470, 115, title[:48], 34, 'rm')
    label(1470, 202, pupil[:54], 30, 'rm')
    label(1470, 292, 'ظلّل دائرة واحدة بالكامل لكل سؤال بقلم داكن. لا تطوِ الورقة.', 28, 'rm')
    pen.line((165, 386, 1490, 386), 0, 3)
    for row in range(count):
        x, y = center(row, 0, count)
        label(x - (60 if count > 60 else 100), y, str(row+1), 23 if count > 60 else 27)
        for option in range(choices):
            x, y = center(row, option, count)
            if row % (25 if count > 60 else 30) == 0:
                label(x, y-53, 'ABCDE'[option], 26)
            pen.ellipse((x-18, y-18, x+18, y+18), outline=0, width=3)
    label(827, 2230, 'MK   /   ' + code, 21)
    out = BytesIO()
    page.save(out, format='PDF', resolution=200, quality=97)
    return out.getvalue()


def read_page(data):
    if not data or len(data) > 12_000_000:
        raise ValueError('size')
    if data.startswith(b'%PDF-'):
        # PDFium does not allow concurrent calls, even for separate documents.
        with PDF_LOCK, pdfium.PdfDocument(data) as document:
            if len(document) != 1:
                raise ValueError('pages')
            page = document[0]
            w, h = page.get_size()
            if min(w, h) <= 0 or max(w, h) / min(w, h) > 2:
                raise ValueError('shape')
            return page.render(scale=HEIGHT / max(w, h), grayscale=True).to_pil().copy()
    with Image.open(BytesIO(data), formats=['PNG', 'JPEG']) as image:
        if image.width * image.height > 20_000_000 or min(image.size) < 720:
            raise ValueError('resolution')
        return ImageOps.exif_transpose(image).convert('L')


def _read_identity(region):
    # Some QR masks fail OpenCV's finder check at a single pixel pitch.
    detector = cv2.QRCodeDetector()
    for factor in (1, 0.5, 0.75, 1.5):
        sample = region if factor == 1 else cv2.resize(region, None, fx=factor, fy=factor)
        found, _, _ = detector.detectAndDecode(sample)
        if found:
            return found
    return ''


def align(image, code):
    gray = np.asarray(image)
    scale = 1600 / max(gray.shape)
    thumb = cv2.resize(gray, None, fx=scale, fy=scale)
    h, w = thumb.shape
    binary = cv2.adaptiveThreshold(thumb, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY_INV, 101, 28)
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    points = {}
    for contour in contours:
        left, top, width, height = cv2.boundingRect(contour)
        if min(left, top, w-left-width, h-top-height) < 3:
            continue
        area = cv2.contourArea(contour)
        if not 0.0004 < area / (h*w) < 0.005:
            continue
        (x, y), (a, b), _ = cv2.minAreaRect(contour)
        if min(a, b) < 0.65 * max(a, b) or area < 0.83 * a * b:
            continue
        if 0.26 < x/w < 0.74 or 0.26 < y/h < 0.74:
            continue
        idx = (0 if x < w/2 else 1) if y < h/2 else (3 if x < w/2 else 2)
        if idx not in points or points[idx][0] < area:
            points[idx] = (area, [x/scale, y/scale])
    if len(points) != 4:
        raise ValueError('corners')
    source = np.float32([points[i][1] for i in range(4)])
    for turn in range(4):
        matrix = cv2.getPerspectiveTransform(np.roll(source, turn, axis=0), CORNERS)
        header = cv2.warpPerspective(gray, matrix, (480, 400))
        found = _read_identity(header[100:390, 125:460])
        if found and found == code:
            return cv2.warpPerspective(gray, matrix, (WIDTH, HEIGHT))
    raise ValueError('identity')


def analyze(data, code, count, choices):
    gray = align(read_page(data), code)
    overlay = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    yy, xx = np.ogrid[-24:25, -24:25]
    distance = xx**2 + yy**2
    answers = []
    for row in range(count):
        values = []
        poor = False
        for option in range(choices):
            x, y = center(row, option, count)
            patch = gray[y-24:y+25, x-24:x+25]
            white = float(np.median(patch[distance >= 22**2]))
            ring = patch[(distance >= 13**2) & (distance <= 21**2)]
            if white < 115 or (ring < 0.72 * white).mean() < 0.15:
                poor = True
            values.append(1 - float(patch[distance <= 10**2].mean()) / max(white, 1))
        marked = [i for i, v in enumerate(values) if v >= 0.18]
        if poor or len(marked) > 1 or (marked and values[marked[0]] < 0.53):
            answer = '?'
        elif not marked:
            answer = '-'
        else:
            answer = 'ABCDE'[marked[0]]
        answers.append(answer)
        color = (0, 80, 235) if answer in '?-' else (70, 155, 0)
        for index in marked:
            cv2.circle(overlay, center(row, index, count), 23, color, 3)
        x, y = center(row, 0, count)
        cv2.putText(overlay, answer, (x-65, y+9), cv2.FONT_HERSHEY_SIMPLEX, .85, color, 2)
    return ''.join(answers), cv2.imencode('.jpg', overlay)[1].tobytes()



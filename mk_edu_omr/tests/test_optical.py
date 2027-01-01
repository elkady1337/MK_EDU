from io import BytesIO

import cv2
import numpy as np
import qrcode
from PIL import Image, ImageDraw

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes
from odoo.addons.mk_edu_school.tests.test_operations import SchoolScenario

from .. import optical


def mark(pdf, answers, noisy=False, fmt='PNG'):
    page = optical.read_page(pdf)
    draw = ImageDraw.Draw(page)
    for row, choices in enumerate(answers):
        for letter in choices.replace('-', ''):
            x, y = optical.center(row, 'ABCDE'.index(letter.upper()), len(answers))
            draw.ellipse((x-14, y-14, x+14, y+14), fill=165 if letter.islower() else 0)
    if noisy:
        h, w = page.height, page.width
        matrix = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]),
                                             np.float32([(98, 50), (w-120, 110), (w-40, h-90), (50, h-40)]))
        warped = cv2.warpPerspective(np.asarray(page), matrix, (w, h), borderValue=255)
        noisy_image = warped * .88 + np.random.default_rng(42).normal(0, 6, warped.shape)
        return cv2.imencode('.jpg', np.rot90(noisy_image.clip(0, 255).astype('uint8')))[1].tobytes()
    stream = BytesIO()
    page.save(stream, format=fmt, resolution=200)
    return stream.getvalue()


class TestOptical(SchoolScenario, TransactionCase):
    def setUp(self):
        super().setUp()
        self.student = self.admit()
        self.task = self.school['mk.edu.task'].create(dict(
            name='Final-MK', section_id=self.section.id, subject='Math', kind='exam', due=self.today, maximum=100,
        ))
        self.sheet = self.school['mk.edu.sheet'].create(dict(
            name='Form A-MK', task_id=self.task.id, questions=10, choices='4', answer_key='ABCD ABCD AB',
        ))
        self.sheet.action_issue()
        self.scan = self.sheet.scan_ids
        self.paper = bytes(self.scan.paper)

    def test_quality_and_access(self):
        self.sheet.action_issue()
        self.assertEqual(len(self.sheet.scan_ids), 1)
        self.assertTrue(self.paper.startswith(b'%PDF'))
        for user in [self.teacher, self.learner, self.parent]:
            with self.assertRaises(AccessError):
                self.scan.with_user(user).action_read()
            self.assertFalse(self.sheet.with_user(user).has_access('read'))
        with self.assertRaises(ValidationError):
            self.sheet.answer_key = 'AAAAAAAAAA'
        with self.assertRaises(ValidationError):
            self.scan.score = 100
        for data in (b'junk', self.paper[:100], self.paper):
            self.scan.image = BinaryBytes(data, 'test.pdf')
            if data == self.paper:
                self.scan.action_read()
                self.assertEqual(self.scan.detected, '-' * 10)
            else:
                with self.assertRaises(ValidationError):
                    self.scan.action_read()
        other = self.sheet.copy(dict(name='Form B-MK', answer_key='AAAAAAAAAA'))
        other.action_issue()
        self.scan.image = other.scan_ids.paper
        with self.assertRaises(ValidationError):
            self.scan.action_read()
        self.assertFalse(self.student.grade_ids)

    def test_batch(self):
        other = self.sheet.copy(dict(name='Form B-MK', answer_key='AAAAAAAAAA'))
        other.action_issue()
        bad = other.scan_ids
        bad.image = self.scan.paper
        self.scan.image = BinaryBytes(mark(self.paper, list('ABCDABCDAB')), 'good.png')
        batch = bad | self.scan
        with self.assertRaises(AccessError):
            batch.with_user(self.parent).action_read_selected()
        result = batch.action_read_selected()
        self.assertEqual(result['domain'], [('id', 'in', bad.ids)])
        self.assertEqual(bad.state, 'draft')
        self.assertEqual(self.scan.state, 'ready')
        self.scan.write({'corrected': 'AAAAAAAAAA', 'reason': 'Reviewed'})
        batch.action_read_selected()
        self.assertEqual(self.scan.corrected, 'AAAAAAAAAA')
        self.assertFalse(self.student.grade_ids)

    def test_manual(self):
        self.scan.image = BinaryBytes(mark(self.paper, ['AB', '-', 'c', *'DABCDAB']), 'scan.png')
        self.scan.action_read()
        self.assertEqual(self.scan.detected, '?-?DABCDAB')
        self.assertEqual(self.scan.state, 'review')
        with self.assertRaises(ValidationError):
            self.scan.action_post()
        self.scan.corrected = 'A-CDABCDAB'
        with self.assertRaises(ValidationError):
            self.scan.action_post()
        self.scan.reason = 'Reviewed original'
        self.scan.action_post()
        self.assertEqual(self.student.grade_ids.score, 90)
        with self.assertRaises(ValidationError):
            self.scan.action_post()
        with self.assertRaises(ValidationError):
            self.scan.image = False

    def test_qr_scale(self):
        code = 'MK-000038b0f1708c'
        header = Image.new('L', (335, 290), 255)
        header.paste(qrcode.make(code, border=4, box_size=8).convert('L'), (16, 18))
        self.assertEqual(optical._read_identity(np.asarray(header)), code)
        self.assertFalse(optical._read_identity(np.full((290, 335), 255, dtype=np.uint8)))

    def test_full_sheet(self):
        for count, options in [(60, '5'), (9, '3')]:
            key = ('ABCDE'[:int(options)] * 30)[:count]
            sheet = self.sheet.copy(dict(name=f'Form {count}-MK', questions=count, choices=options, answer_key=key))
            sheet.action_issue()
            scan = sheet.scan_ids
            scan.image = BinaryBytes(mark(bytes(scan.paper), key, fmt='PDF'), 'scan.pdf')
            scan.action_read()
            self.assertEqual(scan.detected, key)
            self.assertEqual(scan.score, 100)
            if options == '5':
                scan.action_post()
            else:
                with self.assertRaises(ValidationError):
                    scan.action_post()

    def test_school_year(self):
        rec = self.student
        self.link(rec.student_id, self.learner, 'student')
        self.link(rec.student_id, self.parent, 'guardian')
        rec.action_invoice()
        invoice = rec.invoice_id
        invoice.action_post()
        self.school['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({'payment_date': self.today, 'amount': invoice.amount_total}).action_create_payments()
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))
        self._activities()
        self._services()
        self.scan.image = BinaryBytes(mark(self.paper, 'ABCDABCDAD', noisy=True), 'scan.jpg')
        self.scan.action_read()
        self.assertEqual(self.scan.state, 'ready')
        self.assertEqual(self.scan.detected, 'ABCDABCDAD')
        self.assertTrue(self.scan.preview)
        self.assertFalse(rec.grade_ids)
        self.scan.action_post()
        self.assertEqual(rec.grade_ids.score, 90)
        self.assertEqual(self.scan.grade_id, rec.grade_ids)
        rec.action_complete()
        for user in (self.parent, self.learner):
            self.assertFalse(self.env['mk.edu.delegation'].with_user(user)._portal_data()[0]['grades'])
        rec.action_publish()
        rec.action_graduate()
        for user in (self.parent, self.learner):
            result = self.env['mk.edu.delegation'].with_user(user)._portal_data()[0]
            self.assertEqual(result['average'], 90)
            self.assertEqual(result['certificate'], rec.certificate)
        report, _ = self.env['ir.actions.report']._render_qweb_html('mk_edu_school.certificate_action', rec.ids)
        self.assertIn(rec.certificate, report.decode())

    def _activities(self):
        rec = self.student
        section = self.section.id
        room = self.school['mk.edu.room'].create(dict(name='Class-MK', campus_id=self.campus.id, capacity=12))
        term = self.school['mk.edu.term'].create(dict(name='First-MK', year_id=self.year.id,
                                                     start=self.year.date_start, end=self.year.date_end))
        course = self.env['slide.channel'].create(dict(name='Geometry-MK'))
        self.env['hr.employee'].create(dict(name='Instructor-MK', user_id=self.teacher.id))
        lesson = self.school['mk.edu.lesson'].create(dict(name='Math-MK', section_id=section, date=self.today,
                                                        room_id=room.id, period=1, term_id=term.id, course_id=course.id))
        lesson.with_user(self.teacher).action_roll()
        self.assertEqual(rec.attendance_ids.status, 'present')
        self.school['mk.edu.care'].create(dict(enrollment_id=rec.id, kind='achievement', date=self.today,
                                              note='Merit', response='Accepted')).action_approve()
        self.school['mk.edu.notice'].create(dict(name='Awards-MK', message='Notice', section_id=section, published=True))
        self.school['mk.edu.resource'].create(dict(name='Math-MK', section_id=section, published=True,
                                                  url='https://example.org/math', category='Math'))
        self.school['mk.edu.document'].create(dict(name='File-MK', student_id=rec.student_id.id,
                                                  admission_id=self.request.id, file=BinaryBytes(b'TEST', 'test.txt')))
        self.school['mk.edu.project'].create(dict(name='Project-MK', enrollment_id=rec.id,
                                                 supervisor_id=self.teacher.id, due=self.today, state='done'))
        self.school['mk.edu.placement'].create(dict(name='Practice-MK', partner_id=self.director.partner_id.id,
                                                   start=self.today, end=self.today, student_ids=[(6, 0, rec.student_id.ids)]))
        now = fields.Datetime.now()
        end = fields.Datetime.add(now, hours=1)
        self.env['calendar.event'].with_context(dont_notify=True).create(dict(name='Meeting-MK', start=now, stop=end))
        self.env['event.event'].create(dict(name='Awards-MK', date_begin=now, date_end=end))

    def _services(self):
        rec = self.student
        book = self.school['mk.edu.book'].create(dict(name='Atlas-MK', barcode='OMR-001'))
        self.school['mk.edu.loan'].create(dict(book_id=book.id, enrollment_id=rec.id,
                                              issued=self.today, due=self.today)).action_return()
        room = self.school['mk.edu.room'].create(dict(name='Dorm-MK', kind='bed', campus_id=self.campus.id, capacity=2))
        self.school['mk.edu.stay'].create(dict(room_id=room.id, bed=1, enrollment_id=rec.id)).action_leave()
        product = self.env['product.product'].create(dict(name='Lunch-MK'))
        self.school['mk.edu.meal'].create(dict(enrollment_id=rec.id, product_id=product.id)).action_serve()
        self.env['mk.edu.clinic'].with_user(self.doctor).create(dict(
            student_id=rec.student_id.id, note='Routine', followup='Complete')).action_close()
        brand = self.env['fleet.vehicle.model.brand'].create(dict(name='Nile-MK'))
        model = self.env['fleet.vehicle.model'].create(dict(name='Bus-MK', brand_id=brand.id))
        bus = self.env['fleet.vehicle'].create(dict(model_id=model.id, seats=12, license_plate='OMR-MK'))
        trip = self.env['mk.edu.trip'].create(dict(name='Bus-MK', vehicle_id=bus.id, capacity=10,
                                                   departure=fields.Datetime.now(), driver_id=self.teacher.partner_id.id,
                                                   supervisor_id=self.director.id))
        self.link(rec.student_id, self.other, 'pickup').write({'collect': True})
        seat = self.school['mk.edu.passenger'].create(dict(trip_id=trip.id, enrollment_id=rec.id,
                                                         seat=1, stop='Gate', collector_id=self.other.partner_id.id))
        seat.action_board()
        seat.action_deliver()
        self.assertEqual(seat.state, 'done')

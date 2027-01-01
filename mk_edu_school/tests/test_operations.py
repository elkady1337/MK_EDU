from datetime import timedelta

from lxml import html
from psycopg2.errors import UniqueViolation

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import HttpCase, TransactionCase, new_test_user
from odoo.tools.binary import BinaryBytes
from odoo.tools import mute_logger


class SchoolScenario:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()

        def user(login, groups):
            return new_test_user(cls.env, login=login, name=login + '-MK', groups=groups,
                                 context={'no_reset_password': True}, password=login)

        cls.director = user('director', 'mk_edu.group_manager,account.group_account_invoice,survey.group_survey_manager')
        cls.teacher = user('educator', 'mk_edu.group_teacher')
        cls.doctor = user('clinic', 'mk_edu_school.group_clinic')
        cls.learner = user('learner', 'base.group_portal')
        cls.parent = user('family', 'base.group_portal')
        cls.other = user('neighbour', 'base.group_portal')
        cls.school = cls.env(user=cls.director.id, su=False)
        cls.year = cls.school['mk.edu.year'].create({
            'name': 'Senior year-MK', 'date_start': cls.today - timedelta(days=180),
            'date_end': cls.today + timedelta(days=20),
        })
        cls.campus = cls.school['mk.edu.campus'].create({'name': 'Nile campus-MK'})
        cls.section = cls.school['mk.edu.section'].create({
            'name': 'Senior class-MK', 'year_id': cls.year.id, 'teacher_id': cls.teacher.id,
            'capacity': 2, 'terminal': True, 'campus_id': cls.campus.id,
        })
        cls.request = cls.school['mk.edu.admission'].create({
            'name': 'Nile pupil-MK', 'number': 'MK-S12', 'birth_date': '2009-01-03',
            'section_id': cls.section.id, 'guardian_id': cls.parent.partner_id.id,
            'interview': fields.Datetime.now(), 'decision': 'Accepted', 'tuition': 1000, 'discount': 10,
        })

    def admit(self):
        self.request.action_review()
        self.request.action_wait()
        self.request.action_accept()
        record = self.request.enrollment_id
        self.assertEqual(record.state, 'active')
        return record

    def link(self, student, user, role):
        return self.school['mk.edu.delegation'].create({
            'student_id': student.id, 'partner_id': user.partner_id.id, 'role': role,
            'expires': self.today + timedelta(days=5),
        })

    def finish(self, record, score=86):
        self.school['mk.edu.attendance'].create({'enrollment_id': record.id, 'status': 'present', 'date': self.today})
        self.school['mk.edu.grade'].create({'enrollment_id': record.id, 'subject': 'Math', 'date': self.today,
                                            'assessment': 'Final-MK', 'score': score})
        record.action_complete()
        record.action_publish()


class TestOperations(SchoolScenario, TransactionCase):

    def test_quality(self):
        item = self.school['mk.edu.quality'].create({
            'name': 'Fire drill-MK', 'year_id': self.year.id, 'campus_id': self.campus.id,
            'responsible_id': self.director.id, 'due': self.today,
        })
        with self.assertRaises(ValidationError):
            item.action_submit()
        item.evidence = BinaryBytes(b'School drill checklist', 'Checklist-MK.txt')
        item.action_submit()
        item.finding = 'Repeat'
        with self.assertRaises(ValidationError):
            item.action_sign()
        reviewer = item.with_user(self.env.ref('base.user_admin'))
        reviewer.action_revise()
        item.correction = 'Evidence updated'
        item.action_submit()
        reviewer.finding = 'Verified'
        reviewer.action_sign()
        self.assertEqual(item.state, 'done')
        with self.assertRaises(ValidationError):
            item.write({'finding': 'Changed'})

    def test_quiz_import(self):
        record = self.admit()
        self.link(record.student_id, self.learner, 'student')
        quiz = self.school['survey.survey'].create({
            'title': 'Knowledge check-MK', 'scoring_type': 'scoring_without_answers',
            'users_login_required': True, 'is_time_limited': True, 'time_limit': 20,
            'is_attempts_limited': True, 'attempts_limit': 1,
        })
        question = self.school['survey.question'].create({
            'survey_id': quiz.id, 'title': 'Two plus two?', 'question_type': 'simple_choice',
            'suggested_answer_ids': [
                Command.create({'value': '4', 'is_correct': True, 'answer_score': 1}),
                Command.create({'value': '3', 'is_correct': False, 'answer_score': 0}),
            ],
        })
        attempt = quiz._create_answer(partner=self.learner.partner_id)
        attempt._save_lines(question, question.suggested_answer_ids.filtered('is_correct').id)
        attempt._mark_done()
        task = self.school['mk.edu.task'].create({
            'name': 'Numbers-MK', 'subject': 'Math', 'section_id': self.section.id,
            'kind': 'quiz', 'due': self.today + timedelta(days=1), 'maximum': 20, 'quiz_id': quiz.id,
        })
        with self.assertRaises(AccessError):
            task.with_user(self.teacher).action_import_quiz()
        task.action_import_quiz()
        task.action_import_quiz()
        answers = self.school['mk.edu.submission'].search([('task_id', '=', task.id)])
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers.score, 20)
        self.assertFalse(record.grade_ids)
        answers.action_mark()
        self.assertEqual(record.average, 100)

    def test_application_to_graduation(self):
        terms = self.env['account.payment.term'].create({
            'name': 'Two instalments-MK', 'line_ids': [
                Command.create({'value': 'percent', 'value_amount': 50, 'nb_days': days}) for days in (0, 30)
            ],
        })
        self.request.write({'term_id': terms.id})
        record = self.admit()
        self.link(record.student_id, self.parent, 'guardian')
        family = self.env['mk.edu.delegation'].with_user(self.parent)
        record.action_invoice()
        invoice = record.invoice_id
        invoice.action_post()
        self.assertEqual(invoice.amount_untaxed, 900)
        self.assertEqual(len(invoice.line_ids.filtered(lambda l: l.display_type == 'payment_term')), 2)
        schedule = family._portal_data('guardian')[0]['schedule']
        self.assertEqual(len(schedule), 2)
        self.assertAlmostEqual(sum(row[2] for row in schedule), invoice.amount_residual)
        self.link(record.student_id, self.other, 'guardian')
        self.assertFalse(family.with_user(self.other)._portal_data('guardian')[0]['schedule'])
        payment = self.school['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({'payment_date': self.today, 'amount': invoice.amount_total})
        payment.action_create_payments()
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))
        self.assertEqual([row[3] for row in family._portal_data('guardian')[0]['schedule']], ['paid', 'paid'])
        self.assertFalse(family._portal_data()[0]['grades'])
        self.finish(record)
        record.action_graduate()
        self.assertTrue(record.certificate)
        self.assertEqual(family._portal_data()[0]['average'], 86)
        self.assertEqual(family._portal_data()[0]['certificate'], record.certificate)
        report, _ = self.env['ir.actions.report']._render_qweb_html('mk_edu_school.certificate_action', record.ids)
        self.assertIn(record.certificate, report.decode())
        self.assertIn(self.campus.name, report.decode())
        with self.assertRaises(ValidationError):
            record.action_graduate()
        with self.assertRaises(ValidationError):
            record.write({'certificate': 'invalid'})
        self.assertTrue(record.action_refund())
        wizard = self.school['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({'reason': 'Refund-MK', 'journal_id': invoice.journal_id.id})
        wizard.refund_moves()
        self.assertEqual(wizard.new_move_ids.move_type, 'out_refund')
        self.assertEqual(wizard.new_move_ids.amount_total, invoice.amount_total)

    def test_rejection(self):
        with self.assertRaises(ValidationError):
            self.request.write({'state': 'done'})
        self.request.action_review()
        self.request.action_reject()
        self.assertFalse(self.request.enrollment_id)
        with self.assertRaises(ValidationError):
            self.request.action_accept()

    def test_decision_controls(self):
        self.request.action_review()
        with self.assertRaises(ValidationError):
            self.request.write({'number': 'OTHER'})
        with self.assertRaises(AccessError):
            self.request.with_user(self.teacher).action_accept()
        self.request.action_accept()
        with self.assertRaises(ValidationError):
            self.request.action_accept()
        record = self.request.enrollment_id
        with self.assertRaises(ValidationError):
            record.write({'discount': 90})
        with self.assertRaises(ValidationError):
            record.action_complete()

    def test_exit_clearance(self):
        record = self.admit()
        book = self.school['mk.edu.book'].create({'name': 'Atlas-MK', 'barcode': 'B002'})
        loan = self.school['mk.edu.loan'].create({'book_id': book.id, 'enrollment_id': record.id,
                                                'issued': self.today, 'due': self.today})
        record.exit_reason = 'Change of residence'
        with self.assertRaises(ValidationError):
            record.action_withdraw()
        loan.action_return()
        record.action_withdraw()
        self.assertEqual(record.state, 'withdrawn')

    def test_two_children(self):
        first = self.admit()
        second = self.request.copy({'name': 'Younger pupil-MK', 'number': 'N-50'})
        second.action_review()
        second.action_accept()
        self.link(first.student_id, self.parent, 'guardian')
        link = self.link(second.enrollment_id.student_id, self.parent, 'guardian')
        family = self.env['mk.edu.delegation'].with_user(self.parent)
        self.assertEqual({row['id'] for row in family._portal_data()}, {first.id, second.enrollment_id.id})
        link.active = False
        self.assertEqual([row['id'] for row in family._portal_data()], [first.id])

    def test_pending_mark(self):
        self.request.tuition = 0
        record = self.admit()
        task = self.school['mk.edu.task'].create({
            'name': 'Course work-MK', 'subject': 'Math', 'section_id': self.section.id, 'due': self.today,
        })
        submission = self.school['mk.edu.submission'].create({
            'task_id': task.id, 'enrollment_id': record.id, 'answer': 'Nine', 'score': 70,
        })
        self.school['mk.edu.attendance'].create({'enrollment_id': record.id, 'status': 'late', 'date': self.today})
        with self.assertRaises(ValidationError):
            record.action_complete()
        submission.action_mark()
        with self.assertRaises(ValidationError):
            submission.grade_id.write({'score': 100})
        record.action_complete()
        self.assertEqual(record.average, 70)

    def test_failed_graduation(self):
        self.request.tuition = 0
        record = self.admit()
        self.finish(record, 35)
        with self.assertRaises(ValidationError):
            record.action_graduate()

    def test_promotion(self):
        self.section.terminal = False
        self.request.tuition = 0
        record = self.admit()
        self.finish(record)
        year = self.year.copy({'name': 'Next year-MK', 'date_start': self.today + timedelta(days=50),
                               'date_end': self.today + timedelta(days=300)})
        section = self.section.copy({'name': 'Final section-MK', 'year_id': year.id, 'terminal': True})
        record.next_section_id = section
        record.action_promote()
        self.assertEqual(record.successor_id.student_id, record.student_id)
        self.assertFalse(record.successor_id.grade_ids)
        with self.assertRaises(ValidationError):
            record.action_promote()
        successor = record.successor_id
        successor.tuition = 1000
        successor.action_enroll()
        date = year.date_start
        self.school['mk.edu.attendance'].create({'enrollment_id': successor.id, 'status': 'present', 'date': date})
        self.school['mk.edu.grade'].create({'enrollment_id': successor.id, 'date': date, 'subject': 'Math',
                                            'assessment': 'Final-MK', 'score': 95})
        with self.assertRaises(ValidationError):
            successor.action_complete()
        successor.action_invoice()
        with self.assertRaises(ValidationError):
            successor.action_complete()
        successor.invoice_id.action_post()
        successor.action_complete()

    def test_timetable_and_leave(self):
        record = self.admit()
        room = self.school['mk.edu.room'].create({'name': 'North hall-MK', 'campus_id': self.campus.id, 'capacity': 5})
        term = self.school['mk.edu.term'].create({'name': 'Autumn-MK', 'year_id': self.year.id,
                                                  'start': self.year.date_start, 'end': self.year.date_end})
        lesson = self.school['mk.edu.lesson'].create({
            'name': 'Arabic-MK', 'section_id': self.section.id, 'room_id': room.id,
            'date': self.today, 'period': 2, 'term_id': term.id,
        })
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation):
            lesson.copy()
        lesson.with_user(self.teacher).action_roll()
        lesson.with_user(self.teacher).action_roll()
        self.assertEqual(len(record.attendance_ids), 1)
        record.attendance_ids.write({'status': 'absent'})
        case = self.school['mk.edu.care'].create({'enrollment_id': record.id, 'date': self.today,
                                                  'kind': 'leave', 'note': 'Leave-MK', 'response': 'Approved'})
        case.action_approve()
        self.assertEqual(record.attendance_ids.status, 'excused')

    def test_clinic_private(self):
        record = self.admit()
        visit = self.env['mk.edu.clinic'].with_user(self.doctor).create({
            'student_id': record.student_id.id, 'note': 'Routine visit-MK', 'followup': 'Closed',
        })
        visit.action_close()
        self.env.invalidate_all()
        for user in [self.director, self.teacher, self.parent]:
            with self.assertRaises(AccessError):
                visit.with_user(user).read(['note'])

    def test_bus_pickup(self):
        record = self.admit()
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Nile Motors-MK'})
        model = self.env['fleet.vehicle.model'].create({'name': 'Minibus-MK', 'brand_id': brand.id})
        bus = self.env['fleet.vehicle'].create({'model_id': model.id, 'seats': 12, 'license_plate': 'BUS-MK'})
        trip = self.env['mk.edu.trip'].create({'name': 'River route-MK', 'vehicle_id': bus.id, 'capacity': 10,
                                               'departure': fields.Datetime.now(), 'driver_id': self.teacher.partner_id.id,
                                               'supervisor_id': self.director.id})
        data = {'trip_id': trip.id, 'enrollment_id': record.id, 'stop': 'Gate', 'collector_id': self.other.partner_id.id}
        with self.assertRaises(ValidationError):
            self.school['mk.edu.passenger'].create(dict(data, seat=11))
        item = self.school['mk.edu.passenger'].create(dict(data, seat=3))
        self.link(record.student_id, self.parent, 'guardian')
        family = self.env['mk.edu.delegation'].with_user(self.parent)
        item.action_board()
        self.assertEqual(family._portal_data('guardian')[0]['trips'][0][2:], (3, 'aboard'))
        with self.assertRaises(ValidationError):
            item.action_deliver()
        self.link(record.student_id, self.other, 'pickup').write({'collect': True})
        item.action_deliver()
        self.assertEqual(item.state, 'done')
        self.assertFalse(self.env['mk.edu.delegation'].with_user(self.other)._portal_data())

    def test_services(self):
        record = self.admit()
        book = self.school['mk.edu.book'].create({'name': 'Atlas-MK', 'barcode': 'B001'})
        loan = self.school['mk.edu.loan'].create({'book_id': book.id, 'enrollment_id': record.id,
                                                'issued': self.today, 'due': self.today})
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation):
            loan.copy()
        loan.action_return()
        self.assertTrue(loan.returned)
        room = self.school['mk.edu.room'].create({'name': 'Dorm A-MK', 'kind': 'bed',
                                                  'campus_id': self.campus.id, 'capacity': 2})
        stay = self.school['mk.edu.stay'].create({'room_id': room.id, 'bed': 1, 'enrollment_id': record.id})
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation):
            stay.copy()
        family = self.env['mk.edu.delegation'].with_user(self.parent)
        self.link(record.student_id, self.parent, 'guardian')
        self.assertEqual(family._portal_data('guardian')[0]['stays'], [self.today])
        stay.action_leave()
        self.assertFalse(family._portal_data('guardian')[0]['stays'])
        product = self.env['product.product'].create({'name': 'Lunch-MK'})
        order = self.school['mk.edu.meal'].create({'enrollment_id': record.id, 'product_id': product.id})
        order.action_serve()
        self.assertEqual(order.state, 'done')
        self.assertEqual(family._portal_data('guardian')[0]['meals'][0][-1], 'done')
        with self.assertRaises(ValidationError):
            order.action_serve()

    def test_service_menus(self):
        for name in ['transport', 'library', 'digital', 'canteen', 'housing']:
            self.assertFalse(self.env.ref('mk_edu_school.' + name).parent_id)

    def test_exit_and_indicators(self):
        record = self.admit()
        self.assertEqual(self.section.remaining, 1)
        with self.assertRaises(ValidationError):
            record.action_withdraw()
        record.exit_reason = 'Transfer to another school'
        record.action_withdraw()
        self.assertEqual(self.section.remaining, 2)
        with self.assertRaises(ValidationError):
            record.action_complete()
        second = self.request.copy({'name': 'Replacement-MK', 'number': 'N-99'})
        second.action_review()
        second.action_accept()
        self.assertEqual(second.enrollment_id.seat, 1)

    def test_required_exam(self):
        self.request.tuition = 0
        record = self.admit()
        task = self.school['mk.edu.task'].create({
            'name': 'Science exam-MK', 'subject': 'Science', 'section_id': self.section.id,
            'kind': 'exam', 'due': self.today,
        })
        self.school['mk.edu.attendance'].create({'enrollment_id': record.id, 'status': 'present', 'date': self.today})
        with self.assertRaises(ValidationError):
            record.action_complete()
        self.school['mk.edu.grade'].create({'enrollment_id': record.id, 'subject': task.subject,
                                           'assessment': task.name, 'score': 95, 'date': self.today})
        record.action_complete()
        record.action_publish()
        record.action_graduate()
        self.assertEqual(self.section.attendance_rate, 100)
        self.assertEqual(self.section.pass_rate, 100)
        self.assertEqual(self.section.graduates, 1)

    def test_separate_companies(self):
        company = self.env['res.company'].create({'name': 'West branch-MK'})
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.school['mk.edu.campus'].create({'company_id': company.id, 'name': 'West site-MK'})

    def test_actual_menus(self):
        roots = self.env['ir.ui.menu'].with_user(self.director).get_user_roots()
        for menu in ('transport', 'library', 'digital', 'canteen', 'housing'):
            self.assertIn(self.env.ref('mk_edu_school.' + menu).id, roots.ids)
        self.assertNotIn(self.env.ref('mk_edu_school.clinic_root').id, roots.ids)


class TestSchoolPortal(SchoolScenario, HttpCase):

    def test_public_inquiry(self):
        page = self.url_open('/school')
        self.assertEqual(page.status_code, 200)
        self.assertIn('عن المدرسة', page.text)
        self.assertNotIn('/web/session/logout', page.text)
        csrf = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')[0]
        for _ in range(2):
            page = self.url_open('/school/inquiry', data={
                'contact': 'School visitor-MK', 'phone': '00000001234', 'stage': 'middle', 'csrf_token': csrf,
            })
            self.assertIn('استلمنا طلب التواصل', page.text)
        items = self.school['mk.edu.inquiry'].search([('phone', '=', '00000001234')])
        self.assertEqual(len(items), 1)
        with self.assertRaises(AccessError):
            items.with_user(self.parent).read(['phone'])

    def test_parent_read_only(self):
        record = self.admit()
        self.link(record.student_id, self.parent, 'guardian')
        self.link(record.student_id, self.learner, 'student')
        record.action_invoice()
        record.invoice_id.action_post()
        task = self.school['mk.edu.task'].create({
            'name': 'Map-MK', 'subject': 'Geography', 'section_id': self.section.id, 'due': self.today,
        })
        self.authenticate('family', 'family')
        page = self.url_open('/my/parent')
        self.assertIn(record.invoice_id.name, page.text)
        self.assertIn('Map-MK', page.text)
        self.assertNotIn('/my/school/submit', page.text)
        self.assertNotIn('Map-MK', self.url_open('/my/student').text)
        self.assertEqual(self.url_open(f'/my/parent?enrollment={record.id + 100}').status_code, 404)
        self.authenticate('learner', 'learner')
        page = self.url_open('/my/student')
        self.assertIn('/my/school/submit', page.text)
        self.assertNotIn(record.invoice_id.name, page.text)
        self.assertNotIn(task.name, self.url_open('/my/parent').text)

    def test_print_reports(self):
        self.request.tuition = 0
        record = self.admit()
        self.finish(record)
        record.action_graduate()
        self.authenticate('director', 'director')
        for report, identifier in [('history', record.student_id.id), ('certificate', record.id)]:
            page = self.url_open(f'/report/html/mk_edu_school.{report}/{identifier}', timeout=60)
            self.assertEqual(page.status_code, 200)
            self.assertIn(record.certificate, page.text)
            self.assertIn('86.00', page.text)

    def test_family_portal(self):
        record = self.admit()
        self.link(record.student_id, self.parent, 'guardian')
        delegate = self.link(record.student_id, self.learner, 'student')
        self.school['mk.edu.notice'].create({'section_id': self.section.id, 'name': 'Field day-MK',
                                             'message': 'Bring water', 'published': True})
        self.school['mk.edu.resource'].create({'section_id': self.section.id, 'name': 'Study guide-MK',
                                               'url': 'https://example.org/study', 'published': True, 'category': 'Math'})
        task = self.env['mk.edu.task'].with_user(self.teacher).create({
            'name': 'Geometry-MK', 'subject': 'Math', 'section_id': self.section.id, 'due': self.today,
        })
        family = self.env['mk.edu.delegation']
        self.env.invalidate_all()
        self.assertFalse(family.with_user(self.other)._portal_data())
        with self.assertRaises(AccessError):
            family.with_user(self.parent)._submit(record.id, task.id, 'invalid')
        with self.assertRaises(AccessError):
            family.with_user(self.learner)._submit(record.id + 50, task.id, 'invalid')
        self.authenticate('learner', 'learner')
        page = self.url_open('/my/school', timeout=60)
        self.assertEqual(page.status_code, 200)
        self.assertIn('Field day-MK', page.text)
        self.assertIn('Study guide-MK', page.text)
        csrf = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')[0]
        result = self.url_open('/my/school/submit', data={
            'task': task.id, 'enrollment': record.id, 'answer': 'Seven', 'csrf_token': csrf,
        })
        self.assertEqual(result.status_code, 200)
        submission = self.env['mk.edu.submission'].with_user(self.teacher).search([('task_id', '=', task.id)])
        self.assertEqual(submission.answer, 'Seven')
        submission.write({'score': 95, 'feedback': 'Good'})
        submission.action_mark()
        self.assertEqual(record.average, 95)
        self.assertIsNone(family.with_user(self.parent)._portal_data()[0]['average'])
        delegate.expires = self.today - timedelta(days=1)
        self.assertFalse(family.with_user(self.learner)._portal_data())

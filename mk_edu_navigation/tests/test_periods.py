from datetime import timedelta

from lxml import html

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.addons.mk_edu_school.tests.test_operations import SchoolScenario


class PeriodScenario(SchoolScenario):
    def lessons(self):
        room = self.school['mk.edu.room'].create(dict(name='R1', kind='class', campus_id=self.campus.id, capacity=4))
        term = self.school['mk.edu.term'].create(dict(name='Term', year_id=self.year.id,
                                                     start=self.year.date_start, end=self.year.date_end))
        return self.school['mk.edu.lesson'].create([
            dict(name=subject, section_id=self.section.id, term_id=term.id, room_id=room.id,
                 date=self.today, period=index) for index, subject in enumerate(['Science', 'Art'], 1)
        ])


@tagged('post_install', '-at_install')
class TestPeriods(PeriodScenario, TransactionCase):
    def test_pending_roster(self):
        reg = self.admit()
        first, second = self.lessons().with_user(self.teacher)
        self.assertEqual(first.pending_roll_ids.ids, [reg.id])
        self.assertFalse(first.period_roll_ids)
        first._save_roll({reg.id: 'absent'})
        self.assertEqual(first.pending_count, 0)
        self.assertEqual(second.pending_count, 1)
        self.assertFalse(second.period_roll_ids)

    def test_journey(self):
        reg = self.admit()
        family = self.link(reg.student_id, self.parent, 'guardian').with_user(self.parent)
        self.link(reg.student_id, self.other, 'guardian')
        self.link(reg.student_id, self.learner, 'student')
        first, second = self.lessons().with_user(self.teacher)
        first.action_period_roll()
        second._save_roll({reg.id: 'absent'})
        second.action_period_roll()
        self.assertEqual(second._period_values(), {reg.id: 'absent'})
        self.assertEqual(first._period_values(), {reg.id: 'present'})
        self.assertEqual(len(family._portal_data('guardian')[0]['periods']), 2)
        self.assertFalse(reg.attendance_ids)
        with self.assertRaises(ValidationError):
            first._save_roll({reg.id + 19: 'present'})
        with self.assertRaises(AccessError):
            first.with_user(self.parent).action_period_roll()
        reg.action_invoice()
        reg.invoice_id.action_post()
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Academy Motors'})
        model = self.env['fleet.vehicle.model'].create({'name': 'Bus', 'brand_id': brand.id})
        bus = self.env['fleet.vehicle'].create({'model_id': model.id, 'seats': 14})
        contract = self.school['mk.edu.agreement'].create(dict(
            enrollment_id=reg.id, name='Route A', vehicle_id=bus.id, start=self.today, end=self.today, amount=150))
        with self.assertRaises(AccessError):
            contract.with_user(self.teacher).action_accept()
        service = self.env['product.product'].create(dict(name='Bus Service', type='service'))
        contract.product_id = service
        contract.action_accept()
        self.assertEqual(contract.invoice_id.invoice_line_ids.product_id.id, service.id)
        move = contract.invoice_id
        self.assertEqual(move.state, 'draft')
        self.assertEqual(move.partner_id, reg.student_id.guardian_id)
        self.assertEqual(move.amount_untaxed, 150)
        self.assertNotEqual(move, reg.invoice_id)
        self.assertFalse(family._portal_data('guardian')[0]['bus_bills'])
        for action in (contract.action_accept, contract.action_bill_existing):
            with self.assertRaises(ValidationError):
                action()
        with self.assertRaises(ValidationError):
            contract.write({'invoice_id': False})
        move.action_post()
        self.assertAlmostEqual(reg.student_id.billed_total, move.amount_total + reg.invoice_id.amount_total)
        self.assertEqual(family._portal_data('guardian')[0]['bus_bills'][0][3], move.amount_total)
        self.assertFalse(family.with_user(self.other)._portal_data('guardian')[0]['bus_bills'])
        self.assertFalse(family.with_user(self.learner)._portal_data('student')[0]['bus_bills'])
        for bill in (move, reg.invoice_id):
            self.school['account.payment.register'].with_context(
                active_model='account.move', active_ids=bill.ids,
            ).create({'payment_date': self.today, 'amount': bill.amount_total}).action_create_payments()
            self.assertEqual(bill.amount_residual, 0)
        self.assertEqual(family._portal_data('guardian')[0]['bus_bills'][0][3], 0)
        self.finish(reg)
        reg.action_graduate()
        self.assertTrue(reg.certificate)
        cohort = self.school['mk.edu.alumni'].create(dict(name='Graduates', year_id=self.year.id, fee=20))
        cohort.action_collect()
        self.assertEqual(cohort.graduate_ids, reg)
        portal = family.with_user(self.learner)
        with self.assertRaises(AccessError):
            portal._post_to_board(reg.id, cohort.id, 'Hello')
        cohort.discussion = True
        with self.assertRaises(AccessError):
            family._post_to_board(reg.id, cohort.id, 'Hello')
        for _ in range(2):
            portal._post_to_board(reg.id, cohort.id, 'Hello')
        self.assertEqual(len(cohort.post_ids), 1)
        self.assertFalse(cohort.post_ids.published)
        cohort.post_ids.write(dict(published=True, reply='Welcome'))
        self.assertEqual(portal._portal_data('student')[0]['boards'][0]['posts'], [('Hello', True, 'Welcome')])
        cohort.action_invoice()
        self.assertEqual(cohort.invoice_ids.amount_untaxed, 20)
        with self.assertRaises(ValidationError):
            cohort.action_invoice()
        self.assertEqual(family._portal_data('guardian')[0]['certificate'], reg.certificate)
        with self.assertRaises(ValidationError):
            second.period_roll_ids.write({'status': 'late'})

    def test_homework(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        learner = self.env['mk.edu.delegation'].with_user(self.learner)
        task = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='English',
            name='Write', due=self.today - timedelta(days=1), grace_days=1, extra_tries=1,
            target_ids=[Command.set(reg.ids)]))
        for answer in ['A', 'A', 'B', 'C']:
            learner._submit(reg.id, task.id, answer)
        self.assertEqual(task.submission_ids.answer, 'A')
        self.assertEqual(task.submission_ids.latest_answer, 'B')
        self.assertFalse(learner._portal_data('student')[0]['tasks'][0]['submit'])
        self.assertEqual(task.submission_ids.with_user(self.teacher).latest_answer, 'B')
        self.assertEqual(len(task.submission_ids.revision_ids), 1)
        with self.assertRaises(ValidationError):
            task.write({'target_ids': [Command.clear()]})
        session = self.school['mk.edu.exam.session'].create(dict(name='Finals', section_id=self.section.id,
                                                                 start=self.today, end=self.today))
        exam = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='Art',
            name='Colors', kind='exam', exam_session_id=session.id, due=self.today))
        self.assertEqual(session.task_ids, exam)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            exam.grace_days = 1

    def test_intake_and_books(self):
        self.section.entry_min = 20
        with self.assertRaises(ValidationError):
            self.request.action_review()
        self.section.entry_min = 0
        self.section.applications_to = self.today - timedelta(days=1)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.request.copy(dict(number='Expired'))
        reg = self.admit()
        books = self.school['mk.edu.book'].create([dict(name='Art', isbn='AB', barcode=code)
                                                   for code in ('AB-1', 'AB-2')])
        self.school['mk.edu.loan'].create(dict(enrollment_id=reg.id, book_id=books[0].id,
                                               issued=self.today, due=self.today))
        self.assertEqual(books[1].total_copies, 2)
        self.assertEqual(books[1].available_copies, 1)
        room = self.school['mk.edu.room'].create(dict(name='H1', campus_id=self.campus.id, capacity=8))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            room.parent_id = room

    def test_paper(self):
        from odoo.addons.mk_edu_omr.tests.test_optical import mark

        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        family = self.env['mk.edu.delegation'].with_user(self.learner)
        task = self.school['mk.edu.task'].create(dict(section_id=self.section.id, name='Physics',
            subject='Science', kind='exam', due=self.today))
        sheet = self.school['mk.edu.sheet'].create(dict(name='Form', task_id=task.id,
            questions=10, choices='4', answer_key='ABCDABCDAB'))
        sheet.action_issue()
        scan = sheet.scan_ids
        with self.assertRaises(AccessError):
            family._student_scan(reg.id, scan.id)
        sheet.learner_upload = True
        sheet.learner_result = True
        with self.assertRaises(AccessError):
            family.with_user(self.parent)._student_scan(reg.id, scan.id)
        with self.assertRaises(ValidationError):
            family._upload_paper(reg.id, scan.id, b'not valid')
        self.assertFalse(scan.image)
        family._upload_paper(reg.id, scan.id, mark(bytes(scan.paper), sheet.answer_key))
        self.assertEqual(scan.state, 'ready')
        with self.assertRaises(AccessError):
            family._student_scan(reg.id, scan.id)
        scan.action_post()
        def result():
            return family._portal_data('student')[0]['tasks'][0]['papers'][0]['result']
        self.assertFalse(result())
        reg.action_invoice()
        reg.invoice_id.action_post()
        self.finish(reg)
        self.assertEqual(float(result()), 100)

    def test_school_services(self):
        reg = self.admit()
        self.assertEqual(self.campus.total_seats, self.section.capacity)
        self.assertEqual(self.campus.available_seats, self.section.capacity - 1)
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        family = self.env['mk.edu.delegation']
        notice = self.school['mk.edu.notice'].create(dict(name='Family', message='Meeting',
            published=True, audience='guardian', section_id=self.section.id))
        self.assertFalse(family.with_user(self.learner)._portal_data('student')[0]['notices'])
        with self.assertRaises(AccessError):
            family.with_user(self.learner)._acknowledge(reg.id, notice.id)
        self.assertTrue(family.with_user(self.parent)._portal_data('guardian')[0]['notices'])
        group = self.school['mk.edu.resource.group'].create(dict(name='STEM'))
        child = group.create(dict(name='Science', parent_id=group.id))
        resource = self.school['mk.edu.resource'].create(dict(section_id=self.section.id,
            name='Lab', category='Science', group_id=child.id, url='https://example.org/lab'))
        self.assertEqual(group.total, 1)
        self.assertEqual(resource.search(group.action_contents()['domain']), resource)
        case = self.school['mk.edu.care'].create(dict(enrollment_id=reg.id, kind='support',
            note='Review', response='Resolved', date=self.today))
        case.action_approve()
        self.assertEqual(case.decision_uid.id, self.director.id)
        self.assertTrue(case.decision_at)

    def test_limits(self):
        reg = self.admit()
        first, second = self.lessons()
        for vals in ({}, {reg.id: 'invalid'}):
            with self.assertRaises(ValidationError):
                first._save_roll(vals)
        other = self.section.copy(dict(name='Other'))
        foreign = first.copy(dict(section_id=other.id, period=4))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.school['mk.edu.period.attendance'].create(dict(
                lesson_id=foreign.id, enrollment_id=reg.id, status='absent'))
        if self.year.date_end > self.today:
            future = second.copy(dict(date=self.today + timedelta(days=1)))
            with self.assertRaises(ValidationError):
                future.action_period_roll()


@tagged('post_install', '-at_install')
class TestPeriodPortal(PeriodScenario, HttpCase):
    def test_public_window(self):
        self.section.write(dict(intake_public=True, intake_label='Spring ABC', intake_stage='primary'))
        page = self.url_open('/school')
        self.assertIn('Spring ABC', page.text)
        form = html.fromstring(page.content).xpath('//form[@action="/school/window"]')[0]
        vals = {i.get('name'): i.get('value') for i in form.xpath('.//input[@type="hidden"]')}
        vals.update(contact='Guest', phone='000001234567')
        for _ in range(2):
            self.assertEqual(self.url_open('/school/window', data=vals).status_code, 200)
        items = self.school['mk.edu.inquiry'].search([('intake_id', '=', self.section.id)])
        self.assertEqual(len(items), 1)
        self.assertEqual(items.action_start_admission()['context']['default_section_id'], self.section.id)
        self.section.intake_public = False
        self.assertEqual(self.url_open('/school/window', data=vals).status_code, 404)

    def test_teacher_family(self):
        reg = self.admit()
        self.link(reg.student_id, self.parent, 'guardian')
        self.link(reg.student_id, self.learner, 'student')
        first, second = self.lessons()
        self.authenticate('educator', 'educator')
        page = self.url_open('/my/teacher?section=%s&day=%s' % (self.section.id, self.today))
        forms = html.fromstring(page.content).xpath('//form[@action="/my/teacher/period"]')
        self.assertEqual(len(forms), 2)
        for form, status in zip(forms, ('present', 'late')):
            vals = {i.get('name'): i.get('value') for i in form.xpath('.//input[@type="hidden"]')}
            vals['mark_%s' % reg.id] = status
            result = self.url_open('/my/teacher/period', data=vals)
            self.assertEqual(result.status_code, 200)
        self.assertEqual(second._period_values(), {reg.id: 'late'})
        self.assertEqual(first._period_values(), {reg.id: 'present'})
        for login, route in [('family', 'parent'), ('learner', 'student')]:
            self.authenticate(login, login)
            page = self.url_open('/my/%s?enrollment=%s' % (route, reg.id))
            self.assertIn('حضور الحصص حسب المادة', page.text)
            self.assertIn('متأخر', page.text)


from lxml import html

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.addons.mk_edu_school.tests.test_operations import SchoolScenario


@tagged('post_install', '-at_install')
class TestInside(SchoolScenario, TransactionCase):
    def two_students(self):
        other = self.request.copy(dict(name='Second', number='S-02'))
        first = self.admit()
        other.action_review()
        other.action_accept()
        return first, other.enrollment_id

    def test_deadlines(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        portal = self.env['mk.edu.delegation'].with_user(self.learner)
        task = self.school['mk.edu.task'].create(dict(name='Map', subject='Art', kind='homework',
            delivery_state='draft', section_id=self.section.id, due=self.today))
        self.assertFalse(portal._portal_data('student')[0]['tasks'])
        with self.assertRaises(AccessError):
            portal._submit(reg.id, task.id, 'Before')
        outcomes = self.school['mk.edu.learning.outcome'].with_user(self.teacher)
        outcomes.create(dict(task_id=task.id, name='Color', weight=60))
        with self.assertRaises(ValidationError):
            task.action_publish_homework()
        outcomes.create(dict(task_id=task.id, name='Key', weight=40))
        task.with_user(self.teacher).action_publish_homework()
        self.assertEqual(task.missing_ids, reg)
        for who in [self.teacher, self.director]:
            with self.assertRaises(ValidationError):
                task.with_user(who).action_close_homework()
        with self.assertRaises(AccessError):
            task.with_user(self.teacher).write({'override_note': 'x'})
        task.override_note = 'Schedule change'
        task.action_close_homework()
        self.assertEqual(task.closed_by.id, self.director.id)
        self.assertFalse(portal._portal_data('student')[0]['tasks'][0]['submit'])
        with self.assertRaises(AccessError):
            portal._submit(reg.id, task.id, 'After')
        with self.assertRaises(ValidationError):
            task.write(dict(delivery_state='open'))

    def test_statistics(self):
        first, second = self.two_students()
        task = self.school['mk.edu.task'].create(dict(name='Weekly', subject='Math', maximum=20,
            section_id=self.section.id, kind='exam', due=self.today))
        self.assertEqual(task.grade_count, 0)
        for reg, score in [(first, 9), (second, 10)]:
            self.school['mk.edu.grade'].create(dict(enrollment_id=reg.id, score=score,
                subject='Math', assessment='Weekly', maximum=20, date=self.today))
        task = task.with_user(self.teacher)
        self.assertEqual(task.grade_count, 2)
        self.assertEqual((task.grade_min, task.grade_max, task.grade_span), (9, 10, 1))
        self.assertEqual((task.grade_median, task.grade_mean), (9.5, 9.5))
        self.assertAlmostEqual(task.grade_variance, 0.5)
        self.assertAlmostEqual(task.grade_deviation, 0.71, places=2)
        self.assertIn('44٪ إلى أقل من 63٪   ·   2', task.grade_distribution)
        with self.assertRaises(AccessError):
            task.with_user(self.parent).read(['grade_mean'])

    def test_route(self):
        first, second = self.two_students()
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Academy Motors'})
        model = self.env['fleet.vehicle.model'].create({'name': 'Bus', 'brand_id': brand.id})
        bus = self.env['fleet.vehicle'].create({'model_id': model.id, 'seats': 1})
        route = self.school['mk.edu.bus.route'].create(dict(name='West', vehicle_id=bus.id,
            start=self.today, end=self.today, cost=150))
        self.assertEqual(route.action_apply()['context']['default_amount'], 150)
        contracts = self.school['mk.edu.agreement'].create([
            dict(enrollment_id=e.id, route_id=route.id, amount=1) for e in (first, second)])
        self.assertEqual(contracts[0].amount, 150)
        with self.assertRaises(ValidationError):
            contracts[0].action_accept()
        contracts.write(dict(pickup_point='C'))
        contracts[0].action_accept()
        self.assertEqual(contracts[0].invoice_id.amount_untaxed, 150)
        self.assertEqual(route.remaining, 0)
        with self.assertRaises(ValidationError):
            contracts[1].action_accept()
        self.assertFalse(contracts[1].invoice_id)
        with self.assertRaises(AccessError):
            route.with_user(self.teacher).action_apply()

    def test_personal_formula(self):
        reg = self.admit()
        formula = self.school['mk.edu.metric.formula'].create(dict(name='Share', numerator='حضور',
            denominator='غياب دون عذر', operator='share'))
        board = self.school['mk.edu.dashboard']
        zero = {label: {'count': 0} for label in ('حضور', 'غياب دون عذر')}
        self.assertEqual(formula._evaluate(zero)['result'], '—')
        before = board.indicators_period()['calculated'][0]['first']['count']
        self.school['mk.edu.attendance'].create(dict(enrollment_id=reg.id, status='present', date=self.today))
        current = board.indicators_period()['calculated'][0]
        self.assertEqual(current['first']['count'], before + 1)
        expected = 100 * (before + 1) / (before + 1 + current['second']['count'])
        self.assertEqual(current['result'], f'{expected:.1f}٪')
        self.assertFalse(board.with_user(self.teacher).indicators_period()['calculated'])
        with self.assertRaises(AccessError):
            formula.with_user(self.teacher).write({'operator': 'sum'})

    def test_skills(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        portal = self.env['mk.edu.delegation'].with_user(self.learner)
        official = self.school['mk.edu.skill'].create(dict(name='Arabic', student_id=reg.student_id.id, progress=75))
        portal._assess(reg.id, 'Arabic', 25)
        portal._assess(reg.id, 'Arabic', 50)
        self.assertEqual(len(portal._portal_data('student')[0]['my_skills']), 2)
        self.assertEqual(official.progress, 75)
        with self.assertRaises(AccessError):
            portal.with_user(self.parent)._assess(reg.id, 'Arabic', 100)
        with self.assertRaises(ValidationError):
            portal._assess(reg.id, 'Arabic', 200)

    def test_hundred(self):
        from odoo.addons.mk_edu_omr.tests.test_optical import mark
        from odoo.tools.binary import BinaryBytes
        self.admit()
        task = self.school['mk.edu.task'].create(dict(name='Long', subject='Math', maximum=100,
            section_id=self.section.id, kind='exam', due=self.today))
        key = 'ABCDE' * 20
        sheet = self.school['mk.edu.sheet'].create(dict(name='A', task_id=task.id,
            questions=100, choices='5', answer_key=key))
        sheet.action_issue()
        scan = sheet.scan_ids
        scan.image = BinaryBytes(mark(bytes(scan.paper), 'B-' + key[2:]), 'hundred.png')
        scan.action_read()
        self.assertEqual((scan.correct_count, scan.wrong_count, scan.blank_count, scan.unclear_count), (98, 1, 1, 0))
        self.assertEqual(scan.issues, '2')
        self.assertEqual(scan.state, 'review')
        scan.image = BinaryBytes(mark(bytes(scan.paper), key, fmt='PDF'), 'hundred.pdf')
        scan.action_read()
        self.assertEqual(scan.detected, key)
        self.assertEqual(scan.score, 100)

    def test_session_time(self):
        from datetime import datetime, time, timedelta
        session = self.school['mk.edu.exam.session'].create(dict(name='Term', section_id=self.section.id,
            start=self.today, end=self.today, category='final'))
        start = datetime.combine(self.today, time(11))
        hour = timedelta(hours=1)
        vals = dict(name='Drawing', subject='Art', section_id=self.section.id, kind='exam', due=self.today,
                    exam_session_id=session.id, exam_start=start, exam_end=start + hour, maximum=100, pass_score=40)
        exams = self.school['mk.edu.task']
        exam = exams.create(vals)
        self.assertIn(exam, exams.search(session.action_exams()['domain']))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            exams.create(dict(vals, name='Overlap'))
        exams.create(dict(vals, name='Next', exam_start=start + hour, exam_end=start + 2 * hour))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            exam.pass_score = 101

    def test_media_overview(self):
        reg = self.admit()
        book = self.school['mk.edu.book'].create(dict(name='Sea', barcode='SEA-TEST', media='audio'))
        loan = self.school['mk.edu.loan'].create(dict(enrollment_id=reg.id, book_id=book.id,
                                                      issued=self.today, due=self.today))
        dash = self.school['mk.edu.dashboard']
        with self.assertRaises(AccessError):
            dash.with_user(self.teacher).media_overview()
        rows = next(card['counts'] for card in dash.media_overview()['cards'] if card['media'] == 'audio')
        for index, row in enumerate(rows):
            records = self.school[row['model']].search(row['domain'])
            self.assertEqual(len(records), row['count'])
            self.assertEqual((book if not index else loan) in records, index in [1, 3, 4])

    def test_panel(self):
        reg = self.admit()
        project = self.school['mk.edu.project'].create(dict(name='Sea', enrollment_id=reg.id,
            supervisor_id=self.teacher.id, due=self.today, registered=self.today, committee_ids=[(4,self.teacher.id)]))
        panel = self.school['mk.edu.panel']
        panel.create(dict(project_id=project.id, member_id=self.teacher.id, role='chair'))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            panel.create(dict(project_id=project.id, member_id=self.director.id, role='reader'))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            project.committee_ids = False

    def test_family_table(self):
        first, second = self.two_students()
        link = self.link(first.student_id, self.parent, 'guardian')
        link.kinship = 'mother'
        sister = self.link(second.student_id, self.parent, 'guardian')
        self.assertFalse(link.collect)
        self.assertEqual(set(link.family_links.ids), {link.id, sister.id})
        sister.active = False
        link.invalidate_recordset(['family_links'])
        self.assertEqual(link.family_links.ids, [link.id])
        with self.assertRaises(AccessError):
            link.with_user(self.teacher).read(['family_links'])

    def test_teaching_load(self):
        profile = self.school['mk.edu.teacher'].search([('user_id', '=', self.teacher.id)], limit=1)
        self.assertTrue(profile)
        for name, hours, amount in [('Drawing', 3, 200), ('Music', 2, 100)]:
            self.school['mk.edu.subject.cost'].create(dict(name=name, teacher_id=profile.id, hours=hours, amount=amount))
        self.assertEqual(profile.assigned_cost, 300)
        self.assertEqual(profile.with_user(self.teacher).assigned_hours, 5)
        with self.assertRaises(AccessError):
            profile.with_user(self.teacher).read(['assigned_cost'])

    def test_paid_membership(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        reg.action_invoice()
        reg.invoice_id.action_post()
        self.finish(reg)
        reg.action_graduate()
        cohort = self.school['mk.edu.alumni'].create(dict(name='Senior', year_id=self.year.id,
            fee=75, discussion=True, require_payment=True))
        cohort.action_collect()
        cohort.action_invoice()
        learner = self.env['mk.edu.delegation'].with_user(self.learner)
        self.assertFalse(learner._boards(reg.id))
        bill = cohort.invoice_ids
        bill.action_post()
        self.assertFalse(learner._boards(reg.id))
        self.school['account.payment.register'].with_context(active_model='account.move',
            active_ids=bill.ids).create({'payment_date': self.today, 'amount': bill.amount_total}).action_create_payments()
        self.assertEqual(learner._boards(reg.id).ids, cohort.ids)


@tagged('post_install', '-at_install')
class TestIntakeTemplate(SchoolScenario, HttpCase):
    def test_website(self):
        template = self.school['mk.edu.intake.template'].create(dict(name='Spring', ask_birth=True,
            ask_email=True, question='Previous class'))
        choice = self.school['mk.edu.intake.item'].create(dict(template_id=template.id, name='Language-MK',
            kind='select', mandatory=True, choices='Arabic\nEnglish'))
        self.section.write(dict(web_template_id=template.id, intake_public=True, intake_label='Apply March',
                                intake_stage='primary'))
        page = self.url_open('/school', timeout=90)
        form = html.fromstring(page.content).xpath('//form[@action="/school/window"]')[0]
        self.assertTrue(form.xpath('.//input[@name="birth"]'))
        self.assertFalse(form.xpath('.//input[@name="city"]'))
        vals = {row.get('name'): row.get('value') for row in form.xpath('.//input[@type="hidden"]')}
        key = f'custom_{choice.id}'
        self.assertTrue(form.xpath(f'.//select[@name="{key}"]/option[@value="Arabic"]'))
        vals[key] = 'Arabic'
        vals.update(contact='Guardian', phone='00000013242', contact_email='family@example.invalid',
                    student_name='One', extra_answer='Grade 1', city='not requested')
        records = self.school['mk.edu.inquiry']
        self.url_open('/school/window', data=vals, timeout=90)
        self.assertFalse(records.search([('intake_id', '=', self.section.id)]))
        for name in ['One', 'Two', 'One']:
            self.url_open('/school/window', data=dict(vals, student_name=name, birth='2018-03-01'), timeout=90)
        rows = records.search([('intake_id', '=', self.section.id)])
        self.assertEqual(len(rows), 2)
        self.assertIn('Arabic', rows[0].custom_answers)
        self.assertFalse(rows[0].city)
        self.assertEqual(rows[0].extra_question, 'Previous class')
        self.assertEqual(rows[0].action_start_admission()['context']['default_name'], rows[0].student_name)

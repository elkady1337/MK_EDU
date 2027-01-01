from ast import literal_eval
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from lxml import html
from odoo.tools.binary import BinaryBytes
from odoo.addons.mk_edu_school.tests.test_operations import SchoolScenario


@tagged('post_install', '-at_install')
class TestSchoolLinks(SchoolScenario, TransactionCase):
    def setUp(self):
        super().setUp()
        self.reg = self.admit()
        self.child = self.reg.student_id
        self.family = self.link(self.child, self.parent, 'guardian')
        self.profile = self.school['mk.edu.teacher'].search([('user_id', '=', self.teacher.id)])
        self.profile.ensure_one()

    def open_link(self, record, key):
        action = record.with_context(school_link=key).action_school_link()
        rows = record.env[action['res_model']].search(action['domain'])
        record.invalidate_recordset(['edu_%s_count' % key])
        self.assertEqual(len(rows), record['edu_%s_count' % key])
        return rows

    def test_student(self):
        self.assertEqual(self.open_link(self.child, 'enrolled'), self.reg)
        self.assertEqual(self.open_link(self.child, 'family'), self.family)
        self.assertFalse(self.open_link(self.child, 'presence'))
        attendance = self.school['mk.edu.attendance'].create(dict(
            enrollment_id=self.reg.id, status='absent', date=self.today))
        self.assertEqual(self.open_link(self.child, 'presence'), attendance)
        self.reg.action_invoice()
        self.assertEqual(self.open_link(self.child, 'bills'), self.reg.invoice_id)
        self.assertTrue(self.open_link(self.child, 'terms'))
        for user, key in [(self.teacher, 'bills'), (self.director, 'medical'),
                          (self.parent, 'enrolled'), (self.teacher, 'family'), (self.learner, 'marks')]:
            with self.assertRaises(AccessError):
                self.open_link(self.child.with_user(user), key)
        self.assertEqual(self.child.with_user(self.teacher).edu_bills_count, -1)
        with self.assertRaises(AccessError):
            self.open_link(self.child, 'unknown')

    def test_teacher(self):
        own = self.profile.with_user(self.teacher)
        self.assertEqual(self.open_link(own, 'sections').ids, self.section.ids)
        self.assertEqual(self.open_link(own, 'students').ids, self.child.ids)
        self.school['mk.edu.subject.cost'].create(dict(teacher_id=own.id, name='Math', hours=12, amount=400))
        subjects = self.open_link(own, 'subjects')
        self.assertEqual(subjects.hours, 12)
        with self.assertRaises(AccessError):
            subjects.read(['amount'])
        other = self.section.copy(dict(name='Second', teacher_id=self.director.id))
        self.assertFalse(other in self.open_link(own, 'sections'))
        foreign = self.school['mk.edu.teacher'].search([('user_id', '=', self.director.id)], limit=1)
        with self.assertRaises(AccessError):
            self.open_link(foreign.with_user(self.teacher), 'students')
        self.assertNotIn(other.id, self.open_link(self.profile, 'sections').ids)

    def test_guardian(self):
        self.assertEqual(self.open_link(self.family, 'children'), self.child)
        self.assertEqual(self.open_link(self.family, 'active'), self.reg)
        self.family.expires = self.today - timedelta(days=1)
        self.assertFalse(self.open_link(self.family, 'children'))
        self.assertFalse(self.open_link(self.family, 'active'))
        with self.assertRaises(AccessError):
            self.open_link(self.family.with_user(self.parent), 'access')

    def test_admissions(self):
        other = self.request.copy(dict(number='LINK-2', name=self.request.name))
        self.assertEqual(self.open_link(self.request, 'similar'), other)
        self.assertEqual(self.open_link(self.section, 'draft'), other)
        self.assertEqual(self.open_link(self.section, 'accepted'), self.request)
        other.action_review()
        self.assertEqual(self.open_link(self.section, 'review'), other)
        self.assertFalse(self.open_link(self.section, 'draft'))

    def test_workflows(self):
        make = lambda key, **vals: self.school['mk.edu.' + key].create(vals)
        proj = make('project', enrollment_id=self.reg.id, name='Research', supervisor_id=self.teacher.id,
                    due=self.today)
        ext = make('project.report', project_id=proj.id, name='Extension', kind='extension', note='Lab')
        self.assertEqual(self.open_link(proj, 'extensions'), ext)
        with self.assertRaises(ValidationError):
            ext.action_accept()
        ext.deadline = self.today + timedelta(days=2)
        ext.action_accept()
        self.assertEqual(proj.due, ext.deadline)
        with self.assertRaises(ValidationError):
            ext.action_accept()
        placement = make('placement', name='School', partner_id=self.parent.partner_id.id,
                         start=self.today, end=self.today)
        app = make('placement.application', placement_id=placement.id, student_id=self.child.id)
        with self.assertRaises(ValidationError):
            app.action_accept()
        placement.state = 'open'
        app.action_accept()
        self.assertEqual(self.open_link(placement, 'accepted'), self.child)
        self.assertEqual(self.open_link(self.child, 'applications'), app)
        with self.assertRaises(AccessError):
            app.with_user(self.teacher).action_reject()

    def test_all_links(self):
        samples = [self.profile, self.child, self.reg, self.family, self.section, self.request, self.year, self.campus]

        def make(key, **vals):
            rec = self.school['mk.edu.' + key].create(vals)
            samples.append(rec)
            return rec

        room = make('room', name='Room', kind='class', campus_id=self.campus.id, capacity=4)
        term = make('term', name='Term', year_id=self.year.id, start=self.year.date_start, end=self.year.date_end)
        make('lesson', name='Science', section_id=self.section.id, term_id=term.id, room_id=room.id,
             date=self.today, period=3)
        make('attendance', enrollment_id=self.reg.id, status='present', date=self.today)
        make('resource', name='Math', section_id=self.section.id, category='School', url='https://example.org')
        make('notice', section_id=self.section.id, name='Update', message='News')
        make('document', student_id=self.child.id, name='Entry', folder='student',
             file=BinaryBytes(b'Demo', 'demo.txt'))
        make('quality', name='Lab', responsible_id=self.director.id, campus_id=self.campus.id,
             year_id=self.year.id, due=self.today)
        make('project', name='Discovery', enrollment_id=self.reg.id, supervisor_id=self.teacher.id, due=self.today)
        make('placement', name='Summer', partner_id=self.parent.partner_id.id, start=self.today, end=self.today)
        make('care', enrollment_id=self.reg.id, note='Test', kind='support')
        task = make('task', name='Final', kind='exam', section_id=self.section.id,
                    maximum=100, subject='Science', due=self.today)
        sheet = make('sheet', name='Paper', task_id=task.id, questions=10, choices='4', answer_key='ABCDABCDAB')
        sheet.action_issue()
        samples.append(sheet.scan_ids)
        grade = make('grade', enrollment_id=self.reg.id, assessment='Final', subject='Science',
                     score=85, maximum=100, date=self.today)
        work = make('task', name='Lab', section_id=self.section.id, kind='homework',
                    subject='Science', maximum=10, due=self.today)
        self.assertEqual(self.open_link(work, 'missing'), self.reg)
        self.assertFalse(self.open_link(work, 'past_due'))
        self.assertEqual(self.open_link(work, 'unmarked'), self.reg)
        self.assertEqual(self.open_link(self.section, 'students'), self.child)
        submission = make('submission', enrollment_id=self.reg.id, task_id=work.id, answer='Completed')
        self.assertFalse(self.open_link(work, 'missing'))
        submission.score = 9
        submission.action_mark()
        book = make('book', name='Art', barcode='A-NAV-01')
        make('loan', book_id=book.id, enrollment_id=self.reg.id, issued=self.today, due=self.today)
        make('meal', enrollment_id=self.reg.id, product_id=self.env['product.product'].create({'name': 'Soup'}).id)
        bed = make('room', kind='bed', campus_id=self.campus.id, name='Bed', capacity=2)
        make('stay', enrollment_id=self.reg.id, room_id=bed.id, bed=1)
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Nav Motors'})
        model = self.env['fleet.vehicle.model'].create({'name': 'School Bus', 'brand_id': brand.id})
        bus = self.env['fleet.vehicle'].create({'model_id': model.id, 'seats': 12})
        trip = make('trip', name='River', vehicle_id=bus.id, capacity=10, departure=fields.Datetime.now(),
                    driver_id=self.teacher.partner_id.id, supervisor_id=self.director.id)
        make('passenger', trip_id=trip.id, enrollment_id=self.reg.id, stop='Gate', seat=3)
        agreement = make('agreement', vehicle_id=bus.id, name='River', start=self.today, end=self.today,
                         amount=100, enrollment_id=self.reg.id)
        agreement.action_accept()
        with self.assertRaises(ValidationError):
            agreement.copy().action_accept()
        self.reg.action_invoice()
        self.reg.invoice_id.action_post()
        self.reg.action_complete()
        self.reg.action_publish()
        make('review', grade_id=grade.id, kind='appeal', reason='Review')
        samples.append(self.env['mk.edu.clinic'].with_user(self.doctor).create({
            'student_id': self.child.id, 'note': 'Visit'}))
        now = fields.Datetime.now()
        samples += [bus, self.reg.invoice_id.journal_id,
                    self.env['hr.employee'].create({'name': 'Teacher', 'user_id': self.teacher.id}),
                    self.env['slide.channel'].create({'name': 'Science'}),
                    self.env['event.event'].create(dict(name='Forum', date_begin=now, date_end=now+timedelta(hours=1))),
                    self.env['calendar.event'].create(dict(name='Meeting', start=now, stop=now+timedelta(hours=1))),
                    self.env['survey.survey'].create({'title': 'Quiz'})]
        self.doctor.write({'group_ids': [(4, self.env.ref('mk_edu.group_manager').id)]})
        checked = set()
        checked_views = set()
        for item in samples:
            with self.subTest(model=item._name):
                item = item.with_user(self.env.ref('base.user_admin')).sudo()
                self.assertTrue(item._school_links)
                ref = item._name.removeprefix('mk.edu.').replace('.', '_')
                view = self.env.ref('mk_edu_navigation.links_' + ref)
                arch = view._get_combined_arch()
                buttons = arch.xpath("//button[@name='action_school_link']")
                keys = {literal_eval(button.get('context'))['school_link'] for button in buttons}
                self.assertEqual(keys, set(item._school_links))
                for key in item._school_links:
                    with self.subTest(link=key):
                        active = item.with_user(self.doctor) if key in ('medical', 'visits', 'faculty_health') else item
                        self.open_link(active, key)
                        action = active.with_context(school_link=key).action_school_link()
                        for _, mode in action['views']:
                            pair = (action['res_model'], mode)
                            if pair not in checked_views:
                                self.assertTrue(active.env[pair[0]].get_view(view_type=mode)['arch'])
                                checked_views.add(pair)
                        with self.assertRaises(AccessError):
                            item.with_user(self.parent).with_context(school_link=key).action_school_link()
                        checked.add((item._name, key))
        self.assertEqual(len(checked), 217)


    def test_dashboard(self):
        board = self.school['mk.edu.dashboard']
        result = board.admissions_summary(self.year.id)
        self.assertEqual(result['cards'][0]['total'], 1)
        self.assertEqual(result['cards'][0]['remaining'], 1)
        self.assertEqual(sum(r['count'] for r in result['cards'][0]['stages']), 1)
        self.assertTrue(board.overview()['groups'][0]['cards'])
        for period in ['today', 'week', 'month', 'year', 'quarter', 'last_month', 'last_quarter', 'last_year', 'all']:
            for metric in board.indicators_period(period)['metrics']:
                self.assertEqual(self.school[metric['model']].search_count(metric['domain']), metric['count'])
        with self.assertRaises(AccessError):
            board.with_user(self.teacher).admissions_summary()
        with self.assertRaises(AccessError):
            board.with_user(self.parent).indicators_period()
        with self.assertRaises(ValidationError):
            board.indicators_period('bad')
        settings = self.school['mk.edu.metric.preference']
        setting = settings.create(dict(metric='الحصص'))
        settings.create(dict(metric='حضور', visible=False))
        names = [m['name'] for m in board.indicators_period()['metrics']]
        self.assertEqual(names[0], 'الحصص')
        self.assertNotIn('حضور', names)
        self.assertIn('حضور', [m['name'] for m in board.with_user(self.teacher).indicators_period()['metrics']])
        with self.assertRaises(AccessError):
            setting.with_user(self.teacher).write({'visible': False})


    def test_notice_receipt(self):
        portal = self.family.with_user(self.parent)
        msg = self.school['mk.edu.notice'].create(dict(name='Trip', message='Bring water',
                                                       section_id=self.section.id, published=True))
        self.assertEqual(portal._portal_data('guardian')[0]['receipt_rows'], [(msg.id, False)])
        for _ in range(2):
            self.assertEqual(portal._acknowledge(self.reg.id, msg.id), 'parent')
        self.assertEqual(portal._portal_data('guardian')[0]['receipt_rows'], [(msg.id, True)])
        rows = self.open_link(msg, 'receipts')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.partner_id.id, self.parent.partner_id.id)
        with self.assertRaises(AccessError):
            self.open_link(msg.with_user(self.teacher), 'receipts')
        other = msg.copy({'section_id': self.section.copy(dict(name='Private')).id, 'published': True})
        with self.assertRaises(AccessError):
            portal._acknowledge(self.reg.id, other.id)
        msg.published = False
        with self.assertRaises(AccessError):
            portal._acknowledge(self.reg.id, msg.id)
        msg.published = True
        self.family.expires = self.today - timedelta(days=1)
        with self.assertRaises(AccessError):
            portal._acknowledge(self.reg.id, msg.id)



@tagged('post_install', '-at_install')
class TestSchoolReceipts(SchoolScenario, HttpCase):
    def test_acknowledge_both_roles(self):
        record = self.admit()
        self.link(record.student_id, self.parent, 'guardian')
        self.link(record.student_id, self.learner, 'student')
        notice = self.school['mk.edu.notice'].create(dict(name='Field day', message='Bring water',
                                                          section_id=self.section.id, published=True))
        for login, route in [('family', 'parent'), ('learner', 'student')]:
            self.authenticate(login, login)
            page = self.url_open('/my/%s?enrollment=%s' % (route, record.id))
            self.assertEqual(page.status_code, 200)
            form = html.fromstring(page.content).xpath('//form[@action="/my/school/ack"]')[0]
            vals = {field.get('name'): field.get('value') for field in form.xpath('.//input')}
            self.assertEqual(vals['notice'], str(notice.id))
            self.assertEqual(vals['enrollment'], str(record.id))
            result = self.url_open('/my/school/ack', data=vals)
            self.assertEqual(result.status_code, 200)
            self.assertIn('تم تأكيد الاطلاع', result.text)
            self.assertEqual(self.url_open('/my/school/ack', data=dict(vals, enrollment='0'), timeout=90).status_code, 404)
        receipts = self.school['mk.edu.receipt'].search([('notice_id', '=', notice.id)])
        self.assertEqual(set(receipts.partner_id.ids), {self.learner.partner_id.id, self.parent.partner_id.id})


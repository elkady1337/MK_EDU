from io import BytesIO
from zipfile import ZipFile

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from .test_periods import PeriodScenario


@tagged('post_install', '-at_install')
class TestOperations(PeriodScenario, TransactionCase):
    def test_form(self):
        template = self.school['mk.edu.intake.template'].create(dict(name='الربيع-MK', ask_student=False))
        items = self.school['mk.edu.intake.item']
        vals = dict(template_id=template.id, name='اللغة-MK', kind='select', mandatory=True)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            items.create(vals)
        item = items.create(dict(vals, choices='عربي\nفرنسي'))
        items.create(dict(template_id=template.id, name='وقت التواصل-MK', kind='date'))
        key = f'custom_{item.id}'
        for data in ({}, {key: 'غير مسموح'}):
            with self.assertRaises(ValidationError):
                template._validated(data)
        self.assertIn('عربي', template._validated({key: 'عربي', 'company_id': 9})['custom_answers'])
        with self.assertRaises(AccessError):
            item.with_user(self.teacher).write({'mandatory': False})

    def test_month(self):
        reg = self.admit()
        one, two = self.lessons()
        self.section.monthly_roll = True
        self.section._generate_months()
        self.section._generate_months()
        rows = self.school['mk.edu.roll.month'].search([('section_id', '=', self.section.id)])
        self.assertEqual(rows.ids, [self.section.action_month()['res_id']])
        self.assertEqual(rows.with_user(self.teacher).missing, 2)
        self.assertFalse(one.period_roll_ids)
        one.with_user(self.teacher)._save_roll({reg.id: 'absent'})
        rows.invalidate_recordset()
        self.assertEqual(rows.missing, 1)
        marks = self.school['mk.edu.period.attendance']
        self.assertEqual(marks.search(rows.action_marks()['domain']), one.period_roll_ids)
        self.assertFalse(marks.search(two.action_saved_marks()['domain']))
        with self.assertRaises(AccessError):
            rows.with_user(self.parent).action_marks()
        with self.assertRaises(AccessError):
            self.section.with_user(self.teacher).action_month()

    def test_personal_attempt(self):
        other = self.request.copy(dict(name='الطالب الثاني-MK', number='B-MK'))
        reg = self.admit()
        other.action_review()
        other.action_accept()
        self.link(reg.student_id, self.learner, 'student')
        learner = self.env['mk.edu.delegation'].with_user(self.learner)
        task = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='English',
                                                      name='Essay-MK', due=self.today, kind='homework'))
        grants = self.school['mk.edu.retry'].with_user(self.teacher)
        vals = dict(task_id=task.id, enrollment_id=reg.id, reason='مراجعة الإجابة')
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            grants.create(vals)
        learner._submit(reg.id, task.id, 'A')
        item = task.submission_ids
        peer = self.school['mk.edu.submission'].create(dict(task_id=task.id, enrollment_id=other.enrollment_id.id,
                                                            answer='A'))
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            grants.with_user(self.parent).create(vals)
        grant = grants.create(vals)
        self.assertTrue(item._can_retry())
        self.assertFalse(peer._can_retry())
        learner._submit(reg.id, task.id, 'B')
        self.assertEqual(item.latest_answer, 'B')
        self.assertFalse(item._can_retry())
        with self.assertRaises(AccessError):
            grant.write(dict(attempts=3))
        task.action_close_homework()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            grants.create(vals)

    def test_month_disabled_and_role(self):
        self.section.monthly_roll = False
        self.section._generate_months()
        months = self.school['mk.edu.roll.month']
        self.assertFalse(months.search([('section_id', '=', self.section.id)]))
        other = self.section.copy(dict(name='مسار آخر-MK', teacher_id=self.director.id))
        month = months.browse(other.action_month()['res_id'])
        with self.assertRaises(AccessError):
            month.with_user(self.teacher).action_marks()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            months.create(dict(section_id=self.section.id, month=self.today.replace(day=2)))

    def test_faculty_services(self):
        reg = self.admit()
        teacher = self.school['mk.edu.teacher'].search([('user_id', '=', self.teacher.id)], limit=1)
        clinic = self.env['mk.edu.faculty.visit'].with_user(self.doctor)
        visit = clinic.create(dict(user_id=self.teacher.id, note='تجربة-MK'))
        for user in [self.parent, self.teacher, self.director]:
            with self.assertRaises(AccessError):
                visit.with_user(user).read(['note'])
        with self.assertRaises(AccessError):
            teacher.with_context(school_link='faculty_health').action_school_link()
        visit.action_close()
        with self.assertRaises(ValidationError):
            visit.write({'note': 'تعديل'})
        book = self.school['mk.edu.book'].create(dict(name='الطبيعة-MK', barcode='Faculty-MK'))
        loans = self.school['mk.edu.loan']
        loan = loans.create(dict(book_id=book.id, due=self.today, faculty_id=teacher.id))
        self.assertEqual(teacher.edu_faculty_loans_count, 1)
        self.assertEqual(book.available_copies, 0)
        loan.action_return()
        self.assertEqual(book.available_copies, 1)
        loans.create(dict(book_id=book.id, due=self.today, enrollment_id=reg.id))
        self.assertEqual(loan.state, 'done')

    def test_staff(self):
        reg = self.admit()
        emp = self.env['hr.employee'].create(dict(name='مدرس النيل-MK', company_id=self.section.company_id.id))
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Nile-MK'})
        model = self.env['fleet.vehicle.model'].create({'name': 'Bus-MK', 'brand_id': brand.id})
        bus = self.env['fleet.vehicle'].create({'model_id': model.id, 'seats': 1})
        routes = self.school['mk.edu.bus.route']
        route, second = routes.create([dict(name=n, vehicle_id=bus.id, start=self.today, end=self.today, cost=150)
                                       for n in ('شرق-MK', 'غرب-MK')])
        staff = self.school['mk.edu.staff.ride'].create(dict(employee_id=emp.id, route_id=route.id,
                                                          pickup_point='A', state='done'))
        self.assertEqual(staff.state, 'draft')
        with self.assertRaises(AccessError):
            staff.with_user(self.teacher).action_accept()
        staff.action_accept()
        self.assertEqual(staff.invoice_id.partner_id.id, emp.work_contact_id.id)
        self.assertEqual(staff.invoice_id.amount_untaxed, 150)
        self.assertEqual(staff.invoice_id.state, 'draft')
        act = staff.invoice_id.journal_id.with_context(school_link='staff_charges').action_school_link()
        self.assertIn(staff.invoice_id, self.school[act['res_model']].search(act['domain']))
        with self.assertRaises(ValidationError):
            staff.write({'pickup_point': 'B'})
        with self.assertRaises(ValidationError):
            route.write({'cost': 5})
        self.assertEqual(route.remaining, 0)
        with self.assertRaises(ValidationError):
            staff.action_accept()
        contract = self.school['mk.edu.agreement'].create(dict(enrollment_id=reg.id, route_id=second.id, pickup_point='C'))
        with self.assertRaises(ValidationError):
            contract.action_accept()

    def test_digital_resource(self):
        group = self.school['mk.edu.resource.group'].create(dict(name='العلوم-MK'))
        book = self.school['mk.edu.resource'].create(dict(section_id=self.section.id, name='الضوء-MK',
            category='Science', url='https://example.org/light', edition='2', publisher='النور-MK',
            language_id=self.env.ref('base.lang_en').id, group_id=group.id))
        link = group.with_user(self.teacher).action_contents()
        self.assertIn(book.id, self.school[link['res_model']].with_user(self.teacher).search(link['domain']).ids)
        self.assertEqual(group.total, 1)

    def test_notice_term_and_links(self):
        one, two = self.lessons()
        vals = dict(name='المسابقة-MK', section_id=self.section.id, message='افتتاح المسابقة',
                    notice_term_id=one.term_id.id, date_from=self.today)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.school['mk.edu.notice'].create(vals)
        notice = self.school['mk.edu.notice'].create(dict(vals, date_to=self.today))
        self.assertEqual(notice.academic_year, self.year)
        routine = notice.copy(dict(name='تذكير-MK'))
        notice.urgent = True
        self.assertEqual((routine | notice)._for_viewer(None, True, False)[0], notice)
        child = self.school['mk.edu.room'].create(dict(name='الفرع-MK', campus_id=self.campus.id,
                                                       parent_id=one.room_id.id, capacity=2))
        self.assertEqual(one.room_id.sub_room_ids, child)
        action = one.room_id.with_context(school_link='subrooms').action_school_link()
        self.assertIn(child, self.school[action['res_model']].search(action['domain']))
        with self.assertRaises(AccessError):
            one.room_id.with_user(self.teacher).with_context(school_link='subrooms').action_school_link()


@tagged('post_install', '-at_install')
class TestGradeDownload(PeriodScenario, HttpCase):
    def test_grade_file(self):
        reg = self.admit()
        grade = self.school['mk.edu.grade'].create(dict(enrollment_id=reg.id, subject='=2+2',
                                                        assessment='تدريب-MK', score=17, maximum=20))
        student = reg.student_id
        self.assertIn(grade, student.with_user(self.teacher).book_grade_ids)
        with self.assertRaises(AccessError):
            student.with_user(self.parent).action_gradebook_file()
        group = self.env.ref('base.group_allow_export')
        self.teacher.write({'group_ids': [Command.unlink(group.id)]})
        with self.assertRaises(AccessError):
            student.with_user(self.teacher).action_gradebook_file()
        self.director.write({'group_ids': [Command.link(group.id)]})
        url = student.action_gradebook_file()['url']
        self.authenticate('director', 'director')
        response = self.url_open(url, timeout=90)
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.content)) as file:
            sheet = file.read('xl/worksheets/sheet1.xml')
            self.assertIn(b'<v>17</v>', sheet)
            self.assertNotIn(b'<f>', sheet)
            self.assertIn(b'=2+2', file.read('xl/sharedStrings.xml'))
        for login in ('family', 'educator'):
            self.authenticate(login, login)
            self.assertEqual(self.url_open(url, timeout=90).status_code, 404)

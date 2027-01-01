from psycopg2.errors import CheckViolation, UniqueViolation

from odoo import fields
from odoo.tools import mute_logger
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user


class TestSchool(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(cls.env, context={"no_reset_password": True}, login='principal-mk', name='School Principal-MK',
                                    groups='mk_edu.group_manager,account.group_account_invoice')
        cls.teacher = new_test_user(cls.env, context={"no_reset_password": True}, login='teacher-mk', name='Class Teacher-MK',
                                    groups='mk_edu.group_teacher')
        cls.other = new_test_user(cls.env, context={"no_reset_password": True}, login='other-mk', name='Other Teacher-MK',
                                  groups='mk_edu.group_teacher')
        cls.guardian = cls.env['res.partner'].create({'name': 'Nile Guardian-MK'})
        cls.year = cls.env['mk.edu.year'].with_user(cls.manager).create({
            'name': 'Academic Year-MK', 'date_start': '2026-09-01', 'date_end': '2027-06-30',
        })
        cls.section = cls.env['mk.edu.section'].with_user(cls.manager).create({
            'name': 'Primary A-MK', 'year_id': cls.year.id, 'capacity': 1, 'teacher_id': cls.teacher.id,
        })
        cls.student = cls.env['mk.edu.student'].with_user(cls.manager).create({
            'name': 'Nile Student-MK', 'number': 'N01', 'birth_date': '2017-05-01', 'guardian_id': cls.guardian.id,
        })
        cls.record = cls.env['mk.edu.enrollment'].with_user(cls.manager).create({
            'section_id': cls.section.id, 'student_id': cls.student.id, 'tuition': 1200, 'state': 'done',
        })
        cls.attendance = cls.env['mk.edu.attendance'].with_user(cls.teacher)
        cls.grades = cls.env['mk.edu.grade'].with_user(cls.teacher)
        cls.values = {'enrollment_id': cls.record.id, 'date': '2026-10-01'}

    def test_cycle(self):
        self.assertEqual(self.record.state, 'draft')
        self.record.tuition = 0
        self.record.action_enroll()
        self.assertEqual(self.record.seat, 1)
        self.attendance.create(dict(self.values, status='present'))
        grade = self.grades.create(dict(self.values, subject='Math', assessment='Quiz-MK', score=18, maximum=20))
        self.grades.create(dict(self.values, subject='Math', assessment='Final-MK', score=62, maximum=80))
        self.assertEqual(self.record.average, 80)
        self.record.action_complete()
        self.assertEqual(self.record.state, 'done')
        with self.assertRaises(ValidationError):
            grade.write({'score': 15})

    def test_billing(self):
        self.record.action_enroll()
        self.record.action_invoice()
        invoice = self.record.invoice_id
        self.assertEqual(invoice.partner_id, self.guardian)
        self.assertEqual(invoice.amount_untaxed, 1200)
        with self.assertRaises(ValidationError):
            self.record.action_invoice()
        invoice.action_post()
        self.assertEqual(invoice.state, 'posted')
        wizard = self.env['account.payment.register'].with_user(self.manager).with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({'payment_date': fields.Date.today()})
        wizard.action_create_payments()
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))

    def test_roles(self):
        self.env.invalidate_all()
        self.assertFalse(self.record.with_user(self.other).search([('id', '=', self.record.id)]))
        with self.assertRaises(AccessError):
            self.record.with_user(self.teacher).action_enroll()
        with self.assertRaises(AccessError):
            self.student.with_user(self.teacher).read(['guardian_id'])
        with self.assertRaises(AccessError):
            self.record.with_user(self.teacher).read(['tuition'])
        self.record.action_enroll()
        with self.assertRaises(AccessError):
            self.attendance.with_user(self.other).create(dict(self.values, status='absent'))
        outsider = new_test_user(self.env, context={"no_reset_password": True}, login='visitor-mk', name='Visitor-MK')
        with self.assertRaises(AccessError):
            self.student.with_user(outsider).read(['name'])

    def test_guardrails(self):
        with self.assertRaises(ValidationError):
            self.record.write({'state': 'active'})
        with self.assertRaises(ValidationError):
            self.attendance.create(dict(self.values, status='late'))
        self.record.action_enroll()
        with self.assertRaises(ValidationError):
            self.record.action_complete()
        with self.assertRaises(ValidationError):
            self.attendance.create(dict(self.values, date='2028-01-01', status='late'))
        with mute_logger('odoo.sql_db'), self.assertRaises(CheckViolation):
            self.grades.create(dict(self.values, subject='Math', assessment='Quiz-MK', score=101))
        self.attendance.create(dict(self.values, status='late'))
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation):
            self.attendance.create(dict(self.values, status='absent'))

    def test_capacity(self):
        second = self.student.copy({'number': 'N02', 'name': 'Delta Student-MK'})
        pending = self.record.copy({'student_id': second.id})
        self.record.action_enroll()
        with self.assertRaises(ValidationError):
            pending.action_enroll()
        with mute_logger('odoo.sql_db'), self.assertRaises(UniqueViolation):
            self.record.copy()

    def test_company(self):
        company = self.env['res.company'].create({'name': 'Other School-MK'})
        year = self.env['mk.edu.year'].sudo().create({
            'company_id': company.id, 'name': 'Delta Year-MK',
            'date_start': '2026-09-01', 'date_end': '2027-06-30',
        })
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            year.with_user(self.manager).read(['name'])

    def test_next_year(self):
        self.record.tuition = 0
        self.record.action_enroll()
        self.attendance.create(dict(self.values, status='present'))
        self.grades.create(dict(self.values, subject='Arabic', assessment='Final-MK', score=87))
        self.record.action_complete()
        year = self.year.copy({'name': 'Next Year-MK', 'date_start': '2027-09-01', 'date_end': '2028-06-30'})
        section = self.section.copy({'year_id': year.id, 'name': 'Primary B-MK'})
        following = self.record.with_context(default_year_id=self.year.id).copy({'section_id': section.id})
        following.action_enroll()
        self.assertEqual(following.year_id, year)
        self.assertFalse(following.grade_ids)
        self.assertEqual(self.record.average, 87)
        self.assertEqual(len(self.student.enrollment_ids), 2)

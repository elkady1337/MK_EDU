from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase

from .journey import journey
from .test_operations import SchoolScenario


class TestJourney(SchoolScenario, TransactionCase):

    def test_two_years(self):
        school = self.env(user=self.env.ref('base.user_admin').id, su=False)
        request, record, balances, opened = journey(school, 'TST02', self.teacher)
        first = request.enrollment_id
        self.assertEqual(first.student_id, record.student_id)
        self.assertEqual((first.grade_ids.score, first.average, first.result_revision), (47, 75, 2))
        self.assertEqual((opened, record.service_count), (4, 0))
        invoice = record.invoice_id
        self.assertEqual(invoice.amount_untaxed, 900)
        self.assertEqual(balances, [invoice.amount_total / 2, 0])
        self.assertEqual(invoice.payment_state, 'paid')
        self.assertEqual(record.average, 90.5)
        self.assertTrue(record.certificate)
        reports = school['ir.actions.report']
        history, _ = reports._render_qweb_html('mk_edu_school.history_action', record.student_id.ids)
        for value in (invoice.name, first.year_id.name, record.year_id.name, record.certificate, '24.00', '66.50'):
            self.assertIn(value, history.decode())
        original = record.student_id.name
        record.student_id.name = 'Changed-MK'
        report, _ = reports._render_qweb_html('mk_edu_school.certificate_action', record.ids)
        self.assertIn(original, report.decode())
        self.assertNotIn('Changed-MK', report.decode())


class TestLifecycle(SchoolScenario, TransactionCase):

    def test_appeal(self):
        self.request.tuition = 0
        record = self.admit()
        self.link(record.student_id, self.parent, 'guardian')
        self.finish(record)
        review = self.school['mk.edu.review'].create({
            'grade_id': record.grade_ids.id, 'kind': 'appeal', 'reason': 'Recheck', 'new_score': 91,
        })
        with self.assertRaises(ValidationError):
            record.action_graduate()
        with self.assertRaises(ValidationError):
            review.action_accept()
        with self.assertRaises(AccessError):
            review.with_user(self.teacher).read(['reason'])
        with self.assertRaises(AccessError):
            record.student_id.with_user(self.teacher)._history()
        review.response = 'Verified'
        review.action_accept()
        self.assertEqual(record.grade_ids.score, 86)
        self.assertEqual(record.grade_ids.with_user(self.teacher).final_score, 91)
        family = self.env['mk.edu.delegation'].with_user(self.parent)._portal_data()[0]
        self.assertEqual(family['grades'][0][2], 91)
        self.assertEqual(family['average'], 91)
        record.action_graduate()
        with self.assertRaises(ValidationError):
            record.write({'certificate_data': {'average': 100}})
        with self.assertRaises(ValidationError):
            review.copy()

    def test_reject(self):
        self.request.tuition = 0
        record = self.admit()
        self.finish(record)
        review = self.school['mk.edu.review'].create({
            'grade_id': record.grade_ids.id, 'kind': 'appeal', 'reason': 'Recheck',
            'new_score': 99, 'response': 'Original mark confirmed',
        })
        review.action_reject()
        self.assertEqual((record.average, record.result_revision), (86, 1))
        record.action_graduate()

    def test_weights(self):
        self.section.weighted = True
        self.request.tuition = 0
        record = self.admit()
        task = self.school['mk.edu.task'].with_user(self.teacher).create({
            'subject': 'Math', 'name': 'Project-MK', 'due': self.today, 'section_id': self.section.id, 'weight': 40,
        })
        self.school['mk.edu.attendance'].create({'enrollment_id': record.id, 'date': self.today, 'status': 'present'})
        self.school['mk.edu.grade'].create({
            'enrollment_id': record.id, 'subject': 'Math', 'assessment': task.name, 'score': 75, 'date': self.today,
        })
        self.assertEqual(record.average, 30)
        with self.assertRaises(ValidationError):
            task.copy({'name': 'Final-MK', 'weight': 61})
        with self.assertRaises(ValidationError):
            record.action_complete()
        task.copy({'name': 'Final-MK', 'weight': 60})
        with self.assertRaises(ValidationError):
            record.action_complete()
        with self.assertRaises(ValidationError):
            self.section.weighted = False

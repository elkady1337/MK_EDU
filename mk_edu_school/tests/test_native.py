from datetime import timedelta

from odoo import Command, fields
from odoo.tests.common import TransactionCase


class TestSchoolBackOffice(TransactionCase):
    """Smoke tests for optional Community apps in the local school profile."""

    def test_staff(self):
        if 'hr.applicant' not in self.env or 'hr.leave' not in self.env:
            self.skipTest('Recruitment and time off required')
        job = self.env['hr.job'].create({'name': 'Science teacher-MK'})
        applicant = self.env['hr.applicant'].with_context(mail_create_nosubscribe=True).create({
            'partner_name': 'Science candidate-MK', 'job_id': job.id,
        })
        action = applicant.create_employee_from_applicant()
        employee = self.env['hr.employee'].browse(action['res_id'])
        self.assertEqual(employee.job_id, job)
        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'School leave-MK', 'code': 'SLMK', 'count_as': 'absence',
            'requires_allocation': False, 'request_unit': 'day', 'unit_of_measure': 'day',
            'leave_validation_type': 'hr',
        })
        today = fields.Date.today()
        monday = today + timedelta(days=7 - today.weekday())
        leave = self.env['hr.leave'].create({
            'employee_id': employee.id, 'work_entry_type_id': leave_type.id,
            'request_date_from': monday, 'request_date_to': monday,
        })
        leave.action_approve()
        self.assertEqual(leave.state, 'validate')

    def test_school_procurement(self):
        if 'purchase.order' not in self.env or 'stock.picking' not in self.env:
            self.skipTest('Purchase and inventory required')
        supplier = self.env['res.partner'].create({'name': 'School supplier-MK'})
        book = self.env['product.product'].create({'name': 'Workbook-MK', 'is_storable': True})
        purchase = self.env['purchase.order'].create({
            'partner_id': supplier.id,
            'order_line': [Command.create({'product_id': book.id, 'product_qty': 12, 'price_unit': 15})],
        })
        purchase.button_confirm()
        receipt = purchase.picking_ids
        receipt.move_ids._set_quantity_done(12)
        receipt.button_validate()
        self.assertEqual(receipt.state, 'done')
        self.assertEqual(book.qty_available, 12)

    def test_maintenance(self):
        if 'maintenance.equipment' not in self.env:
            self.skipTest('Maintenance required')
        equipment = self.env['maintenance.equipment'].create({'name': 'Class projector-MK'})
        ticket = self.env['maintenance.request'].create({
            'name': 'Replace lens-MK', 'equipment_id': equipment.id,
        })
        ticket.write({'state': 'done'})
        self.assertEqual(ticket.equipment_id, equipment)
        self.assertEqual(ticket.state, 'done')

    def test_learning_and_quiz(self):
        course = self.env['slide.channel'].create({'name': 'Science class-MK'})
        partner = self.env['res.partner'].create({'name': 'Course student-MK'})
        course._action_add_members(partner)
        self.assertTrue(self.env['slide.channel.partner'].search_count([
            ('partner_id', '=', partner.id), ('channel_id', '=', course.id),
        ]))
        quiz = self.env['survey.survey'].create({
            'title': 'Science quiz-MK', 'scoring_type': 'scoring_without_answers',
        })
        question = self.env['survey.question'].create({
            'survey_id': quiz.id, 'title': 'Which is a planet?', 'question_type': 'simple_choice',
            'suggested_answer_ids': [
                Command.create({'value': 'Earth', 'is_correct': True, 'answer_score': 1}),
                Command.create({'value': 'Sun', 'is_correct': False, 'answer_score': 0}),
            ],
        })
        attempt = quiz._create_answer(partner=partner)
        attempt._save_lines(question, question.suggested_answer_ids.filtered('is_correct').id)
        attempt._mark_done()
        self.assertEqual(attempt.scoring_percentage, 100)

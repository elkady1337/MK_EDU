from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestSettlement(TransactionCase):

    def test_pay_once(self):
        school = self.env(user=self.env.ref('base.user_admin').id, su=False,
                          context=dict(self.env.context, tracking_disable=True))
        self.env['ir.config_parameter'].sudo().set_bool('send_payslip_by_email', False)
        employee = school['hr.employee'].create({'name': 'Teacher payment-MK'})
        expense = school['account.account'].search([('account_type', '=', 'expense')], limit=1)
        payable = employee.work_contact_id.property_account_payable_id
        category = school['hr.salary.rule.category'].search([('code', '=', 'NET')], limit=1)
        rule = school['hr.salary.rule'].create({
            'name': 'Net salary-MK', 'code': 'NET', 'amount_select': 'fix', 'amount_fix': 600,
            'category_id': category.id, 'account_credit_id': payable.id, 'account_debit_id': expense.id,
        })
        structure = school['hr.payroll.structure'].create({
            'name': 'Salary settlement-MK', 'code': 'SETT-MK', 'parent_id': False,
            'rule_ids': [Command.link(rule.id)],
        })
        today = fields.Date.context_today(employee)
        slip = school['hr.payslip'].create({
            'employee_id': employee.id, 'contract_id': employee.version_id.id, 'struct_id': structure.id,
            'name': 'Test payment-MK', 'date_from': today.replace(day=1), 'date_to': today,
        })
        slip.action_payslip_done()
        cash = school['account.journal'].create({'type': 'cash', 'name': 'Test payroll-MK', 'code': 'TXPAY'})
        method = cash.outbound_payment_method_line_ids[:1]
        method.payment_account_id = cash.default_account_id
        wizard = school['hr.batch.payment.wizard'].create({
            'journal_id': cash.id, 'payment_method_line_id': method.id, 'payslip_ids': [Command.link(slip.id)],
        })
        with self.assertRaises(UserError):
            wizard.action_create_payment()
        slip.move_id.action_post()
        self.assertFalse(slip.paid)
        with self.assertRaises(UserError):
            slip.action_mark_as_paid()
        wizard.action_create_payment()
        self.assertTrue(slip.paid)
        with self.assertRaises(UserError):
            wizard.action_create_payment()
        with self.assertRaises(UserError):
            slip.action_register_payment()
        slip.action_mark_as_paid()
        self.assertEqual(slip.state, 'paid')
        payment = school['account.payment'].search([('journal_id', '=', cash.id)])
        self.assertEqual((len(payment), payment.state, payment.amount), (1, 'paid', 600))

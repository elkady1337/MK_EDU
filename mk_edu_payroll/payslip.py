from odoo import api, models
from odoo.exceptions import UserError


class Payslip(models.Model):
    _inherit = 'hr.payslip'

    def _net_liability(self):
        self.ensure_one()
        accounts = self.line_ids.filtered(lambda l: l.code == 'NET').salary_rule_id.account_credit_id
        credits = self.move_id.line_ids.filtered(lambda l: l.credit > 0 and l.account_id.reconcile)
        if accounts:
            return credits.filtered(lambda l: l.account_id in accounts)
        return credits.filtered(lambda l: l.account_id.account_type == 'liability_payable')

    @api.depends('move_id.state', 'move_id.line_ids.reconciled', 'move_id.line_ids.credit',
                 'move_id.line_ids.matched_debit_ids.debit_move_id.move_id.origin_payment_id.state',
                 'line_ids.total', 'line_ids.salary_rule_id.account_credit_id')
    def _compute_paid(self):
        # A payroll journal entry is not an invoice. Read its reconciled payment lines.
        for slip in self:
            lines = slip._net_liability()
            payments = lines.matched_debit_ids.debit_move_id.move_id.origin_payment_id
            slip.paid = bool(
                slip.move_id.state == 'posted' and lines and all(lines.mapped('reconciled'))
                and slip.currency_id.compare_amounts(sum(lines.mapped('credit')), slip.net_wage) == 0
                and payments and all(p.payment_type == 'outbound' and p.state == 'paid' for p in payments)
            )

    def _check_salary_payment(self):
        self.check_access('write')
        self.lock_for_update()
        for slip in self:
            if slip.state != 'done' or slip.move_id.state != 'posted' or slip.paid:
                raise UserError(self.env._('يلزم قيد مرحّل وقسيمة معتمدة لم تُصرف بعد.'))
            lines = slip._net_liability()
            if (len(lines) != 1 or lines.reconciled or lines.matched_debit_ids
                    or slip.currency_id.compare_amounts(lines.credit, slip.net_wage) != 0):
                raise UserError(self.env._('راجع حساب صافي الأجر والتسويات السابقة قبل الصرف.'))

    def action_register_payment(self):
        self.ensure_one()
        self._check_salary_payment()
        return super().action_register_payment()

    def action_mark_as_paid(self):
        self.check_access('write')
        if any(s.state != 'done' or not s.paid for s in self):
            raise UserError(self.env._('لا يمكن تأكيد السداد قبل تسوية صافي الراتب.'))
        return super().action_mark_as_paid()


class BatchPayment(models.TransientModel):
    _inherit = 'hr.batch.payment.wizard'

    def action_create_payment(self):
        self.ensure_one()
        self.check_access('write')
        self.payslip_ids._check_salary_payment()
        if (self.payslip_ids.company_id != self.journal_id.company_id
                or self.payment_method_line_id not in self.journal_id.outbound_payment_method_line_ids):
            raise UserError(self.env._('راجع الشركة ودفتر الصرف وطريقة الدفع.'))
        return super().action_create_payment()

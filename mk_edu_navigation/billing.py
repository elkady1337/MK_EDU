import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


_logger = logging.getLogger(__name__)


class BusCycle(models.Model):
    _name = 'mk.edu.bus.cycle'
    _inherit = 'mk.edu.record'
    _description = 'فترة فوترة النقل'
    _rec_name = 'start'
    _order = 'start desc'

    agreement_id = fields.Many2one('mk.edu.agreement', 'اشتراك النقل', required=True, check_company=True, ondelete='restrict')
    start = fields.Date('من', required=True)
    end = fields.Date('إلى', required=True)
    move_id = fields.Many2one('account.move', 'الفاتورة', check_company=True, required=True, ondelete='restrict',
                              groups='account.group_account_invoice')
    status = fields.Selection(related='move_id.state', string='حالة الفاتورة', groups='account.group_account_invoice')
    currency_id = fields.Many2one(related='company_id.currency_id')
    total = fields.Monetary(related='move_id.amount_total', string='الإجمالي', groups='account.group_account_invoice')
    _unique = models.Constraint('UNIQUE(agreement_id, start)', 'صدرت فاتورة هذه الفترة.')
    _one_move = models.Constraint('UNIQUE(move_id)', 'الفاتورة مرتبطة بفترة أخرى.')


class Agreement(models.Model):
    _inherit = 'mk.edu.agreement'
    _controlled = dict(state='draft', invoice_id=False, cycle_index=0, next_cycle=False, last_cycle=False,
                       billing_user_id=False, billing_paused=False)

    bill_unit = fields.Selection([('once', 'مرة واحدة'), ('weeks', 'أسبوع'), ('months', 'شهر'), ('years', 'سنة')],
                                 required=True, default='once', string='دورة الفوترة', copy=False)
    bill_every = fields.Integer('كل عدد من الوحدات', required=True, default=1, copy=False)
    billing_user_id = fields.Many2one('res.users', 'مسؤول الفوترة', readonly=True, copy=False)
    cycle_ids = fields.One2many('mk.edu.bus.cycle', 'agreement_id', string='فترات الفوترة', readonly=True, copy=False)
    cycle_index = fields.Integer(readonly=True, copy=False)
    next_cycle = fields.Date('الفترة التالية', readonly=True, copy=False, index=True)
    last_cycle = fields.Date('بداية آخر فترة', readonly=True, copy=False)
    billing_paused = fields.Boolean('الفوترة متوقفة', readonly=True, copy=False)
    _limit = models.Constraint('CHECK(bill_every BETWEEN 1 AND 365)', 'اختر عددًا بين ١ و٣٦٥.')

    def _all_bus_moves(self):
        return self.invoice_id | self.cycle_ids.move_id

    def _cycle_date(self, index):
        # Anchor every calculation on the original start, even after a short February.
        try:
            day = self.start + relativedelta(**{self.bill_unit: self.bill_every * index})
        except (OverflowError, ValueError):
            return False
        return day if day <= self.end else False

    def _open_schedule(self):
        self.ensure_one()
        if not self.amount or not self.env.user.has_group('account.group_account_invoice'):
            raise ValidationError(self.env._('يلزم مبلغ موجب وصلاحية فوترة لتأكيد جدول نقل متكرر.'))
        self._transition(state='done', billing_user_id=self.env.uid, next_cycle=self.start)
        if self.start <= fields.Date.context_today(self):
            self._bill_due()

    def _bill_due(self):
        self._require('done')
        start = self.next_cycle
        if not start or start > fields.Date.context_today(self) or self.billing_paused or self.bill_unit == 'once':
            raise ValidationError(self.env._('لا توجد فترة مستحقة الآن.'))
        self._active(start)
        if self.invoice_id and self.invoice_id.partner_id != self.enrollment_id.student_id.guardian_id:
            raise ValidationError(self.env._('تغير ولي الأمر. راجع الفوترة قبل الاستمرار.'))
        following = self._cycle_date(self.cycle_index + 1)
        end = following - timedelta(days=1) if following else self.end
        move = self._bus_invoice(start, end)
        # Only the locked agreement determines the cycle. No direct create access.
        self.env['mk.edu.bus.cycle'].sudo().with_context({}).create(dict(
            company_id=self.company_id.id, agreement_id=self.id, start=start, end=end, move_id=move.id))
        self._transition(invoice_id=self.invoice_id.id or move.id, last_cycle=start,
                         next_cycle=following, cycle_index=self.cycle_index + 1)
        return move

    def action_bill_cycle(self):
        self._bill_due()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_bill_existing(self):
        self.check_access('write')
        if self.bill_unit != 'once':
            raise ValidationError(self.env._('استخدم إجراء الفترة المستحقة لهذا الاشتراك.'))
        return super().action_bill_existing()

    def action_pause_cycles(self):
        self._require('done')
        if not self.next_cycle or not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(self.env._('هذا الإجراء غير متاح.'))
        self._transition(billing_paused=not self.billing_paused, billing_user_id=self.env.uid)
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.model
    def _cron_bill_cycles(self):
        for row in self.search([('state', '=', 'done'), ('billing_paused', '=', False),
                                ('next_cycle', '<=', fields.Date.today()), ('next_cycle', '!=', False)],
                               order='next_cycle, id'):
            try:
                with self.env.cr.savepoint():
                    user = row.billing_user_id
                    if not user.active or row.company_id not in user.company_ids:
                        continue
                    bill = row.with_user(user).with_company(row.company_id)
                    bill._bill_due()
            except UserError as error:
                _logger.warning('School billing skipped agreement %s (%s)', row.id, type(error).__name__)

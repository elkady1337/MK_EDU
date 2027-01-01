from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class Enrollment(models.Model):
    _name = 'mk.edu.enrollment'
    _inherit = 'mk.edu.record'
    _description = 'Annual enrollment'
    _rec_name = 'student_id'
    _fixed_fields = {'company_id', 'student_id', 'section_id', 'year_id'}

    student_id = fields.Many2one('mk.edu.student', required=True, check_company=True, ondelete='restrict')
    section_id = fields.Many2one('mk.edu.section', required=True, check_company=True, ondelete='restrict')
    year_id = fields.Many2one(related='section_id.year_id', store=True, precompute=True)
    seat = fields.Integer(readonly=True, copy=False)
    state = fields.Selection([
        ('draft', 'Application'), ('active', 'Enrolled'), ('done', 'Completed'), ('withdrawn', 'منسحب أو محوّل'),
    ], required=True, default='draft', readonly=True, copy=False)
    tuition = fields.Monetary(groups='mk_edu.group_manager')
    exit_reason = fields.Text('سبب الانسحاب أو جهة التحويل', groups='mk_edu.group_manager', copy=False)
    currency_id = fields.Many2one(related='company_id.currency_id')
    invoice_id = fields.Many2one('account.move', readonly=True, copy=False, check_company=True,
                                 ondelete='restrict', groups='mk_edu.group_manager')
    attendance_ids = fields.One2many('mk.edu.attendance', 'enrollment_id', readonly=True)
    grade_ids = fields.One2many('mk.edu.grade', 'enrollment_id', readonly=True)
    average = fields.Float(compute='_compute_average', string='Average (%)')

    _year = models.Constraint('UNIQUE(student_id, year_id)', 'Only one enrollment per student per year.')
    _seat = models.UniqueIndex('(section_id, seat) WHERE seat > 0', 'Seat already taken.')
    _amount = models.Constraint('CHECK(tuition >= 0)', 'Tuition cannot be negative.')

    @api.depends('grade_ids.score', 'grade_ids.maximum')
    def _compute_average(self):
        for record in self:
            total = sum(record.grade_ids.mapped('maximum'))
            record.average = 100 * sum(record.grade_ids.mapped('score')) / total if total else 0

    @api.depends('student_id.display_name', 'section_id.display_name')
    def _compute_display_name(self):
        for record in self:
            record.display_name = f'{record.student_id.display_name} / {record.section_id.display_name}'

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, state='draft', seat=False, invoice_id=False) for vals in vals_list])

    def write(self, vals):
        if {'state', 'seat', 'invoice_id'}.intersection(vals):
            raise ValidationError(self.env._('Use the enrollment actions.'))
        if 'exit_reason' in vals and any(record.state != 'active' for record in self):
            raise ValidationError(self.env._('لا يمكن تغيير سبب الخروج إلا أثناء القيد.'))
        if 'tuition' in vals and any(record.state != 'draft' for record in self):
            raise ValidationError(self.env._('Tuition is locked after enrollment.'))
        return super().write(vals)

    def _check_stage(self, stage):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('School manager access required.'))
        self.lock_for_update()
        if self.state != stage:
            raise ValidationError(self.env._('Invalid enrollment stage.'))

    def action_enroll(self):
        self._check_stage('draft')
        occupied = set(self.search([('section_id', '=', self.section_id.id), ('seat', '>', 0)]).mapped('seat'))
        seat = next((i for i in range(1, self.section_id.capacity + 1) if i not in occupied), None)
        if not seat:
            raise ValidationError(self.env._('Section is full.'))
        super().write({'state': 'active', 'seat': seat})

    def action_withdraw(self):
        self._check_stage('active')
        if not (self.exit_reason or '').strip():
            raise ValidationError(self.env._('سجل سبب الانسحاب أو جهة التحويل أولاً.'))
        super().write({'state': 'withdrawn', 'seat': False})

    def action_complete(self):
        self._check_stage('active')
        if not self.grade_ids or not self.attendance_ids:
            raise ValidationError(self.env._('Record attendance and grades first.'))
        super().write({'state': 'done'})

    def action_invoice(self):
        self._check_stage('active')
        if not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(self.env._('Invoicing access required.'))
        if self.invoice_id or not self.tuition:
            raise ValidationError(self.env._('Check the tuition amount and existing invoice.'))
        invoice = self.env['account.move'].with_company(self.company_id).create(self._invoice_values())
        super().write({'invoice_id': invoice.id})
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move',
                'view_mode': 'form', 'res_id': invoice.id}

    def _invoice_values(self):
        return {
            'move_type': 'out_invoice',
            'partner_id': self.student_id.guardian_id.id,
            'currency_id': self.currency_id.id,
            'invoice_line_ids': [Command.create({
                'name': self.env._('Tuition for %s', self.display_name),
                'quantity': 1,
                'price_unit': self.tuition,
            })],
        }

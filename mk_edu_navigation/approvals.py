from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError


OPTIONS = [('none', 'مخفي'), ('optional', 'اختياري'), ('required', 'إلزامي')]
EXTRAS = ('contact', 'end', 'product', 'quantity', 'amount', 'payment')


class ApprovalTemplate(models.Model):
    _name = 'mk.edu.approval.template'
    _inherit = 'mk.edu.record'
    _description = 'قالب موافقة طلابية'
    _order = 'sequence, name, id'

    name = fields.Char('اسم القالب', required=True)
    sequence = fields.Integer('الترتيب', default=10)
    active = fields.Boolean(default=True)
    kind = fields.Selection(selection='_types', string='نوع الطلب', required=True)
    instructions = fields.Text('إرشادات داخلية')
    reviewer_ids = fields.Many2many('res.users', string='الموافقون', check_company=True, required=True)
    minimum = fields.Integer('الحد الأدنى', default=1, required=True)
    approved = fields.Text('نص القبول', required=True)
    rejected = fields.Text('نص الرفض', required=True)
    needs_reference = fields.Boolean('المرجع إلزامي')
    needs_document = fields.Boolean('المستند إلزامي')
    needs_location = fields.Boolean('المكان إلزامي')
    use_contact = fields.Selection(OPTIONS, string='جهة الاتصال', default='none', required=True)
    use_end = fields.Selection(OPTIONS, string='نهاية الفترة', default='none', required=True)
    use_product = fields.Selection(OPTIONS, string='الخدمة أو الصنف', default='none', required=True)
    use_quantity = fields.Selection(OPTIONS, string='الكمية', default='none', required=True)
    use_amount = fields.Selection(OPTIONS, string='المبلغ', default='none', required=True)
    use_payment = fields.Selection(OPTIONS, string='مرجع السداد', default='none', required=True)
    request_ids = fields.One2many('mk.edu.care', 'approval_template_id', string='الطلبات')
    total = fields.Integer(compute='_total', string='عدد الطلبات')

    @api.model
    def _types(self):
        return self.env['mk.edu.care']._fields['kind']._description_selection(self.env)

    @api.depends('request_ids')
    def _total(self):
        for row in self:
            row.total = len(row.request_ids)

    def action_requests(self):
        self.ensure_one()
        self.check_access('read')
        return dict(type='ir.actions.act_window', name=self.name, res_model='mk.edu.care',
                    views=[(False, 'list'), (False, 'form')], domain=[('approval_template_id', '=', self.id)],
                    context=dict(default_approval_template_id=self.id, default_kind=self.kind,
                                 default_company_id=self.company_id.id))

    @api.constrains('reviewer_ids', 'minimum', 'approved', 'rejected', 'company_id')
    def _check_policy(self):
        group = self.env.ref('mk_edu.group_manager')
        for row in self:
            reviewers = row.sudo().with_context(active_test=False).reviewer_ids
            if (not 1 <= row.minimum <= len(reviewers) or any(
                    not u.active or group not in u.all_group_ids or row.company_id not in u.company_ids for u in reviewers)):
                raise ValidationError(self.env._('راجع الحد الأدنى ومديري المدرسة المخولين.'))
            if not (row.approved or '').strip() or not (row.rejected or '').strip():
                raise ValidationError(self.env._('اكتب نصين للقبول والرفض.'))

    def _snapshot(self, kind, company):
        self.ensure_one()
        self.check_access('read')
        if not self.active or self.kind != kind or self.company_id.id != company:
            raise ValidationError(self.env._('اختر قالبًا نشطًا لنفس المدرسة ونوع الطلب.'))
        self._check_policy()
        rules = {'rule_' + key: self['use_' + key] for key in EXTRAS}
        return dict(**rules, reviewer_ids=[Command.set(self.reviewer_ids.ids)], approval_min=self.minimum,
                    acceptance_text=self.approved, rejection_text=self.rejected, policy_kind=self.kind,
                    require_reference=self.needs_reference, require_document=self.needs_document,
                    require_location=self.needs_location)


class SchoolCare(models.Model):
    _inherit = 'mk.edu.care'

    approval_template_id = fields.Many2one('mk.edu.approval.template', 'قالب الموافقة', ondelete='restrict',
                                           check_company=True, copy=False)
    acceptance_text = fields.Text('نص القبول المحفوظ', readonly=True, copy=False)
    rejection_text = fields.Text('نص الرفض المحفوظ', readonly=True, copy=False)
    policy_kind = fields.Char(readonly=True, copy=False)
    require_document = fields.Boolean(readonly=True, copy=False)
    require_reference = fields.Boolean(readonly=True, copy=False)
    require_location = fields.Boolean(readonly=True, copy=False)
    policy_document = fields.Binary('مستند المراجعة', copy=False)
    policy_filename = fields.Char('اسم المستند', copy=False)
    policy_reference = fields.Char('رقم المرجع', copy=False)
    policy_location = fields.Char('المكان', copy=False)
    policy_currency_id = fields.Many2one(related='company_id.currency_id')
    rule_contact = fields.Selection(OPTIONS, readonly=True, copy=False)
    policy_contact = fields.Many2one('res.partner', 'جهة الاتصال', check_company=True, copy=False)
    rule_end = fields.Selection(OPTIONS, readonly=True, copy=False)
    policy_end = fields.Date('نهاية الفترة', copy=False)
    rule_product = fields.Selection(OPTIONS, readonly=True, copy=False)
    policy_product = fields.Many2one('product.product', 'الخدمة أو الصنف', check_company=True, copy=False)
    rule_quantity = fields.Selection(OPTIONS, readonly=True, copy=False)
    policy_quantity = fields.Float('الكمية', copy=False)
    rule_amount = fields.Selection(OPTIONS, readonly=True, copy=False)
    policy_amount = fields.Monetary('المبلغ', currency_field='policy_currency_id', copy=False)
    rule_payment = fields.Selection(OPTIONS, readonly=True, copy=False)
    policy_payment = fields.Char('مرجع السداد', copy=False)
    _policy_keys = {'rule_' + key for key in EXTRAS} | {'acceptance_text', 'rejection_text', 'require_document', 'require_reference',
                    'require_location', 'policy_kind'}

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            values = dict.fromkeys(self._policy_keys, False)
            template_id = vals.get('approval_template_id', self.env.context.get('default_approval_template_id'))
            values['approval_template_id'] = template_id or False
            if template_id:
                template = self.env['mk.edu.approval.template'].browse(template_id)
                values.update(template._snapshot(vals.get('kind', self.env.context.get('default_kind')),
                                                 vals.get('company_id', self.env.company.id)))
            prepared.append(dict(vals, **values))
        return super().create(prepared)

    def write(self, vals):
        if self._policy_keys.intersection(vals):
            raise ValidationError(self.env._('يتم نسخ الشروط من القالب تلقائيًا.'))
        locked = {'approval_template_id', 'reviewer_ids', 'approval_min', 'kind'}
        if any(key.startswith('policy_') for key in vals) or locked.intersection(vals):
            self.check_access('write')
            self.lock_for_update()
            if any(row.with_context(active_test=False).agreed_ids for row in self):
                raise ValidationError(self.env._('لا يمكن تغيير شروط الطلب بعد أول تصويت.'))
            if locked.intersection(vals) and self.approval_template_id:
                raise ValidationError(self.env._('شروط الطلب المرتبط بقالب ثابتة.'))
            if vals.get('approval_template_id'):
                self.ensure_one()
                template = self.env['mk.edu.approval.template'].browse(vals['approval_template_id'])
                vals = dict(vals, **template._snapshot(vals.get('kind', self.kind), self.company_id.id))
        return super().write(vals)

    @api.constrains('policy_end', 'policy_amount', 'policy_quantity', 'date')
    def _check_extra_values(self):
        for row in self:
            if row.policy_end and row.policy_end < row.date:
                raise ValidationError(self.env._('نهاية الفترة تسبق تاريخ الطلب.'))
            if row.policy_amount < 0 or row.policy_quantity < 0:
                raise ValidationError(self.env._('المبلغ والكمية لا يقبلان قيمة سالبة.'))

    def _decide(self, status):
        self._require('draft')
        if self.approval_template_id:
            if status == 'done':
                for key in EXTRAS:
                    value = self['policy_' + key]
                    if self['rule_' + key] == 'required' and not (value.strip() if isinstance(value, str) else value):
                        raise ValidationError(self.env._('أكمل الحقل المطلوب %s', self._fields['policy_' + key].string))
            if status == 'done' and (
                    self.require_reference and not (self.policy_reference or '').strip()
                    or self.require_location and not (self.policy_location or '').strip()
                    or self.require_document and not self.policy_document):
                raise ValidationError(self.env._('استكمل متطلبات القالب قبل الموافقة.'))
            voters = self.with_context(active_test=False)
            if self.env.user not in voters.reviewer_ids or self.env.user in voters.agreed_ids:
                raise ValidationError(self.env._('لا يحق لك التصويت على هذا الطلب.'))
            final = status == 'rejected' or len(voters.agreed_ids) + 1 >= self.approval_min
            self._transition(response=(self.acceptance_text if status == 'done' else self.rejection_text)
                             if final else self.env._('قيد المراجعة'))
        return super()._decide(status)

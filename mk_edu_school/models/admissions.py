from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class SchoolWorkflow(models.AbstractModel):
    _name = 'mk.edu.workflow'
    _inherit = 'mk.edu.record'
    _description = 'School workflow'
    _controlled = {'state': 'draft'}
    _closed = {'done', 'rejected'}

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, **self._controlled) for vals in vals_list])

    def write(self, vals):
        self.check_access('write')
        self.lock_for_update()
        if self._controlled.keys() & vals.keys() or any(r.state in self._closed for r in self):
            raise ValidationError(self.env._('لا يمكن تغيير حالة السجل مباشرة أو تعديل سجل مغلق.'))
        return super().write(vals)

    def _require(self, *states):
        self.ensure_one()
        self.check_access('write')
        self.lock_for_update()
        if self.state not in states:
            raise ValidationError(self.env._('الإجراء غير متاح في هذه المرحلة.'))

    def _transition(self, **vals):
        return super().write(vals)


class Admission(models.Model):
    _name = 'mk.edu.admission'
    _inherit = 'mk.edu.workflow'
    _description = 'طلب التحاق'
    _controlled = {'state': 'draft', 'enrollment_id': False}

    name = fields.Char('اسم المتقدم', required=True)
    number = fields.Char('رقم الملف', required=True, copy=False)
    birth_date = fields.Date('الميلاد', required=True)
    guardian_id = fields.Many2one('res.partner', 'ولي الأمر', required=True, check_company=True)
    section_id = fields.Many2one('mk.edu.section', 'الشعبة المطلوبة', required=True, check_company=True)
    interview = fields.Datetime('موعد المقابلة')
    document = fields.Binary('ملف التقديم', attachment=True)
    decision = fields.Text('ملاحظات اللجنة')
    currency_id = fields.Many2one(related='company_id.currency_id')
    tuition = fields.Monetary('المصروفات', required=True)
    discount = fields.Float('منحة أو خصم %')
    term_id = fields.Many2one('account.payment.term', 'خطة الأقساط', check_company=True)
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'القيد', check_company=True, readonly=True)
    state = fields.Selection([
        ('draft', 'تقديم'), ('review', 'مراجعة'), ('waiting', 'انتظار'),
        ('done', 'مقبول'), ('rejected', 'مرفوض'),
    ], required=True, readonly=True, default='draft', string='الحالة')

    _number = models.Constraint('UNIQUE(company_id, number)', 'رقم طلب مكرر.')
    _fees = models.Constraint('CHECK(tuition >= 0 AND discount BETWEEN 0 AND 100)', 'راجع المصروفات والخصم.')

    def write(self, vals):
        if self._controlled.keys() & vals.keys():
            raise ValidationError(self.env._('استخدم إجراءات القبول.'))
        if {'number', 'name', 'birth_date', 'guardian_id', 'section_id'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(item.state != 'draft' for item in self):
                raise ValidationError(self.env._('هوية الطلب والشعبة مغلقتان بعد الإحالة.'))
        return super().write(vals)

    def action_review(self):
        self._require('draft')
        if not self.interview or self.birth_date >= self.section_id.year_id.date_start:
            raise ValidationError(self.env._('حدد المقابلة وراجع تاريخ الميلاد.'))
        self._transition(state='review')

    def action_wait(self):
        self._require('review')
        self._transition(state='waiting')

    def action_reject(self):
        self._require('review', 'waiting')
        if not self.decision:
            raise ValidationError(self.env._('سجل سبب الرفض.'))
        self._transition(state='rejected')

    def action_accept(self):
        self._require('review', 'waiting')
        if not self.decision or not self.interview or self.birth_date >= self.section_id.year_id.date_start:
            raise ValidationError(self.env._('راجع المقابلة والميلاد وسجل قرار اللجنة.'))
        student = self.env['mk.edu.student'].create({
            'name': self.name, 'number': self.number, 'birth_date': self.birth_date,
            'company_id': self.company_id.id, 'guardian_id': self.guardian_id.id,
        })
        enrollment = self.env['mk.edu.enrollment'].create({
            'student_id': student.id, 'section_id': self.section_id.id, 'company_id': self.company_id.id,
            'tuition': self.tuition, 'discount': self.discount, 'term_id': self.term_id.id,
        })
        enrollment.action_enroll()
        self._transition(state='done', enrollment_id=enrollment.id)
        return enrollment._open_record()


class Section(models.Model):
    _inherit = 'mk.edu.section'

    terminal = fields.Boolean('صف التخرج')
    pass_mark = fields.Float('حد النجاح %', required=True, default=50)
    campus_id = fields.Many2one('mk.edu.campus', 'الفرع', check_company=True)
    _pass = models.Constraint('CHECK(pass_mark BETWEEN 0 AND 100)', 'حد النجاح من صفر إلى مائة.')

    def write(self, vals):
        self.check_access('write')
        if {'terminal', 'pass_mark', 'campus_id'} & vals.keys() and self.enrollment_ids:
            raise ValidationError(self.env._('لا يمكن تغيير شروط الشعبة بعد بدء التسجيل.'))
        return super().write(vals)


class Enrollment(models.Model):
    _inherit = 'mk.edu.enrollment'

    discount = fields.Float('الخصم %', groups='mk_edu.group_manager')
    term_id = fields.Many2one('account.payment.term', 'خطة الأقساط', check_company=True, groups='mk_edu.group_manager')
    published = fields.Boolean('نتيجة منشورة', readonly=True, copy=False)
    certificate = fields.Char('رقم الشهادة', readonly=True, copy=False)
    graduated_on = fields.Date('تاريخ اعتماد التخرج', readonly=True, copy=False)
    next_section_id = fields.Many2one('mk.edu.section', 'الشعبة التالية', copy=False, check_company=True)
    successor_id = fields.Many2one('mk.edu.enrollment', 'القيد التالي', readonly=True, copy=False, check_company=True)
    _discount = models.Constraint('CHECK(discount BETWEEN 0 AND 100)', 'الخصم خارج النطاق.')
    _certificate = models.Constraint('UNIQUE(certificate)', 'الشهادة موجودة.')
    _protected = {'published': False, 'certificate': False, 'graduated_on': False, 'successor_id': False}

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create([dict(vals, **self._protected) for vals in vals_list])
        students = records.student_id
        students.lock_for_update()
        if self.search_count([('student_id', 'in', students.ids), ('certificate', '!=', False)]):
            raise ValidationError(self.env._('لا يمكن إعادة قيد خريج.'))
        return records

    def write(self, vals):
        if self._protected.keys() & vals.keys():
            raise ValidationError(self.env._('استخدم إجراء النشر أو الترحيل أو التخرج.'))
        if {'discount', 'term_id'} & vals.keys() and any(r.state != 'draft' for r in self):
            raise ValidationError(self.env._('شروط الدفع مغلقة.'))
        if 'next_section_id' in vals and self.successor_id:
            raise ValidationError(self.env._('تم الترحيل بالفعل.'))
        return super().write(vals)

    def _invoice_values(self):
        vals = super()._invoice_values()
        vals['invoice_line_ids'][0][2]['discount'] = self.discount
        if self.term_id:
            vals['invoice_payment_term_id'] = self.term_id.id
        return vals

    def _open_record(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name,
                'res_id': self.id, 'view_mode': 'form'}

    def action_publish(self):
        self._check_stage('done')
        if self.published:
            raise ValidationError(self.env._('سبق نشر النتيجة.'))
        super().write({'published': True, 'result_revision': 1})

    def _touch_result(self):
        self.ensure_one()
        super().write({'result_revision': self.result_revision + 1})

    def _check_pass(self):
        self._check_stage('done')
        if not self.published or self.average < self.section_id.pass_mark or self.certificate or self.successor_id:
            raise ValidationError(self.env._('تحقق من النشر والنجاح وعدم الترحيل السابق.'))

    def action_promote(self):
        self._check_pass()
        target = self.next_section_id
        if not target or self.section_id.terminal or target.year_id.date_start <= self.year_id.date_end:
            raise ValidationError(self.env._('اختر شعبة في عام لاحق لصف غير نهائي.'))
        record = self.copy({'section_id': target.id, 'tuition': 0, 'discount': 0, 'term_id': False})
        super().write({'successor_id': record.id})
        return record._open_record()

    def action_graduate(self):
        self._check_pass()
        self.student_id.lock_for_update()
        if not self.section_id.terminal or self.search_count([
            ('student_id', '=', self.student_id.id), ('id', '!=', self.id),
            '|', ('state', 'in', ('active', 'draft')), ('year_id.date_end', '>=', self.year_id.date_start),
        ]):
            raise ValidationError(self.env._('يلزم صف نهائي دون قيد متداخل أو مفتوح.'))
        super().write({'certificate': f'MK-{self.year_id.id}-{self.id:06}',
                       'certificate_data': self._certificate_values(),
                       'graduated_on': fields.Date.context_today(self)})

    def action_withdraw(self):
        self._check_stage('active')
        self._check_pending_requests()
        for model, stage in [('passenger', 'aboard'), ('loan', 'draft'), ('stay', 'draft')]:
            if self.env['mk.edu.' + model].search_count([('enrollment_id', '=', self.id), ('state', '=', stage)]):
                raise ValidationError(self.env._('أتم تسليم الطالب ورد الكتب وإخلاء السكن قبل الانسحاب.'))
        return super().action_withdraw()

    def action_refund(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(self.env._('مطلوب صلاحية الفوترة.'))
        if self.invoice_id.state != 'posted':
            raise ValidationError(self.env._('رحّل الفاتورة أولاً.'))
        action = self.invoice_id.action_reverse()
        action['context'] = dict(self.env.context, active_model='account.move',
                                 active_ids=self.invoice_id.ids, active_id=self.invoice_id.id)
        return action

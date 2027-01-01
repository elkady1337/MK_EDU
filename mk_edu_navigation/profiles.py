from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class Teacher(models.Model):
    _name = 'mk.edu.teacher'
    _inherit = 'mk.edu.record'
    _description = 'ملف المدرس الأكاديمي'
    _rec_name = 'user_id'
    _fixed_fields = {'company_id', 'user_id'}

    user_id = fields.Many2one('res.users', 'المدرس', required=True, check_company=True,
                              domain=[('share', '=', False)], ondelete='restrict')
    department = fields.Char('القسم الدراسي')
    bio = fields.Text('نبذة أكاديمية')
    subjects = fields.One2many('mk.edu.subject.cost', 'teacher_id', string='المواد المعتمدة')
    _unique = models.Constraint('UNIQUE(company_id, user_id)', 'المدرس له ملف في هذه المدرسة.')


class SubjectCost(models.Model):
    _name = 'mk.edu.subject.cost'
    _inherit = 'mk.edu.record'
    _description = 'مادة وتكلفة تدريس'
    _fixed_fields = {'teacher_id', 'company_id'}

    teacher_id = fields.Many2one('mk.edu.teacher', 'المدرس', required=True, check_company=True)
    name = fields.Char('المادة', required=True)
    product_id = fields.Many2one('product.product', 'الخدمة', check_company=True, groups='mk_edu.group_manager')
    hours = fields.Float('الساعات')
    currency_id = fields.Many2one(related='company_id.currency_id')
    amount = fields.Monetary('تكلفة المادة', groups='mk_edu.group_manager')
    _unique = models.Constraint('UNIQUE(teacher_id, name)', 'المادة مسجلة لهذا المدرس.')
    _positive = models.Constraint('CHECK(hours >= 0 AND amount >= 0)', 'راجع الساعات والتكلفة.')


class Section(models.Model):
    _inherit = 'mk.edu.section'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._prepare_profiles()
        return records

    def write(self, vals):
        result = super().write(vals)
        if 'teacher_id' in vals:
            self._prepare_profiles()
        return result

    def _prepare_profiles(self):
        # Only mirror teacher/company pairs already assigned by an authorized section write.
        teachers = self.env['mk.edu.teacher'].sudo()
        for company, sections in self.grouped('company_id').items():
            assigned = sections.teacher_id
            known = teachers.search([('company_id', '=', company.id), ('user_id', 'in', assigned.ids)])
            missing = set(assigned.ids) - set(known.user_id.ids)
            if missing:
                teachers.create([{'user_id': uid, 'company_id': company.id} for uid in sorted(missing)])


class Student(models.Model):
    _inherit = 'mk.edu.student'

    emergency_contact = fields.Char('جهة اتصال الطوارئ', groups='mk_edu.group_manager')
    library_card = fields.Char('رقم بطاقة المكتبة', groups='mk_edu.group_manager', copy=False)
    skill_ids = fields.One2many('mk.edu.skill', 'student_id', string='المهارات')
    _card = models.Constraint('UNIQUE(company_id, library_card)', 'رقم بطاقة المكتبة مستخدم بالفعل.')


class Skill(models.Model):
    _name = 'mk.edu.skill'
    _inherit = 'mk.edu.record'
    _description = 'مهارة طالب'
    _fixed_fields = {'company_id', 'student_id'}

    student_id = fields.Many2one('mk.edu.student', 'الطالب', required=True, check_company=True)
    name = fields.Char('المهارة', required=True)
    category = fields.Char('التصنيف')
    progress = fields.Integer('نسبة الإتقان')
    _percent = models.Constraint('CHECK(progress BETWEEN 0 AND 100)', 'النسبة بين صفر ومائة.')


class Project(models.Model):
    _inherit = 'mk.edu.project'

    committee_ids = fields.Many2many('res.users', string='لجنة المناقشة', check_company=True)
    report_ids = fields.One2many('mk.edu.project.report', 'project_id', string='متابعة المشروع')


class ProjectReport(models.Model):
    _name = 'mk.edu.project.report'
    _inherit = 'mk.edu.workflow'
    _description = 'متابعة مشروع التخرج'
    _fixed_fields = {'company_id', 'project_id', 'kind'}

    project_id = fields.Many2one('mk.edu.project', 'المشروع', required=True, check_company=True)
    name = fields.Char('الموضوع', required=True)
    kind = fields.Selection([('report', 'تقرير تقدم'), ('extension', 'طلب تمديد')], string='النوع',
                            default='report', required=True)
    note = fields.Text('التفاصيل', required=True)
    deadline = fields.Date('الموعد المقترح')
    state = fields.Selection([('draft', 'مفتوح'), ('done', 'معتمد'), ('rejected', 'مرفوض')],
                             string='الحالة', default='draft', required=True, readonly=True)

    def action_accept(self):
        self._require('draft')
        self.project_id.lock_for_update()
        if self.project_id.state == 'done':
            raise ValidationError(self.env._('المشروع مكتمل.'))
        if self.kind == 'extension':
            if not self.deadline or self.deadline <= self.project_id.due:
                raise ValidationError(self.env._('اختر موعدًا بعد الموعد الحالي.'))
            self.project_id.due = self.deadline
        self._transition(state='done')

    def action_reject(self):
        self._require('draft')
        self._transition(state='rejected')


class PlacementApplication(models.Model):
    _name = 'mk.edu.placement.application'
    _inherit = 'mk.edu.workflow'
    _description = 'طلب تدريب'
    _fixed_fields = {'company_id', 'placement_id', 'student_id'}
    _rec_name = 'student_id'

    placement_id = fields.Many2one('mk.edu.placement', 'فرصة التدريب', required=True, check_company=True)
    student_id = fields.Many2one('mk.edu.student', 'الطالب', required=True, check_company=True)
    note = fields.Text('المهارات والملاحظات')
    state = fields.Selection([('draft', 'مقدم'), ('done', 'مقبول'), ('rejected', 'مرفوض')],
                             string='الحالة', default='draft', required=True, readonly=True)
    _unique = models.Constraint('UNIQUE(placement_id, student_id)', 'يوجد طلب سابق لنفس الطالب.')

    def action_accept(self):
        self._require('draft')
        self.placement_id.lock_for_update()
        if self.placement_id.state != 'open':
            raise ValidationError(self.env._('افتح فرصة التدريب أولاً.'))
        self.placement_id.write({'student_ids': [Command.link(self.student_id.id)]})
        self._transition(state='done')

    def action_reject(self):
        self._require('draft')
        self._transition(state='rejected')


class Agreement(models.Model):
    _name = 'mk.edu.agreement'
    _inherit = 'mk.edu.service'
    _description = 'اشتراك النقل المدرسي'
    _fixed_fields = {'company_id', 'enrollment_id', 'vehicle_id'}

    _controlled = {'state': 'draft', 'invoice_id': False}
    invoice_id = fields.Many2one('account.move', 'فاتورة النقل', check_company=True, readonly=True,
                                 ondelete='restrict', copy=False)
    _invoice_unique = models.Constraint('UNIQUE(invoice_id)', 'الفاتورة مسجلة على اشتراك آخر.')

    name = fields.Char('خط السير', required=True)
    vehicle_id = fields.Many2one('fleet.vehicle', 'الحافلة', required=True, check_company=True)
    start = fields.Date('البداية', required=True)
    end = fields.Date('النهاية', required=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    amount = fields.Monetary('تكلفة الاشتراك', required=True)
    state = fields.Selection([('draft', 'مسودة'), ('done', 'مؤكد'), ('rejected', 'ملغي')],
                             string='الحالة', default='draft', required=True, readonly=True)
    _period = models.Constraint('CHECK("end" >= start AND amount >= 0)', 'راجع الفترة والتكلفة.')

    def action_accept(self):
        self._require('draft')
        self._active(self.start)
        self._active(self.end)
        if self.search_count([('enrollment_id', '=', self.enrollment_id.id), ('state', '=', 'done'),
                              ('vehicle_id', '=', self.vehicle_id.id), ('start', '<=', self.end),
                              ('end', '>=', self.start)]):
            raise ValidationError(self.env._('يوجد اشتراك مؤكد متداخل لهذه الحافلة.'))
        if self.bill_unit != 'once':
            self._open_schedule()
            return
        invoice = self._bus_invoice() if self.amount else False
        self._transition(state='done', invoice_id=invoice.id if invoice else False)

    def _bus_invoice(self, period_start=None, period_end=None):
        if not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(self.env._('يلزم تصريح الفوترة لتأكيد الاشتراك المدفوع.'))
        guardian = self.enrollment_id.student_id.guardian_id
        if not guardian or self.currency_id.is_zero(self.amount):
            raise ValidationError(self.env._('راجع ولي الأمر وقيمة الاشتراك.'))
        return self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'out_invoice', 'partner_id': guardian.id, 'company_id': self.company_id.id,
            'currency_id': self.currency_id.id, 'invoice_origin': 'BUS/%s' % self.id,
            **({'invoice_payment_term_id': self.payment_term_id.id} if self.payment_term_id else {}),
            'invoice_line_ids': [Command.create({
                'name': self.env._('نقل مدرسي · %s · %s · %s إلى %s', self.name,
                                    self.enrollment_id.display_name, period_start or self.start, period_end or self.end),
                'quantity': 1, 'price_unit': self.amount,
                **({'product_id': self.product_id.id} if self.product_id else {}),
            })],
        })

    def action_bill_existing(self):
        self._require('done')
        if self.invoice_id or not self.amount:
            raise ValidationError(self.env._('الاشتراك مجاني أو سبق إصدار فاتورته.'))
        self._transition(invoice_id=self._bus_invoice().id)

    def action_reject(self):
        self._require('draft')
        self._transition(state='rejected')


class Event(models.Model):
    _inherit = 'event.event'

    school_section_id = fields.Many2one('mk.edu.section', 'الشعبة المشاركة', check_company=True,
                                        groups='mk_edu.group_manager')


class Meeting(models.Model):
    _inherit = 'calendar.event'

    school_section_id = fields.Many2one('mk.edu.section', 'شعبة الاجتماع', groups='mk_edu.group_manager')


class Task(models.Model):
    _inherit = 'mk.edu.task'

    reviewer_id = fields.Many2one('res.users', 'مراجع التقييم', check_company=True)
    venue_id = fields.Many2one('mk.edu.room', 'قاعة الاختبار', check_company=True, domain=[('kind', '=', 'class')])


class Admission(models.Model):
    _inherit = 'mk.edu.admission'

    previous_school = fields.Char('المدرسة السابقة')
    previous_result = fields.Char('آخر نتيجة')
    previous_program = fields.Char('الصف أو البرنامج السابق')
    intake_origin = fields.Selection([
        ('website', 'موقع المدرسة'), ('visit', 'زيارة المدرسة'), ('referral', 'ترشيح'),
        ('event', 'فعالية'), ('ad', 'إعلان'), ('other', 'أخرى'),
    ], string='مصدر التقديم')
    intake_campaign = fields.Char('الحملة')
    intake_medium = fields.Char('وسيلة التواصل')
    intake_referrer = fields.Char('جهة الترشيح', copy=False)
    intake_location = fields.Char('المدينة أو المنطقة')

    @api.constrains('intake_referrer', 'intake_origin')
    def _check_origin(self):
        for row in self:
            if row.intake_origin == 'referral' and not (row.intake_referrer or '').strip():
                raise ValidationError(self.env._('حدّد جهة الترشيح أو غيّر مصدر التقديم.'))

    requirements = fields.Text('شروط ومتطلبات إضافية')


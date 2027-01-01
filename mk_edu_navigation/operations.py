from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class IntakeItem(models.Model):
    _name = 'mk.edu.intake.item'
    _inherit = 'mk.edu.record'
    _description = 'حقل نموذج التقديم'
    _order = 'sequence, id'
    _fixed_fields = {'template_id', 'company_id'}

    template_id = fields.Many2one('mk.edu.intake.template', required=True, check_company=True, ondelete='cascade')
    name = fields.Char('السؤال', required=True, size=120)
    sequence = fields.Integer('الترتيب', default=10)
    mandatory = fields.Boolean('إلزامي')
    kind = fields.Selection([('text', 'نص'), ('date', 'تاريخ'), ('email', 'بريد'), ('select', 'قائمة')],
                            string='النوع', required=True, default='text')
    choices = fields.Text('الاختيارات، كل اختيار في سطر')
    _unique = models.Constraint('UNIQUE(template_id, name)', 'السؤال مكرر.')

    def _choices(self):
        return [v.strip() for v in (self.choices or '').splitlines() if v.strip()]

    @api.constrains('choices', 'kind', 'name')
    def _check_choices(self):
        for row in self:
            choices = row._choices()
            if not row.name.strip() or (row.kind == 'select' and (
                    len(set(choices)) != len(choices) or len(choices) < 2 or any(len(c) > 160 for c in choices))):
                raise ValidationError(self.env._('أدخل سؤالًا وقيمتين مختلفتين على الأقل للقائمة.'))


class BusRoute(models.Model):
    _inherit = 'mk.edu.bus.route'

    staff_ids = fields.One2many('mk.edu.staff.ride', 'route_id', string='اشتراكات الموظفين')

    def _reserve_vehicle(self):
        self.check_access('write')
        self.lock_for_update()
        # Shared lock across overlapping routes. Only the assigned vehicle is locked.
        self.vehicle_id.sudo().lock_for_update()
        if not self.seats or self._peak() >= self.seats:
            raise ValidationError(self.env._('راجع السعة وإشغال الحافلة في هذه الفترة.'))

    def action_staff(self):
        self.ensure_one()
        self.check_access('write')
        return dict(type='ir.actions.act_window', name='اشتراك موظف', res_model='mk.edu.staff.ride',
                    views=[(False, 'form')], context=dict(default_route_id=self.id, default_company_id=self.company_id.id))


class StaffRide(models.Model):
    _name = 'mk.edu.staff.ride'
    _inherit = 'mk.edu.workflow'
    _description = 'اشتراك نقل موظف'
    _rec_name = 'employee_id'
    _fixed_fields = {'route_id', 'employee_id', 'company_id'}
    _controlled = {'state': 'draft', 'invoice_id': False}

    route_id = fields.Many2one('mk.edu.bus.route', 'الخط', required=True, check_company=True, ondelete='restrict')
    employee_id = fields.Many2one('hr.employee', 'الموظف', required=True, check_company=True, ondelete='restrict')
    pickup_point = fields.Char('محطة الركوب', required=True)
    amount = fields.Monetary(related='route_id.cost', string='قيمة الاشتراك')
    currency_id = fields.Many2one(related='company_id.currency_id')
    state = fields.Selection([('draft', 'طلب'), ('done', 'مؤكد'), ('rejected', 'مرفوض')], required=True, string='الحالة')
    invoice_id = fields.Many2one('account.move', 'الفاتورة', check_company=True, ondelete='restrict', readonly=True,
                                 groups='account.group_account_invoice')
    _one = models.UniqueIndex("(route_id, employee_id) WHERE state != 'rejected'", 'الموظف مشترك بالفعل.')

    def action_reject(self):
        self._require('draft')
        self._transition(state='rejected')

    def action_accept(self):
        self._require('draft')
        route = self.route_id
        route._reserve_vehicle()
        employee = self.env['hr.employee.public'].browse(self.employee_id.id).exists()
        if not employee:
            raise ValidationError(self.env._('الموظف غير متاح في دليل المدرسة.'))
        employee.check_access('read')
        # Serialize overlapping subscriptions for the same employee on different vehicles.
        self.employee_id.sudo().lock_for_update()
        if not self.pickup_point.strip() or not employee.active or employee.company_id != self.company_id:
            raise ValidationError(self.env._('راجع الموظف ومحطة الركوب.'))
        if self.search_count([('employee_id', '=', employee.id), ('state', '=', 'done'),
                              ('route_id.start', '<=', route.end), ('route_id.end', '>=', route.start)]):
            raise ValidationError(self.env._('يوجد اشتراك مؤكد لهذا الموظف في نفس الفترة.'))
        vals = dict(state='done')
        if route.cost:
            if not self.env.user.has_group('account.group_account_invoice'):
                raise AccessError(self.env._('يلزم تصريح الفوترة.'))
            partner = employee.work_contact_id
            if not partner or partner == self.company_id.partner_id or self.currency_id.is_zero(route.cost):
                raise ValidationError(self.env._('راجع جهة اتصال الموظف وقيمة الاشتراك.'))
            invoice = self.env['account.move'].with_company(self.company_id).create({
                'move_type': 'out_invoice', 'partner_id': partner.id, 'company_id': self.company_id.id,
                'currency_id': self.currency_id.id, 'invoice_origin': f'STAFF-BUS/{self.id}',
                **({'invoice_payment_term_id': route.payment_term_id.id} if route.payment_term_id else {}),
                'invoice_line_ids': [Command.create(dict(
                    name=self.env._('نقل الموظفين · %s', route.name), quantity=1, price_unit=route.cost,
                    **({'product_id': route.product_id.id} if route.product_id else {})))],
            })
            vals['invoice_id'] = invoice.id
        self._transition(**vals)


class Section(models.Model):
    _inherit = 'mk.edu.section'

    monthly_roll = fields.Boolean('إنشاء كشف شهري تلقائي للحصص', groups='mk_edu.group_manager')

    def action_month(self):
        self.ensure_one()
        self.check_access('write')
        record = self._month(fields.Date.context_today(self))
        return dict(type='ir.actions.act_window', name='كشف الشهر', res_model=record._name,
                    views=[(False, 'form')], res_id=record.id)

    def _month(self, day):
        self.ensure_one()
        self.lock_for_update()
        start = fields.Date.start_of(day, 'month')
        model = self.env['mk.edu.roll.month']
        return model.search([('section_id', '=', self.id), ('month', '=', start)], limit=1) or model.create({
            'section_id': self.id, 'company_id': self.company_id.id, 'month': start})

    @api.model
    def _generate_months(self):
        day = fields.Date.today()
        for section in self.search([('monthly_roll', '=', True), ('year_id.date_start', '<=', day),
                                    ('year_id.date_end', '>=', day)], order='id'):
            section._month(day)


class RollMonth(models.Model):
    _name = 'mk.edu.roll.month'
    _inherit = 'mk.edu.record'
    _description = 'كشف الحصص الشهري'
    _rec_name = 'section_id'
    _order = 'month desc, section_id'
    _fixed_fields = {'company_id', 'section_id', 'month'}

    section_id = fields.Many2one('mk.edu.section', 'الشعبة', required=True, check_company=True, ondelete='restrict')
    month = fields.Date('أول الشهر', required=True)
    lesson_ids = fields.Many2many('mk.edu.lesson', compute='_summarize', string='حصص الشهر')
    lesson_count = fields.Integer('الحصص', compute='_summarize')
    missing = fields.Integer('حالات ناقصة حتى اليوم', compute='_summarize')
    _unique = models.Constraint('UNIQUE(section_id, month)', 'الكشف موجود لهذه الشعبة.')

    @api.constrains('section_id', 'month')
    def _dates(self):
        for row in self:
            year = row.section_id.year_id
            if row.month.day != 1 or row.month > year.date_end or fields.Date.end_of(row.month, 'month') < year.date_start:
                raise ValidationError(self.env._('اختر أول يوم من شهر داخل العام الدراسي.'))

    @api.depends_context('uid')
    @api.depends('month', 'section_id')
    def _summarize(self):
        for row in self:
            lessons = self.env['mk.edu.lesson']
            if row.month and row.section_id:
                lessons = lessons.search([('section_id', '=', row.section_id.id), ('date', '>=', row.month),
                                          ('date', '<=', fields.Date.end_of(row.month, 'month'))])
            row.lesson_ids = lessons
            row.lesson_count = len(lessons)
            row.missing = sum(lessons.filtered(lambda r: r.date <= fields.Date.today()).mapped('pending_count'))

    def action_marks(self):
        self.ensure_one()
        self.check_access('read')
        return dict(type='ir.actions.act_window', name='الحضور المسجل', res_model='mk.edu.period.attendance',
                    views=[(self.env.ref('mk_edu_navigation.period_list').id, 'list'), (False, 'pivot')],
                    domain=[('lesson_id', 'in', self.lesson_ids.ids)], context={'create': False})


class Lesson(models.Model):
    _inherit = 'mk.edu.lesson'

    def action_saved_marks(self):
        self.ensure_one()
        self.check_access('read')
        return dict(type='ir.actions.act_window', name='كشف الحصة', res_model='mk.edu.period.attendance',
                    views=[(self.env.ref('mk_edu_navigation.period_list').id, 'list')],
                    domain=[('lesson_id', '=', self.id)], context={'create': False})


class Room(models.Model):
    _inherit = 'mk.edu.room'

    sub_room_ids = fields.One2many('mk.edu.room', 'parent_id', string='المرافق الفرعية')


class Resource(models.Model):
    _inherit = 'mk.edu.resource'

    publisher = fields.Char('الناشر')
    edition = fields.Char('الطبعة')
    language_id = fields.Many2one('res.lang', 'اللغة')


class Notice(models.Model):
    _inherit = 'mk.edu.notice'

    urgent = fields.Boolean('عاجل، يعرض أولًا')
    academic_year = fields.Many2one(related='section_id.year_id', string='العام الدراسي')
    notice_term_id = fields.Many2one('mk.edu.term', string='الفصل الدراسي', check_company=True, ondelete='restrict')

    @api.constrains('section_id', 'notice_term_id', 'date_from', 'date_to')
    def _term_dates(self):
        for row in self:
            term = row.notice_term_id
            if term and (term.year_id != row.section_id.year_id or not row.date_from or not row.date_to
                         or row.date_from < term.start or row.date_to > term.end):
                raise ValidationError(self.env._('حدّد مدة الإعلان داخل الفصل الدراسي المختار.'))

    @api.onchange('notice_term_id')
    def _fill_term(self):
        if self.notice_term_id:
            self.date_from = self.notice_term_id.start
            self.date_to = self.notice_term_id.end


class Homework(models.Model):
    _inherit = 'mk.edu.task'

    retry_ids = fields.One2many('mk.edu.retry', 'task_id', string='منح محاولات فردية', copy=False)


class Retry(models.Model):
    _name = 'mk.edu.retry'
    _inherit = 'mk.edu.record'
    _description = 'منح محاولات إضافية لطالب'
    _rec_name = 'enrollment_id'

    task_id = fields.Many2one('mk.edu.task', 'الواجب', required=True, check_company=True, ondelete='restrict')
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'قيد الطالب', required=True, check_company=True, ondelete='restrict')
    attempts = fields.Integer('المحاولات الممنوحة', default=1, required=True)
    reason = fields.Char('السبب', required=True)
    _positive = models.Constraint('CHECK(attempts > 0)', 'عدد المحاولات يجب أن يكون موجبًا.')

    @api.model_create_multi
    def create(self, vals_list):
        grants = super().create(vals_list)
        for grant in grants:
            task = grant.task_id
            task.check_access('write')
            task.lock_for_update()
            reg = grant.enrollment_id
            reg.check_access('read')
            if (not grant.reason.strip() or task.kind != 'homework' or not task._allows_submission()
                    or task._deadline() < fields.Date.today() or reg.state != 'active'
                    or not task._available_to(reg) or not task.submission_ids.filtered(
                        lambda s: s.enrollment_id == reg and s.state == 'draft')):
                raise ValidationError(self.env._('يلزم تسليم غير مصحح وواجب مفتوح خلال المهلة وسبب للمنحة.'))
        return grants


class LibraryLoan(models.Model):
    _inherit = 'mk.edu.loan'
    _fixed_fields = {'company_id', 'enrollment_id', 'faculty_id', 'book_id', 'issued', 'due'}

    enrollment_id = fields.Many2one(required=False)
    faculty_id = fields.Many2one('mk.edu.teacher', 'المدرس المستعير', check_company=True, ondelete='restrict')
    _borrower = models.Constraint('CHECK((enrollment_id IS NULL) <> (faculty_id IS NULL))',
                                  'اختر مستعيرًا واحدًا، طالبًا أو مدرسًا.')

    def action_return(self):
        result = super().action_return()
        # Release the partial unique index before a new loan in the same transaction.
        self.flush_recordset(['state'])
        return result

    @api.depends('faculty_id', 'enrollment_id')
    def _compute_display_name(self):
        for loan in self:
            loan.display_name = loan.faculty_id.display_name or loan.enrollment_id.display_name

    @api.constrains('issued', 'enrollment_id', 'faculty_id')
    def _check_issued(self):
        student_loans = self.filtered('enrollment_id')
        super(LibraryLoan, student_loans)._check_issued()
        for loan in self - student_loans:
            if not loan.faculty_id or loan.issued > fields.Date.context_today(loan):
                raise ValidationError(self.env._('راجع المستعير ويوم الإعارة.'))
            loan.faculty_id.check_access('read')


class FacultyVisit(models.Model):
    _name = 'mk.edu.faculty.visit'
    _inherit = 'mk.edu.workflow'
    _description = 'زيارة مدرس للعيادة'
    _rec_name = 'user_id'
    _fixed_fields = {'company_id', 'user_id', 'date'}

    user_id = fields.Many2one('res.users', 'المدرس', required=True, check_company=True, ondelete='restrict',
                              domain=[('share', '=', False)])
    date = fields.Date('تاريخ الزيارة', default=fields.Date.context_today, required=True)
    note = fields.Text('ملاحظات العيادة', required=True, groups='mk_edu_school.group_clinic')
    followup = fields.Text('المتابعة', groups='mk_edu_school.group_clinic')
    state = fields.Selection([('draft', 'مفتوحة'), ('done', 'مغلقة')], string='الحالة', required=True,
                             readonly=True, default='draft')

    @api.constrains('user_id', 'company_id', 'date')
    def _verify_teacher(self):
        for visit in self:
            # Clinic users need only a yes/no check, not access to teaching or payroll records.
            if visit.date > fields.Date.context_today(visit) or not self.env['mk.edu.teacher'].sudo().search_count([
                    ('company_id', '=', visit.company_id.id), ('user_id', '=', visit.user_id.id)], limit=1):
                raise ValidationError(self.env._('راجع ملف المدرس في المدرسة وتاريخ الزيارة.'))

    def action_close(self):
        self._require('draft')
        self._transition(state='done')

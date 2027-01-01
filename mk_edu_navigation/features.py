from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError


class Assignment(models.Model):
    _inherit = 'mk.edu.task'

    target_ids = fields.Many2many('mk.edu.enrollment', string='طلاب محددون', check_company=True)
    grace_days = fields.Integer('مهلة إضافية بالأيام')
    extra_tries = fields.Integer('محاولات إضافية')
    quiz_policy = fields.Selection([('single', 'محاولة واحدة'), ('best', 'الأعلى'), ('last', 'الأخيرة')],
                                   default='single', string='النتيجة المعتمدة')
    exam_session_id = fields.Many2one('mk.edu.exam.session', string='جلسة الامتحان', check_company=True)
    _limits = models.Constraint('CHECK(grace_days >= 0 AND extra_tries >= 0)', 'راجع المهلة وعدد المحاولات.')

    @api.constrains('section_id', 'kind', 'exam_session_id', 'due', 'target_ids', 'grace_days', 'extra_tries')
    def _check_policy(self):
        for task in self:
            if task.kind != 'homework' and (task.grace_days or task.extra_tries or task.target_ids):
                raise ValidationError(self.env._('التخصيص والمهلة والمحاولات الإضافية للواجبات فقط.'))
            if (task._deadline() > task.section_id.year_id.date_end or
                    any(e.section_id != task.section_id for e in task.target_ids)):
                raise ValidationError(self.env._('اختر طلاب الشعبة ومهلة داخل العام.'))
            session = task.exam_session_id
            if session and (task.kind != 'exam' or session.section_id != task.section_id
                            or not session.start <= task.due <= session.end):
                raise ValidationError(self.env._('راجع نوع الامتحان وشعبته وتاريخ الجلسة.'))

    def write(self, vals):
        if {'target_ids', 'quiz_policy'} & vals.keys() and self.submission_ids:
            raise ValidationError(self.env._('لا يمكن تغيير الجمهور أو سياسة النتيجة بعد التسليم.'))
        return super().write(vals)

    def _roster_domain(self):
        domain = [('section_id', '=', self.section_id.id), ('state', '=', 'active')]
        if self.target_ids:
            domain.append(('id', 'in', self.target_ids.ids))
        return domain

    def _available_to(self, enrollment):
        return super()._available_to(enrollment) and (not self.target_ids or enrollment in self.target_ids)

    def _deadline(self):
        return fields.Date.add(self.due, days=self.grace_days)

    def _multiple_attempts(self):
        return self.quiz_policy in ('best', 'last')

    def _quiz_result(self, matches):
        if not self._multiple_attempts():
            return super()._quiz_result(matches)
        eligible = matches.filtered(lambda m: self.section_id.year_id.date_start <=
                                    fields.Datetime.context_timestamp(self, m.end_datetime).date() <= self.due)
        if self.quiz_policy == 'best':
            return eligible.sorted(lambda m: (m.scoring_percentage, m.end_datetime, m.id))[-1:]
        return eligible[-1:]


class Submission(models.Model):
    _inherit = 'mk.edu.submission'

    revision_ids = fields.One2many('mk.edu.revision', 'submission_id', string='المحاولات اللاحقة', readonly=True)
    latest_answer = fields.Text('الإجابة الحالية', compute='_compute_latest')

    @api.depends('answer', 'revision_ids.answer')
    def _compute_latest(self):
        for row in self:
            row.latest_answer = row.revision_ids.sorted('id')[-1:].answer or row.answer

    def _current_answer(self):
        return self.latest_answer

    def _can_retry(self):
        return (self.state == 'draft' and self.task_id.kind == 'homework' and
                self.task_id._deadline() >= fields.Date.today() and
                self.task_id._allows_submission() and
                len(self.revision_ids) < self.task_id.extra_tries + sum(
                    self.task_id.retry_ids.filtered(lambda r: r.enrollment_id == self.enrollment_id).mapped('attempts')))

    def _resubmit(self, answer):
        self.lock_for_update()
        if self._can_retry() and answer != self.latest_answer:
            self.env['mk.edu.revision'].create(dict(company_id=self.company_id.id,
                                                    submission_id=self.id, answer=answer))


class Revision(models.Model):
    _name = 'mk.edu.revision'
    _inherit = 'mk.edu.record'
    _description = 'محاولة إضافية'
    _rec_name = 'submission_id'

    submission_id = fields.Many2one('mk.edu.submission', 'التسليم', required=True, check_company=True)
    answer = fields.Text('الإجابة', required=True)


class Session(models.Model):
    _name = 'mk.edu.exam.session'
    _inherit = 'mk.edu.record'
    _description = 'جلسة امتحانات'
    _fixed_fields = {'company_id', 'section_id', 'start', 'end'}

    name = fields.Char('الجلسة', required=True)
    section_id = fields.Many2one('mk.edu.section', 'الشعبة', required=True, check_company=True)
    start = fields.Date('البداية', required=True)
    end = fields.Date('النهاية', required=True)
    task_ids = fields.One2many('mk.edu.task', 'exam_session_id', string='الامتحانات')

    @api.constrains('start', 'end', 'section_id')
    def _dates(self):
        for row in self:
            year = row.section_id.year_id
            if not year.date_start <= row.start <= row.end <= year.date_end:
                raise ValidationError(self.env._('يجب أن تقع فترة الامتحانات داخل العام الدراسي.'))


class Intake(models.Model):
    _inherit = 'mk.edu.section'

    applications_from = fields.Date('فتح التقديم')
    applications_to = fields.Date('إغلاق التقديم')
    entry_min = fields.Integer('الحد الأدنى للسن')
    entry_max = fields.Integer('الحد الأقصى للسن')
    intake_terms = fields.Text('شروط التقديم')
    _window = models.Constraint('CHECK(applications_from <= applications_to)', 'راجع تواريخ التقديم.')
    _ages = models.Constraint('CHECK(entry_min >= 0 AND entry_max >= 0 AND (entry_max = 0 OR entry_max >= entry_min))',
                              'راجع حدود سن القبول.')


class Admission(models.Model):
    _inherit = 'mk.edu.admission'

    intake_terms = fields.Text(related='section_id.intake_terms', string='شروط الشعبة')

    @api.constrains('section_id')
    def _check_window(self):
        for row in self:
            section = row.section_id
            today = fields.Date.context_today(row)
            if ((section.applications_from and today < section.applications_from)
                    or (section.applications_to and today > section.applications_to)):
                raise ValidationError(self.env._('التقديم مغلق لهذه الشعبة.'))

    def _check_age(self):
        self.ensure_one()
        section = self.section_id
        date = section.year_id.date_start
        birth = self.birth_date
        age = date.year - birth.year - ((date.month, date.day) < (birth.month, birth.day))
        if age < section.entry_min or (section.entry_max and age > section.entry_max):
            raise ValidationError(self.env._('عمر الطالب في أول العام لا يوافق شروط الشعبة.'))

    def action_review(self):
        self._check_age()
        return super().action_review()

    def action_accept(self):
        self._check_age()
        return super().action_accept()


class Student(models.Model):
    _inherit = 'mk.edu.student'

    billing_currency_id = fields.Many2one(related='company_id.currency_id')
    billed_total = fields.Monetary('إجمالي الفواتير المرحلة', compute='_billing', currency_field='billing_currency_id',
                                   groups='mk_edu.group_manager', compute_sudo=False)
    billed_paid = fields.Monetary('المسدد', compute='_billing', currency_field='billing_currency_id',
                                  groups='mk_edu.group_manager', compute_sudo=False)
    billed_due = fields.Monetary('المتبقي', compute='_billing', currency_field='billing_currency_id',
                                 groups='mk_edu.group_manager', compute_sudo=False)

    @api.depends_context('uid', 'company')
    @api.depends('enrollment_ids.invoice_id.amount_residual', 'enrollment_ids.invoice_id.state')
    def _billing(self):
        for student in self:
            total = due = 0
            if student.id and self.env.user.has_group('account.group_account_invoice'):
                for key in ('bills', 'bus_bills'):
                    target, domain = student._school_target(key)
                    invoices = target.search(domain + [('state', '=', 'posted')])
                    total += sum(invoices.mapped('amount_total_signed'))
                    due += sum(invoices.mapped('amount_residual_signed'))
            student.billed_total = total
            student.billed_due = due
            student.billed_paid = total - due


class Teacher(models.Model):
    _inherit = 'mk.edu.teacher'

    library_number = fields.Char('بطاقة المكتبة', copy=False)
    _library_unique = models.Constraint('UNIQUE(company_id, library_number)', 'بطاقة المعلم مستخدمة.')


class Subject(models.Model):
    _inherit = 'mk.edu.subject.cost'

    code = fields.Char('رمز المادة')
    category = fields.Selection([('core', 'أساسية'), ('elective', 'اختيارية')], string='نوع المادة', default='core')
    department = fields.Char('القسم')
    credits = fields.Float('الساعات المعتمدة')
    _credits = models.Constraint('CHECK(credits >= 0)', 'راجع الساعات المعتمدة.')


class Guardian(models.Model):
    _inherit = 'mk.edu.delegation'

    relation = fields.Char('تفاصيل الصلة')
    contact_phone = fields.Char(related='partner_id.phone', string='الهاتف', groups='mk_edu.group_manager')
    contact_email = fields.Char(related='partner_id.email', string='البريد', groups='mk_edu.group_manager')
    children_ids = fields.Many2many('mk.edu.student', compute='_children', string='الأبناء المفوضون',
                                    groups='mk_edu.group_manager')

    def _children(self):
        for row in self:
            row.children_ids = row._family_students() if row.partner_id else False


class Room(models.Model):
    _inherit = 'mk.edu.room'

    code = fields.Char('رمز المرفق')
    parent_id = fields.Many2one('mk.edu.room', 'المرفق الرئيسي', check_company=True, ondelete='restrict')
    _code = models.Constraint('UNIQUE(campus_id, code)', 'الرمز مسجل بالفرع.')

    @api.constrains('parent_id', 'campus_id')
    def _parent(self):
        if self._has_cycle() or any(r.parent_id and r.parent_id.campus_id != r.campus_id for r in self):
            raise ValidationError(self.env._('اختر مرفقًا رئيسيًا في الفرع نفسه دون تكرار هرمي.'))


class Book(models.Model):
    _inherit = 'mk.edu.book'

    media = fields.Selection([('book', 'كتاب'), ('magazine', 'دورية'), ('audio', 'صوتي'), ('video', 'مرئي')],
                             default='book', string='الوسيط')
    isbn = fields.Char('الرقم الدولي')
    available_copies = fields.Integer('النسخ المتاحة', compute='_copies')
    total_copies = fields.Integer('إجمالي النسخ', compute='_copies')

    @api.depends('loan_ids.state', 'isbn', 'name', 'author', 'media')
    def _copies(self):
        for book in self:
            domain = [('company_id', '=', book.company_id.id)]
            domain += [('isbn', '=', book.isbn)] if book.isbn else [
                ('name', '=', book.name), ('author', '=', book.author), ('media', '=', book.media), ('isbn', '=', False)]
            books = self.search(domain)
            borrowed = self.env['mk.edu.loan'].search([('book_id', 'in', books.ids), ('state', '=', 'draft')])
            book.total_copies = len(books)
            book.available_copies = len(books - borrowed.book_id)


class Placement(models.Model):
    _inherit = 'mk.edu.placement'

    responsible_id = fields.Many2one('res.users', 'مسؤول التدريب', check_company=True)
    skills = fields.Text('المهارات المطلوبة')
    experience = fields.Char('الخبرات المطلوبة')
    mode = fields.Selection([('site', 'حضوري'), ('remote', 'عن بعد'), ('hybrid', 'هجين')], string='نمط التدريب')


class Project(models.Model):
    _inherit = 'mk.edu.project'

    original_due = fields.Date('الموعد الأصلي', copy=False, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, original_due=vals.get('due')) for vals in vals_list])

    def write(self, vals):
        if 'original_due' in vals:
            raise ValidationError(self.env._('لا يمكن تغيير الموعد الأصلي.'))
        return super().write(vals)

class Campus(models.Model):
    _inherit = 'mk.edu.campus'

    parent_id = fields.Many2one('mk.edu.campus', 'الفرع الرئيسي', check_company=True, ondelete='restrict')
    section_ids = fields.One2many('mk.edu.section', 'campus_id', string='شعب الفرع')
    available_seats = fields.Integer('مقاعد متاحة حسب العام', compute='_capacity')
    total_seats = fields.Integer('السعة الحالية', compute='_capacity')

    @api.depends('section_ids.capacity', 'section_ids.remaining')
    def _capacity(self):
        today = fields.Date.context_today(self)
        for campus in self:
            current = campus.section_ids.filtered(lambda s: s.year_id.date_start <= today <= s.year_id.date_end)
            campus.available_seats = sum(current.mapped('remaining'))
            campus.total_seats = sum(current.mapped('capacity'))

    @api.constrains('parent_id')
    def _hierarchy(self):
        if self._has_cycle():
            raise ValidationError(self.env._('لا يمكن أن يكون الفرع تابعًا لنفسه.'))


class ResourceGroup(models.Model):
    _name = 'mk.edu.resource.group'
    _inherit = 'mk.edu.record'
    _description = 'تصنيف المكتبة الرقمية'

    name = fields.Char('التصنيف', required=True)
    parent_id = fields.Many2one('mk.edu.resource.group', 'التصنيف الرئيسي', check_company=True, ondelete='restrict')
    resource_ids = fields.One2many('mk.edu.resource', 'group_id', string='المصادر')
    total = fields.Integer('عدد المصادر والفروع', compute='_count')

    @api.depends('resource_ids')
    def _count(self):
        for row in self:
            row.total = self.env['mk.edu.resource'].search_count([('group_id', 'child_of', row.id)]) if row.id else 0

    @api.constrains('parent_id')
    def _hierarchy(self):
        if self._has_cycle():
            raise ValidationError(self.env._('لا يمكن تكرار التصنيف في نفس الفرع.'))

    def action_contents(self):
        self.ensure_one()
        self.check_access('read')
        return dict(type='ir.actions.act_window', name=self.name, res_model='mk.edu.resource',
                    views=[(False, 'list'), (False, 'form')], domain=[('group_id', 'child_of', self.id)],
                    context={'default_group_id': self.id, 'default_category': self.name})


class Resource(models.Model):
    _inherit = 'mk.edu.resource'

    group_id = fields.Many2one('mk.edu.resource.group', 'مسار المكتبة', check_company=True)


class Care(models.Model):
    _inherit = 'mk.edu.care'

    assignee_id = fields.Many2one('res.users', 'مسؤول المتابعة', check_company=True, groups='mk_edu.group_manager')
    reviewer_ids = fields.Many2many('res.users', 'mk_edu_care_reviewers', 'care_id', 'user_id',
                                    string='الموافقون المحددون', copy=False, check_company=True)
    approval_min = fields.Integer('الحد الأدنى للموافقات', default=1, copy=False, required=True)
    agreed_ids = fields.Many2many('res.users', 'mk_edu_care_agreed', 'care_id', 'user_id',
                                  string='وافق بالفعل', readonly=True, copy=False)
    approve_left = fields.Integer('موافقات متبقية', compute='_remaining')

    @api.depends('approval_min', 'agreed_ids', 'state')
    def _remaining(self):
        for row in self:
            row.approve_left = max(row.approval_min - len(row.agreed_ids), 0) if row.state == 'draft' else 0

    @api.constrains('reviewer_ids', 'approval_min', 'company_id')
    def _valid_reviewers(self):
        manager = self.env.ref('mk_edu.group_manager')
        for row in self:
            users = row.sudo().with_context(active_test=False).reviewer_ids
            if (not 1 <= row.approval_min <= max(1, len(users))
                    or any(not u.active or manager not in u.all_group_ids or row.company_id not in u.company_ids
                           for u in users)):
                raise ValidationError(self.env._('اختر مديرين نشطين بالمدرسة وعدد موافقات مناسبًا.'))

    decision_uid = fields.Many2one('res.users', 'صاحب القرار', readonly=True, copy=False)
    decision_at = fields.Datetime('وقت القرار', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, decision_at=False, decision_uid=False, agreed_ids=False) for vals in vals_list])

    def write(self, vals):
        if {'reviewer_ids', 'approval_min', 'note', 'date', 'kind', 'response', 'assignee_id'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(row.with_context(active_test=False).agreed_ids or row.state != 'draft' for row in self):
                raise ValidationError(self.env._('لا يمكن تغيير الطلب أو مسار القرار بعد التصويت.'))
        if {'decision_uid', 'decision_at', 'agreed_ids'} & vals.keys():
            raise ValidationError(self.env._('يُسجّل القرار تلقائيًا.'))
        return super().write(vals)

    def _decide(self, status):
        self._require('draft')
        request = self.with_context(active_test=False)
        if request.reviewer_ids:
            if self.env.user not in request.reviewer_ids or self.env.user in request.agreed_ids:
                raise ValidationError(self.env._('التصويت متاح مرة واحدة للموافق المحدد.'))
            if not (self.response or '').strip():
                raise ValidationError(self.env._('سجّل الرد قبل التصويت.'))
            if status == 'done':
                self._valid_reviewers()
                self._active(self.date)
                super().write({'agreed_ids': [Command.link(self.env.uid)]})
                if len(request.agreed_ids) < self.approval_min:
                    return
        super()._decide(status)
        self._transition(decision_uid=self.env.uid, decision_at=fields.Datetime.now())


class Notice(models.Model):
    _inherit = 'mk.edu.notice'

    subject = fields.Char('المادة الدراسية')
    audience = fields.Selection([('all', 'الطلاب والأسر'), ('guardian', 'الأسر'), ('student', 'الطلاب')],
                                string='الجمهور', default='all')
    sequence_label = fields.Char('رقم الإعلان', compute='_number')

    def _number(self):
        for row in self:
            row.sequence_label = 'N-%06d' % row.id if row.id else False

    def _for_viewer(self, enrollment, learner, guardian):
        return self.filtered(lambda n: not n.audience or n.audience == 'all'
                             or (learner and n.audience == 'student') or (guardian and n.audience == 'guardian')).sorted(
                                 lambda n: (not n.urgent, -n.id))


class Transport(models.Model):
    _inherit = 'mk.edu.agreement'

    product_id = fields.Many2one('product.product', 'خدمة النقل', check_company=True,
                                 domain=[('type', '=', 'service')])
    payment_term_id = fields.Many2one('account.payment.term', 'خطة سداد النقل', check_company=True)


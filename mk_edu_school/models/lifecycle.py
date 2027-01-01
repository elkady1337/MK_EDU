from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import float_compare


class Section(models.Model):
    _inherit = 'mk.edu.section'

    weighted = fields.Boolean('احتساب المعدل بأوزان التقييمات')
    task_ids = fields.One2many('mk.edu.task', 'section_id', readonly=True)

    def _weights(self):
        self.ensure_one()
        return {(t.subject, t.name): t.weight for t in self.task_ids} if self.weighted else {}

    def write(self, vals):
        if 'weighted' in vals:
            self.check_access('write')
            self.lock_for_update()
            if self.enrollment_ids or self.task_ids:
                raise ValidationError(self.env._('حدد طريقة التقييم قبل تسجيل الطلاب والتقييمات.'))
        return super().write(vals)


class Task(models.Model):
    _inherit = 'mk.edu.task'
    _fixed_fields = {'company_id', 'section_id', 'name', 'subject', 'due', 'maximum', 'kind', 'quiz_id', 'weight'}

    weight = fields.Float('وزن التقييم %', digits=(5, 2))
    _weight_range = models.Constraint('CHECK(weight BETWEEN 0 AND 100)', 'الوزن من صفر إلى مائة.')

    @api.constrains('section_id', 'weight', 'kind')
    def _check_weight(self):
        sections = self.section_id
        sections.check_access('read')
        sections.lock_for_update()
        for section in sections:
            if section.enrollment_ids.filtered(lambda e: e.state == 'done'):
                raise ValidationError(self.env._('لا يمكن إضافة تقييم بعد إقفال نتائج في الشعبة.'))
            weights = section.task_ids.mapped('weight')
            if section.weighted:
                if any(weight <= 0 for weight in weights) or float_compare(sum(weights), 100, precision_digits=2) > 0:
                    raise ValidationError(self.env._('يلزم وزن موجب لكل تقييم ومجموع لا يتجاوز مائة.'))
            elif any(weights):
                raise ValidationError(self.env._('الشعبة تعتمد مجموع النقاط بدون أوزان.'))


class Grade(models.Model):
    _inherit = 'mk.edu.grade'
    _rec_names_search = ['enrollment_id', 'subject', 'assessment']

    @api.depends('enrollment_id.display_name', 'subject', 'assessment')
    def _compute_display_name(self):
        for grade in self:
            grade.display_name = f'{grade.enrollment_id.display_name} · {grade.subject} · {grade.assessment}'

    review_ids = fields.One2many('mk.edu.review', 'grade_id', readonly=True, groups='mk_edu.group_manager')
    final_score = fields.Float('الدرجة المعتمدة', compute='_compute_final_score', compute_sudo=True)

    @api.depends('score', 'review_ids.state', 'review_ids.new_score')
    def _compute_final_score(self):
        # Expose only the approved mark to the class teacher, never the private review notes.
        for grade in self:
            decision = grade.review_ids.filtered(lambda r: r.state == 'done')[:1]
            grade.final_score = decision.new_score if decision else grade.score

    @api.constrains('enrollment_id', 'assessment', 'subject', 'maximum')
    def _check_plan(self):
        for grade in self:
            section = grade.enrollment_id.section_id
            if section.weighted and not section.task_ids.filtered(
                    lambda t: (t.subject, t.name, t.maximum) == (grade.subject, grade.assessment, grade.maximum)):
                raise ValidationError(self.env._('الدرجة لا تطابق خطة تقييم الشعبة.'))


class Review(models.Model):
    _name = 'mk.edu.review'
    _inherit = 'mk.edu.workflow'
    _description = 'تظلم أو دور ثان'
    _rec_name = 'grade_id'
    _order = 'id desc'
    _fixed_fields = {'company_id', 'grade_id', 'kind', 'reason'}
    _controlled = {'state': 'draft', 'decided_by': False, 'decided_on': False}

    grade_id = fields.Many2one('mk.edu.grade', 'درجة الطالب', required=True, check_company=True,
                               domain=[('enrollment_id.state', '=', 'done')], ondelete='restrict')
    subject = fields.Char(related='grade_id.subject', string='المادة')
    assessment = fields.Char(related='grade_id.assessment', string='التقييم')
    original = fields.Float(related='grade_id.score', string='الدرجة الأصلية')
    maximum = fields.Float(related='grade_id.maximum', string='النهاية الكبرى')
    kind = fields.Selection([('appeal', 'تظلم'), ('resit', 'دور ثان')], required=True, string='النوع')
    reason = fields.Text('سبب الطلب', required=True)
    response = fields.Text('قرار اللجنة')
    new_score = fields.Float('الدرجة المقترحة')
    decided_by = fields.Many2one('res.users', 'اعتمد القرار', readonly=True)
    decided_on = fields.Datetime('وقت القرار', readonly=True)
    state = fields.Selection([('draft', 'تحت المراجعة'), ('done', 'معتمد'), ('rejected', 'مرفوض')],
                             default='draft', required=True, readonly=True, string='الحالة')

    _one_open = models.UniqueIndex("(grade_id) WHERE state = 'draft'", 'هناك طلب مفتوح لنفس الدرجة.')
    _one_adjustment = models.UniqueIndex("(grade_id, kind) WHERE state = 'done'", 'تم اعتماد هذا الإجراء للدرجة.')

    def _check_result(self, check_resit=True):
        self.ensure_one()
        record = self.grade_id.enrollment_id
        record._check_stage('done')
        if not record.published or record.successor_id or record.certificate:
            raise ValidationError(self.env._('المراجعة بعد نشر النتيجة وقبل الترحيل أو التخرج فقط.'))
        if check_resit and self.kind == 'resit' and record.average >= record.section_id.pass_mark:
            raise ValidationError(self.env._('الدور الثاني مخصص لحالة عدم اجتياز السنة.'))
        return record

    @api.constrains('grade_id', 'kind', 'new_score')
    def _validate_request(self):
        for review in self:
            review._check_result()
            if not 0 <= review.new_score <= review.maximum:
                raise ValidationError(self.env._('الدرجة المقترحة خارج حدود التقييم.'))

    def _resolve(self, accepted):
        self._require('draft')
        record = self._check_result(check_resit=accepted)
        if not (self.response or '').strip():
            raise ValidationError(self.env._('اكتب قرار اللجنة.'))
        if accepted and self.kind == 'resit' and self.new_score < self.grade_id.final_score:
            raise ValidationError(self.env._('درجة الدور الثاني لا تخفض الدرجة السابقة.'))
        self._transition(state='done' if accepted else 'rejected', decided_by=self.env.uid, decided_on=fields.Datetime.now())
        if accepted:
            record._touch_result()

    def action_accept(self):
        self._resolve(True)

    def action_reject(self):
        self._resolve(False)


class Enrollment(models.Model):
    _inherit = 'mk.edu.enrollment'

    service_count = fields.Integer('خدمات مفتوحة', compute='_compute_services', groups='mk_edu.group_manager')
    loan_ids = fields.One2many('mk.edu.loan', 'enrollment_id', 'إعارات الكتب', readonly=True, groups='mk_edu.group_manager')
    passenger_ids = fields.One2many('mk.edu.passenger', 'enrollment_id', 'النقل', readonly=True, groups='mk_edu.group_manager')
    stay_ids = fields.One2many('mk.edu.stay', 'enrollment_id', 'السكن', readonly=True, groups='mk_edu.group_manager')
    meal_ids = fields.One2many('mk.edu.meal', 'enrollment_id', 'المقصف', readonly=True, groups='mk_edu.group_manager')
    result_revision = fields.Integer('إصدار النتيجة', readonly=True, copy=False)
    certificate_data = fields.Json('بيانات الشهادة وقت الاعتماد', readonly=True, copy=False)
    _protected = {
        'published': False, 'certificate': False, 'graduated_on': False, 'successor_id': False,
        'certificate_data': False, 'result_revision': 0,
    }

    @api.depends('grade_ids.final_score', 'grade_ids.maximum', 'grade_ids.subject', 'grade_ids.assessment',
                 'section_id.weighted', 'section_id.task_ids.weight', 'section_id.task_ids.name',
                 'section_id.task_ids.subject')
    def _compute_average(self):
        for record in self:
            grades = record.grade_ids
            if record.section_id.weighted:
                weights = record.section_id._weights()
                # Outstanding assessments contribute zero until marked. Closing requires the full plan.
                record.average = sum(
                    g.final_score * weights.get((g.subject, g.assessment), 0) / g.maximum
                    for g in grades if g.maximum
                )
            else:
                total = sum(grades.mapped('maximum'))
                record.average = 100 * sum(grades.mapped('final_score')) / total if total else 0

    @api.depends('loan_ids.state', 'passenger_ids.state', 'stay_ids.state', 'meal_ids.state')
    def _compute_services(self):
        counts = dict.fromkeys(self.ids, 0)
        for model, states in [('loan', ['draft']), ('stay', ['draft']), ('passenger', ['draft', 'aboard']),
                              ('meal', ['draft'])]:
            groups = self.env['mk.edu.' + model]._read_group(
                [('enrollment_id', 'in', self.ids), ('state', 'in', states)], ['enrollment_id'], ['__count'])
            for enrollment, count in groups:
                counts[enrollment.id] += count
        for record in self:
            record.service_count = counts.get(record.id, 0)

    def _check_pending_requests(self):
        if self.env['mk.edu.care'].sudo().search_count([
            ('enrollment_id', '=', self.id), ('requester_id', '!=', False), ('state', '=', 'draft'),
        ]):
            raise ValidationError(self.env._('راجع طلبات الأسرة المفتوحة قبل إتمام القيد.'))

    def action_complete(self):
        self._check_stage('active')
        self._check_pending_requests()
        self.section_id.lock_for_update()
        if self.section_id.weighted:
            tasks = self.section_id.task_ids
            if (float_compare(sum(tasks.mapped('weight')), 100, precision_digits=2)
                    or len(self.grade_ids) != len(tasks)):
                raise ValidationError(self.env._('يلزم رصد كل التقييمات ومجموع أوزان يساوي مائة.'))
        return super().action_complete()

    def _check_pass(self):
        super()._check_pass()
        if self.env['mk.edu.review'].search_count([
            ('grade_id.enrollment_id', '=', self.id), ('state', '=', 'draft'),
        ]):
            raise ValidationError(self.env._('احسم طلبات المراجعة قبل الترحيل أو التخرج.'))

    def _certificate_values(self):
        self.ensure_one()
        return {
            'school': self.section_id.campus_id.name or self.company_id.name,
            'year': self.year_id.name, 'section': self.section_id.name,
            'student': self.student_id.name, 'number': self.student_id.number, 'average': self.average,
            'grades': [[g.subject, g.assessment, g.final_score, g.maximum] for g in self.grade_ids],
        }


class Student(models.Model):
    _inherit = 'mk.edu.student'

    def action_history(self):
        self.ensure_one()
        self.check_access('read')
        return self.env.ref('mk_edu_school.history_action').report_action(self)

    def _history(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('كشف المتابعة متاح لإدارة المدرسة فقط.'))
        records = self.enrollment_ids.sorted(lambda e: (e.year_id.date_start, e.id))
        return {
            'records': records,
            'application': self.env['mk.edu.admission'].search([('enrollment_id', 'in', records.ids)], limit=1),
            'finance': self.env.user.has_group('account.group_account_invoice'),
        }

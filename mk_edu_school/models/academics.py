from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class Term(models.Model):
    _name = 'mk.edu.term'
    _inherit = 'mk.edu.record'
    _description = 'فصل دراسي'
    _fixed_fields = {'company_id', 'year_id', 'start', 'end'}

    name = fields.Char('الفصل الدراسي', required=True)
    year_id = fields.Many2one('mk.edu.year', 'العام', check_company=True, required=True)
    start = fields.Date('البداية', required=True)
    end = fields.Date('النهاية', required=True)

    @api.constrains('start', 'end', 'year_id')
    def _check_term(self):
        for term in self:
            if not term.year_id.date_start <= term.start <= term.end <= term.year_id.date_end:
                raise ValidationError(self.env._('الفصل خارج العام الدراسي.'))


class Lesson(models.Model):
    _name = 'mk.edu.lesson'
    _inherit = 'mk.edu.record'
    _description = 'حصة'
    _order = 'date, period, id'
    _fixed_fields = {'company_id', 'section_id', 'date', 'period', 'teacher_id', 'room_id', 'term_id'}

    name = fields.Char('المادة', required=True)
    plan = fields.Text('خطة الدرس')
    section_id = fields.Many2one('mk.edu.section', 'الشعبة', required=True, check_company=True)
    teacher_id = fields.Many2one('res.users', related='section_id.teacher_id', store=True, precompute=True, string='المعلم')
    term_id = fields.Many2one('mk.edu.term', 'الفصل الدراسي', required=True, check_company=True)
    date = fields.Date('التاريخ', required=True, default=fields.Date.context_today)
    period = fields.Integer('رقم الحصة', required=True)
    room_id = fields.Many2one('mk.edu.room', 'القاعة', required=True, check_company=True, domain=[('kind', '=', 'class')])
    course_id = fields.Many2one('slide.channel', 'المقرر الإلكتروني')
    _teacher = models.Constraint('UNIQUE(teacher_id, date, period)', 'المعلم مشغول في هذه الحصة.')
    _room = models.Constraint('UNIQUE(room_id, date, period)', 'القاعة محجوزة.')
    _section = models.Constraint('UNIQUE(section_id, date, period)', 'الشعبة مشغولة.')
    _period = models.Constraint('CHECK(period > 0)', 'رقم الحصة غير صالح.')

    @api.constrains('section_id', 'room_id', 'term_id', 'date')
    def _check_lesson(self):
        for lesson in self:
            section = lesson.section_id
            if (section.year_id != lesson.term_id.year_id or lesson.room_id.kind != 'class'
                    or section.capacity > lesson.room_id.capacity
                    or (section.campus_id and section.campus_id != lesson.room_id.campus_id)
                    or not lesson.term_id.start <= lesson.date <= lesson.term_id.end):
                raise ValidationError(self.env._('راجع الفصل والفرع والسعة والتاريخ.'))

    def action_roll(self):
        self.ensure_one()
        self.check_access('read')
        enrollments = self.section_id.enrollment_ids.filtered(lambda r: r.state == 'active')
        attendance = self.env['mk.edu.attendance']
        domain = [('enrollment_id', 'in', enrollments.ids), ('date', '=', self.date)]
        remaining = enrollments - attendance.search(domain).enrollment_id
        attendance.create([{'company_id': self.company_id.id, 'enrollment_id': r.id,
                            'date': self.date, 'status': 'present'} for r in remaining])
        return {'type': 'ir.actions.act_window', 'res_model': attendance._name,
                'view_mode': 'list,form', 'domain': domain}


class Assignment(models.Model):
    _name = 'mk.edu.task'
    _inherit = 'mk.edu.record'
    _description = 'تكليف أو اختبار'
    _fixed_fields = {'company_id', 'section_id', 'name', 'subject', 'due', 'maximum', 'kind', 'quiz_id'}

    name = fields.Char('اسم التقييم', required=True)
    subject = fields.Char('المادة', required=True)
    kind = fields.Selection([('homework', 'واجب'), ('quiz', 'اختبار قصير'), ('exam', 'امتحان')],
                            string='النوع', required=True, default='homework')
    section_id = fields.Many2one('mk.edu.section', 'الشعبة', check_company=True, required=True)
    instructions = fields.Text('التعليمات')
    outcome = fields.Char('ناتج التعلم')
    due = fields.Date('الموعد', required=True)
    maximum = fields.Float('النهاية الكبرى', default=100, required=True)
    quiz_id = fields.Many2one('survey.survey', 'اختبار Odoo')
    _max = models.Constraint('CHECK(maximum > 0)', 'النهاية الكبرى غير صحيحة.')
    _unique = models.Constraint('UNIQUE(section_id, subject, name)', 'التقييم مسجل.')

    @api.constrains('section_id', 'due')
    def _check_date(self):
        for task in self:
            if not task.section_id.year_id.date_start <= task.due <= task.section_id.year_id.date_end:
                raise ValidationError(self.env._('موعد خارج السنة الدراسية.'))

    def _available_to(self, enrollment):
        return self.section_id == enrollment.section_id

    def _allows_submission(self):
        return True

    def _deadline(self):
        return self.due

    def _multiple_attempts(self):
        return False

    def _quiz_result(self, matches):
        return matches if len(matches) == 1 else matches.browse()

    def action_import_quiz(self):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('مراجعة النتائج لمسؤول المدرسة.'))
        self.lock_for_update()
        quiz = self.quiz_id
        quiz.check_access('read')
        if (self.kind != 'quiz' or not quiz or quiz.scoring_type == 'no_scoring'
                or not quiz.users_login_required or not quiz.is_attempts_limited or (quiz.attempts_limit != 1 and not self._multiple_attempts())):
            raise ValidationError(self.env._('اربط اختباراً مصححاً يتطلب الدخول ومحاولة واحدة.'))
        enrollments = self.section_id.enrollment_ids.filtered(lambda e: e.state == 'active')
        links = self.env['mk.edu.delegation'].search([
            ('role', '=', 'student'), ('expires', '>=', fields.Date.today()),
            ('student_id', 'in', enrollments.student_id.ids), ('company_id', '=', self.company_id.id),
        ])
        attempts = self.env['survey.user_input'].search([
            ('survey_id', '=', quiz.id), ('test_entry', '=', False), ('state', '=', 'done'),
            ('partner_id', 'in', links.partner_id.ids), ('end_datetime', '!=', False),
        ], order='end_datetime, id')
        submissions = self.env['mk.edu.submission']
        existing = submissions.search([('task_id', '=', self.id)]).enrollment_id
        values = []
        for enrollment in enrollments - existing:
            accounts = links.filtered(lambda link: link.student_id == enrollment.student_id).partner_id
            if len(accounts) != 1:
                continue
            matches = attempts.filtered(lambda attempt: attempt.partner_id == accounts)
            matches = self._quiz_result(matches)
            if not matches:
                continue
            date = fields.Datetime.context_timestamp(self, matches.end_datetime).date()
            if not self.section_id.year_id.date_start <= date <= self.due:
                continue
            values.append({
                'task_id': self.id, 'enrollment_id': enrollment.id, 'company_id': self.company_id.id,
                'answer': self.env._('محاولة إلكترونية رقم %s', matches.id),
                'score': round(matches.scoring_percentage * self.maximum / 100, 2),
            })
        if values:
            submissions.create(values)
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': submissions._name,
                'view_mode': 'list,form', 'domain': [('task_id', '=', self.id)]}


class Submission(models.Model):
    _name = 'mk.edu.submission'
    _inherit = 'mk.edu.service'
    _description = 'تسليم وتصحيح'
    _fixed_fields = {'company_id', 'enrollment_id', 'task_id', 'answer'}
    _controlled = {'state': 'draft', 'grade_id': False}

    task_id = fields.Many2one('mk.edu.task', 'التكليف', required=True, check_company=True)
    answer = fields.Text('الإجابة', required=True)
    feedback = fields.Text('ملاحظات التصحيح')
    score = fields.Float('الدرجة')
    grade_id = fields.Many2one('mk.edu.grade', 'درجة السجل', check_company=True, readonly=True)
    state = fields.Selection([('draft', 'مسلم'), ('done', 'تم الرصد')], required=True, default='draft',
                             readonly=True, string='الحالة')
    _unique = models.Constraint('UNIQUE(task_id, enrollment_id)', 'تم التسليم من قبل.')

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for task in records.task_id.sorted('id'):
            task.lock_for_update()
            if task.kind == 'homework' and not task._allows_submission():
                raise ValidationError(self.env._('التكليف غير مفتوح للتسليم.'))
        return records

    @api.constrains('task_id', 'enrollment_id', 'score')
    def _check_task(self):
        for item in self:
            item._active(item.task_id.due)
            if (not item.task_id._available_to(item.enrollment_id)
                    or not 0 <= item.score <= item.task_id.maximum):
                raise ValidationError(self.env._('الشعبة أو الدرجة غير صحيحة.'))

    def _current_answer(self):
        return self.answer

    def _can_retry(self):
        return False

    def _resubmit(self, answer):
        return False

    def action_mark(self):
        self._require('draft')
        task = self.task_id
        grade = self.env['mk.edu.grade'].create({
            'company_id': self.company_id.id, 'enrollment_id': self.enrollment_id.id,
            'subject': task.subject, 'assessment': task.name, 'date': task.due,
            'score': self.score, 'maximum': task.maximum,
        })
        self._transition(state='done', grade_id=grade.id)


class Grade(models.Model):
    _inherit = 'mk.edu.grade'

    def write(self, vals):
        self.check_access('write')
        if self.env['mk.edu.submission'].search_count([('grade_id', 'in', self.ids)]):
            raise ValidationError(self.env._('درجة مرتبطة بتسليم مصحح.'))
        return super().write(vals)


class Enrollment(models.Model):
    _inherit = 'mk.edu.enrollment'

    def action_complete(self):
        self._check_stage('active')
        if self.env['mk.edu.submission'].search_count([('enrollment_id', '=', self.id), ('state', '=', 'draft')]):
            raise ValidationError(self.env._('صحح التسليمات المفتوحة أولاً.'))
        tasks = self.env['mk.edu.task'].search([('section_id', '=', self.section_id.id), ('kind', '=', 'exam')])
        results = {(g.subject, g.assessment, g.maximum) for g in self.grade_ids}
        if any((t.subject, t.name, t.maximum) not in results for t in tasks):
            raise ValidationError(self.env._('أكمل رصد الامتحانات أولاً.'))
        if ((self.invoice_id and self.invoice_id.state != 'posted') or
                (self.tuition and self.discount < 100 and not self.invoice_id)):
            raise ValidationError(self.env._('رحّل فاتورة المصروفات قبل إقفال السنة.'))
        return super().action_complete()


class SectionIndicators(models.Model):
    _inherit = 'mk.edu.section'

    occupied = fields.Integer('مقاعد مستخدمة', compute='_compute_summary')
    remaining = fields.Integer('مقاعد متاحة', compute='_compute_summary')
    graduates = fields.Integer('الخريجون', compute='_compute_summary')
    attendance_rate = fields.Float('الحضور %', compute='_compute_summary')
    pass_rate = fields.Float('نجاح المنشور %', compute='_compute_summary')
    collected_due = fields.Monetary('متبقي فواتير الدراسة', compute='_compute_receivable',
                                     groups='mk_edu.group_manager', currency_field='currency_id')
    currency_id = fields.Many2one(related='company_id.currency_id')

    @api.depends('capacity', 'pass_mark', 'enrollment_ids.state', 'enrollment_ids.published',
                 'enrollment_ids.certificate', 'enrollment_ids.average', 'enrollment_ids.attendance_ids.status')
    def _compute_summary(self):
        for section in self:
            active = section.enrollment_ids.filtered(lambda e: e.state in ('active', 'done'))
            marks = active.filtered('published')
            attendance = active.attendance_ids
            section.occupied = len(active)
            section.remaining = section.capacity - len(active)
            section.graduates = len(active.filtered('certificate'))
            section.attendance_rate = (
                100 * len(attendance.filtered(lambda a: a.status in ('present', 'late'))) / len(attendance)
                if attendance else 0
            )
            section.pass_rate = (
                100 * len(marks.filtered(lambda e: e.average >= section.pass_mark)) / len(marks)
                if marks else 0
            )

    @api.depends('enrollment_ids.invoice_id.amount_residual', 'enrollment_ids.invoice_id.state')
    def _compute_receivable(self):
        for section in self:
            posted = section.enrollment_ids.invoice_id.filtered(lambda move: move.state == 'posted')
            section.collected_due = sum(posted.mapped('amount_residual'))

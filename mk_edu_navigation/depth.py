import re
from datetime import date
from statistics import median, variance

from odoo import api, fields, http, models
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request


class Assignment(models.Model):
    _inherit = 'mk.edu.task'

    delivery_state = fields.Selection([('draft', 'مسودة'), ('open', 'منشور'), ('closed', 'مغلق')],
                                      default='open', required=True, string='استلام الواجب', copy=False)
    closed_by = fields.Many2one('res.users', 'أغلقه', readonly=True, copy=False)
    closed_at = fields.Datetime('وقت الإغلاق', readonly=True, copy=False)
    override_note = fields.Char('مبرر الإغلاق المبكر', copy=False, groups='mk_edu.group_manager')
    missing_ids = fields.Many2many('mk.edu.enrollment', compute='_missing_roster', string='لم يسلّموا')
    outcome_ids = fields.One2many('mk.edu.learning.outcome', 'task_id', string='نواتج التعلم')
    grade_count = fields.Integer('عدد الدرجات', compute='_grade_summary')
    grade_min = fields.Float('الأدنى', compute='_grade_summary')
    grade_max = fields.Float('الأعلى', compute='_grade_summary')
    grade_span = fields.Float('المدى', compute='_grade_summary')
    grade_mean = fields.Float('المتوسط', compute='_grade_summary')
    grade_median = fields.Float('الوسيط', compute='_grade_summary')
    grade_variance = fields.Float('تباين العينة', compute='_grade_summary')
    grade_deviation = fields.Float('الانحراف المعياري', compute='_grade_summary')
    grade_distribution = fields.Text('توزيع النسب', compute='_grade_summary')

    @api.depends_context('uid', 'company')
    @api.depends('target_ids', 'submission_ids', 'section_id.enrollment_ids.state')
    def _missing_roster(self):
        for task in self:
            task.missing_ids = task._remaining() if task.id else False

    def _remaining(self):
        return self.env['mk.edu.enrollment'].search(self._roster_domain()) - self.submission_ids.enrollment_id

    @api.depends_context('uid', 'company')
    @api.depends('section_id.enrollment_ids.grade_ids.final_score', 'target_ids', 'maximum', 'subject', 'name')
    def _grade_summary(self):
        for task in self:
            domain = task._grading_domain()
            if task.target_ids:
                domain.append(('enrollment_id', 'in', task.target_ids.ids))
            scores = self.env['mk.edu.grade'].search(domain).mapped('final_score') if task.id else []
            task.grade_count = len(scores)
            task.grade_min = min(scores, default=0)
            task.grade_max = max(scores, default=0)
            task.grade_span = task.grade_max - task.grade_min
            task.grade_mean = sum(scores) / len(scores) if scores else 0
            task.grade_median = median(scores) if scores else 0
            task.grade_variance = variance(scores) if len(scores) > 1 else 0
            task.grade_deviation = task.grade_variance ** 0.5
            thresholds = [97, 93, 90, 87, 83, 80, 77, 73, 70, 67, 63, 44, 0]
            bins = dict.fromkeys(thresholds, 0)
            for score in scores:
                ratio = round(100 * score / task.maximum, 8)
                for key in thresholds:
                    if ratio >= key:
                        bins[key] += 1
                        break
            lines = []
            upper = 100
            for key, count in bins.items():
                label = '٩٧٪ فأعلى' if key == 97 else f'{key}٪ إلى أقل من {upper}٪'
                lines.append(f'{label}   ·   {count}')
                upper = key
            task.grade_distribution = '\n'.join(lines)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            state = vals.get('delivery_state', self.env.context.get('default_delivery_state', 'open'))
            if state == 'closed' or (state == 'draft' and vals.get('kind', 'homework') != 'homework'):
                raise ValidationError(self.env._('راجع حالة التكليف عند الإنشاء.'))
        return super().create([dict(v, closed_at=False, closed_by=False) for v in vals_list])

    def write(self, vals):
        if {'delivery_state', 'closed_by', 'closed_at'} & vals.keys():
            raise ValidationError(self.env._('استخدم إجراءات النشر والإغلاق.'))
        if {'override_note', 'target_ids', 'extra_tries', 'grace_days'} & vals.keys() and any(
                t.delivery_state == 'closed' for t in self):
            raise ValidationError(self.env._('تم إغلاق الاستلام.'))
        return super().write(vals)

    def _stage(self, stage):
        self.ensure_one()
        self.check_access('write')
        self.lock_for_update()
        if self.kind != 'homework' or self.delivery_state != stage:
            raise ValidationError(self.env._('حالة الواجب لا تسمح بهذا الإجراء.'))

    def action_publish_homework(self):
        self._stage('draft')
        if self.outcome_ids and abs(sum(self.outcome_ids.mapped('weight')) - 100) > 0.001:
            raise ValidationError(self.env._('يجب أن يساوي مجموع أوزان النواتج ١٠٠٪.'))
        super().write({'delivery_state': 'open'})

    def action_close_homework(self):
        self._stage('open')
        if self._deadline() >= fields.Date.today() and self._remaining():
            if not self.env.user.has_group('mk_edu.group_manager') or not (self.override_note or '').strip():
                raise ValidationError(self.env._('ما زالت المهلة متاحة لطلاب لم يسلّموا. يلزم مبرر من الإدارة للإغلاق المبكر.'))
        super().write(dict(delivery_state='closed', closed_by=self.env.uid, closed_at=fields.Datetime.now()))

    def _available_to(self, enrollment):
        return self.delivery_state != 'draft' and super()._available_to(enrollment)

    def _allows_submission(self):
        return self.delivery_state == 'open'


class LearningOutcome(models.Model):
    _name = 'mk.edu.learning.outcome'
    _inherit = 'mk.edu.record'
    _description = 'وزن ناتج التعلم'
    _fixed_fields = {'task_id', 'company_id'}

    task_id = fields.Many2one('mk.edu.task', 'التقييم', required=True, check_company=True, ondelete='cascade')
    name = fields.Char('ناتج التعلم', required=True)
    weight = fields.Float('الوزن ٪', required=True)
    _positive = models.Constraint('CHECK(weight > 0 AND weight <= 100)', 'حدد وزنًا أكبر من صفر وفي حدود ١٠٠٪.')
    _unique = models.Constraint('UNIQUE(task_id, name)', 'هذا الناتج مكرر.')

    @api.ondelete(at_uninstall=False)
    def _prevent_closed_delete(self):
        if any(t.delivery_state == 'closed' for t in self.task_id):
            raise ValidationError(self.env._('لا يمكن حذف ناتج بعد الإغلاق.'))

    @api.constrains('task_id', 'weight', 'name')
    def _check_weights(self):
        for task in self.task_id:
            task.check_access('write')
            if task.delivery_state == 'closed' or sum(task.outcome_ids.mapped('weight')) > 100.001:
                raise ValidationError(self.env._('التقييم مغلق أو مجموع الأوزان أكبر من ١٠٠٪.'))


class Skill(models.Model):
    _inherit = 'mk.edu.skill'

    source = fields.Selection([('school', 'تقييم المدرسة'), ('self', 'تقييم ذاتي')], required=True,
                              default='school', string='المصدر')
    level = fields.Char('المستوى', compute='_level')

    @api.depends('progress')
    def _level(self):
        for row in self:
            row.level = ('لم يبدأ', 'مبتدئ', 'متوسط', 'متقدم', 'متقن')[min(4, (row.progress + 24) // 25)]


class Student(models.Model):
    _inherit = 'mk.edu.student'

    achievement_ids = fields.Many2many('mk.edu.care', compute='_achievements', string='الإنجازات',
                                       groups='mk_edu.group_manager')

    def _achievements(self):
        for student in self:
            student.achievement_ids = self.env['mk.edu.care'].search([
                ('company_id', '=', student.company_id.id), ('kind', '=', 'achievement'),
                ('enrollment_id.student_id', '=', student.id)], order='date desc') if student.id else False

class FormTemplate(models.Model):
    _name = 'mk.edu.intake.template'
    _inherit = 'mk.edu.record'
    _description = 'قالب تقديم إلكتروني'

    name = fields.Char('اسم القالب', required=True)
    intro = fields.Text('إرشادات للأسرة')
    ask_student = fields.Boolean('اسم الطالب', default=True)
    ask_email = fields.Boolean('البريد الإلكتروني')
    ask_birth = fields.Boolean('تاريخ الميلاد')
    ask_city = fields.Boolean('المدينة')
    question = fields.Char('سؤال إضافي')
    submit_label = fields.Char('نص الزر', default='إرسال الطلب', required=True)

    item_ids = fields.One2many('mk.edu.intake.item', 'template_id', string='حقول إضافية')

    def _public_fields(self):
        self.ensure_one()
        return [dict(key=key, label=label, kind=kind) for key, label, kind, active in [
            ('student_name', 'اسم الطالب', 'text', self.ask_student),
            ('contact_email', 'البريد الإلكتروني', 'email', self.ask_email),
            ('birth', 'تاريخ الميلاد', 'date', self.ask_birth),
            ('city', 'المدينة', 'text', self.ask_city),
            ('extra_answer', self.question, 'text', self.question),
        ] if active] + [dict(key=f'custom_{item.id}', label=item.name, kind=item.kind,
                            choices=item._choices(), mandatory=item.mandatory) for item in self.item_ids]

    def _validated(self, values):
        result = {}
        custom = []
        for spec in self._public_fields():
            key = spec['key']
            value = values.get(key, '')
            if not spec.get('mandatory', True) and isinstance(value, str) and not value.strip():
                continue
            if not isinstance(value, str) or not value.strip() or len(value) > 160:
                raise ValidationError(self.env._('أكمل حقول القالب المطلوبة.'))
            value = value.strip()
            if spec['kind'] == 'select' and value not in spec['choices']:
                raise ValidationError(self.env._('اختيار غير صالح.'))
            if spec['kind'] == 'date' and key != 'birth':
                try:
                    value = date.fromisoformat(value).isoformat()
                except ValueError:
                    raise ValidationError(self.env._('أدخل تاريخًا صحيحًا.')) from None
            if spec['kind'] == 'email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value):
                raise ValidationError(self.env._('البريد غير صالح.'))
            if key == 'birth':
                try:
                    value = date.fromisoformat(value)
                except ValueError:
                    raise ValidationError(self.env._('التاريخ غير صالح.')) from None
                if value >= fields.Date.today():
                    raise ValidationError(self.env._('راجع تاريخ الميلاد.'))
            if key.startswith('custom_'):
                custom.append('%s — %s' % (spec['label'], ' '.join(value.split())))
            else:
                result[key] = value
        if custom:
            result['custom_answers'] = '\n'.join(custom)
        if self.question:
            result['extra_question'] = self.question
        return result


class Intake(models.Model):
    _inherit = 'mk.edu.section'

    web_template_id = fields.Many2one('mk.edu.intake.template', 'قالب التقديم', check_company=True)
    minimum_students = fields.Integer('الحد الأدنى لبدء الشعبة')
    _target = models.Constraint('CHECK(minimum_students >= 0 AND minimum_students <= capacity)',
                                'راجع الحد الأدنى وسعة الشعبة.')


class IntakeAnswers(models.Model):
    _inherit = 'mk.edu.inquiry'

    student_name = fields.Char('اسم الطالب', readonly=True)
    contact_email = fields.Char('البريد', readonly=True)
    birth = fields.Date('ميلاد الطالب', readonly=True)
    city = fields.Char('المدينة', readonly=True)
    extra_question = fields.Char('السؤال', readonly=True)
    custom_answers = fields.Text('إجابات الحقول المخصصة', readonly=True)
    extra_answer = fields.Char('الإجابة', readonly=True)

    def action_start_admission(self):
        action = super().action_start_admission()
        if self.student_name:
            action['context']['default_name'] = self.student_name
        if self.birth:
            action['context']['default_birth_date'] = self.birth
        return action


class Route(models.Model):
    _name = 'mk.edu.bus.route'
    _inherit = 'mk.edu.record'
    _description = 'سجل خط نقل'

    name = fields.Char('خط السير', required=True)
    vehicle_id = fields.Many2one('fleet.vehicle', 'الحافلة', required=True, check_company=True)
    start = fields.Date('من', required=True)
    end = fields.Date('إلى', required=True)
    cost = fields.Monetary('تكلفة الاشتراك', required=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    payment_term_id = fields.Many2one('account.payment.term', 'خطة الأقساط', check_company=True)
    product_id = fields.Many2one('product.product', 'الخدمة', check_company=True, domain=[('type', '=', 'service')])
    agreement_ids = fields.One2many('mk.edu.agreement', 'route_id', string='طلبات الاشتراك')
    # Expose only capacity of the assigned company-checked vehicle to school managers.
    seats = fields.Integer(related='vehicle_id.seats', string='سعة المركبة', readonly=True,
                           groups='mk_edu.group_manager', compute_sudo=True)
    confirmed = fields.Integer('مؤكد', compute='_capacity')
    remaining = fields.Integer('شاغر', compute='_capacity')
    _valid = models.Constraint('CHECK(cost >= 0 AND "end" >= start)', 'راجع الفترة والتكلفة.')

    @api.depends('agreement_ids.state', 'staff_ids.state', 'vehicle_id.seats', 'start', 'end')
    def _capacity(self):
        for route in self:
            route.confirmed = sum(len(rows.filtered(lambda a: a.state == 'done')) for rows in (route.agreement_ids, route.staff_ids))
            route.remaining = max(0, route.seats - route._peak())

    def _peak(self):
        if not self.start or not self.end or not self.vehicle_id:
            return 0
        bookings = self.env['mk.edu.agreement'].search([
            ('company_id', '=', self.company_id.id), ('vehicle_id', '=', self.vehicle_id.id),
            ('state', '=', 'done'), ('start', '<=', self.end), ('end', '>=', self.start)])
        changes = []
        for booking in bookings:
            changes += [(booking.start, -1), (booking.end, 1)]
        staff = self.env['mk.edu.staff.ride'].search([
            ('company_id', '=', self.company_id.id), ('route_id.vehicle_id', '=', self.vehicle_id.id),
            ('state', '=', 'done'), ('route_id.start', '<=', self.end), ('route_id.end', '>=', self.start)])
        for booking in staff:
            changes += [(booking.route_id.start, -1), (booking.route_id.end, 1)]
        peak = active = 0
        for _, delta in sorted(changes):
            active -= delta
            peak = max(active, peak)
        return peak

    def write(self, vals):
        if set(vals) - {'agreement_ids', 'staff_ids'} and (self.agreement_ids or self.staff_ids):
            raise ValidationError(self.env._('ابدأ خطًا جديدًا لتغيير شروط خط عليه طلبات.'))
        return super().write(vals)

    def action_apply(self):
        self.ensure_one()
        self.check_access('write')
        return dict(type='ir.actions.act_window', name='طلب اشتراك', res_model='mk.edu.agreement',
                    views=[(False, 'form')], context={'default_route_id': self.id, **{
                        'default_' + k: v for k, v in self._terms().items()}})

    def _terms(self):
        return dict(name=self.name, vehicle_id=self.vehicle_id.id, company_id=self.company_id.id,
                    start=self.start, end=self.end, amount=self.cost, product_id=self.product_id.id,
                    payment_term_id=self.payment_term_id.id)


class Agreement(models.Model):
    _inherit = 'mk.edu.agreement'

    route_id = fields.Many2one('mk.edu.bus.route', 'سجل الخط', check_company=True, ondelete='restrict')
    pickup_point = fields.Char('محطة الركوب')

    @api.onchange('route_id')
    def _set_terms(self):
        if self.route_id:
            self.update(self.route_id._terms())

    @api.model_create_multi
    def create(self, vals_list):
        data = []
        for vals in vals_list:
            route_id = vals.get('route_id', self.env.context.get('default_route_id'))
            route = self.env['mk.edu.bus.route'].browse(route_id)
            if route:
                route.check_access('read')
                vals = dict(vals, **route._terms())
            data.append(vals)
        return super().create(data)

    def write(self, vals):
        if 'route_id' in vals or (self.route_id and
                {'name', 'vehicle_id', 'start', 'end', 'amount', 'product_id', 'payment_term_id'} & vals.keys()):
            raise ValidationError(self.env._('شروط الطلب مرتبطة بسجل الخط.'))
        return super().write(vals)

    def action_accept(self):
        self._require('draft')
        route = self.route_id
        if route:
            route._reserve_vehicle()
            if not (self.pickup_point or '').strip() or not route.seats:
                raise ValidationError(self.env._('حدّد محطة الركوب وعدد مقاعد الحافلة أولًا.'))
        return super().action_accept()

class LearnerSkills(models.Model):
    _inherit = 'mk.edu.delegation'

    @api.model
    def _my_student(self, enrollment):
        reg = self._my_records(learner=True).filtered(lambda e: e.id == enrollment and e.state == 'active')
        if not reg:
            raise AccessError(self.env._('لا يوجد تفويض طالب نشط.'))
        return reg.student_id

    @api.model
    def _assess(self, enrollment, name, progress):
        student = self._my_student(enrollment)
        name = ' '.join(name.split())
        if not 1 <= len(name) <= 72 or progress not in (0, 25, 50, 75, 100):
            raise ValidationError(self.env._('اختر مستوى صالحًا واسمًا للمهارة.'))
        student.lock_for_update()
        skills = student.env['mk.edu.skill']
        existing = skills.search([('student_id', '=', student.id), ('company_id', '=', student.company_id.id),
                                  ('source', '=', 'self'), ('name', '=', name)], limit=1)
        if existing:
            existing.write({'progress': progress})
        else:
            skills.create(dict(student_id=student.id, company_id=student.company_id.id,
                               source='self', name=name, progress=progress))

    @api.model
    def _portal_data(self, role=None, enrollment=None):
        cards = super()._portal_data(role, enrollment)
        if role == 'student':
            for card in cards:
                reg = self._my_records(learner=True).filtered(lambda e: e.id == card['id'] and e.state == 'active')
                if reg:
                    skills = reg.env['mk.edu.skill'].search([('student_id', '=', reg.student_id.id),
                                                             ('company_id', '=', reg.company_id.id)])
                    card['my_skills'] = [(s.name, s.level, s.progress, s.source) for s in skills]
        return cards


class SkillPortal(http.Controller):
    @http.route('/my/student/skill/<int:enrollment>', type='http', auth='user', website=True,
                csrf=True, methods=['POST'])
    def assess(self, enrollment, skill='', progress='', **params):
        if progress not in ('0', '25', '50', '75', '100'):
            raise request.not_found()
        try:
            request.env['mk.edu.delegation']._assess(enrollment, skill, int(progress))
        except (ValidationError, AccessError):
            raise request.not_found()
        return request.redirect('/my/student?enrollment=%s#my-skills' % enrollment)


class Scan(models.Model):
    _inherit = 'mk.edu.scan'

    correct_count = fields.Integer('صحيح', compute='_breakdown')
    wrong_count = fields.Integer('خطأ', compute='_breakdown')
    blank_count = fields.Integer('متروك', compute='_breakdown')
    unclear_count = fields.Integer('ملتبس', compute='_breakdown')
    issues = fields.Char('أرقام تحتاج مراجعة', compute='_breakdown')

    @api.depends('corrected', 'detected', 'sheet_id.answer_key')
    def _breakdown(self):
        for scan in self:
            answers = ''.join((scan.corrected or scan.detected or '').upper().split())
            key = ''.join((scan.sheet_id.answer_key or '').upper().split())
            scan.correct_count = sum(a == k for a, k in zip(answers, key))
            scan.blank_count = answers.count('-')
            scan.unclear_count = answers.count('?')
            scan.wrong_count = len(answers) - scan.correct_count - scan.blank_count - scan.unclear_count
            scan.issues = '، '.join(str(i) for i, a in enumerate(answers, 1) if a in '?-')


class Exams(models.Model):
    _inherit = 'mk.edu.task'

    exam_code = fields.Char('رمز الامتحان', copy=False)
    pass_score = fields.Float('درجة النجاح')
    exam_start = fields.Datetime('بداية الامتحان')
    exam_end = fields.Datetime('نهاية الامتحان')
    _unique_exam = models.Constraint('UNIQUE(company_id, exam_code)', 'رمز الامتحان مسجل بالفعل.')

    @api.constrains('kind', 'section_id', 'exam_start', 'exam_end', 'venue_id', 'reviewer_id', 'pass_score', 'maximum', 'due')
    def _time_window(self):
        for task in self:
            if task.kind != 'exam':
                continue
            if not 0 <= task.pass_score <= task.maximum:
                raise ValidationError(self.env._('حد النجاح خارج نطاق الدرجات.'))
            if not task.exam_start and not task.exam_end:
                continue
            if not task.exam_start or not task.exam_end or task.exam_start >= task.exam_end:
                raise ValidationError(self.env._('راجع بداية الامتحان ونهايته.'))
            if fields.Datetime.context_timestamp(task, task.exam_start).date() != task.due:
                raise ValidationError(self.env._('يجب أن يبدأ الامتحان في يوم التقييم.'))
            if task.venue_id and (task.venue_id.kind != 'class' or task.venue_id.capacity < task.section_id.capacity
                                  or (task.section_id.campus_id and task.venue_id.campus_id != task.section_id.campus_id)):
                raise ValidationError(self.env._('راجع فرع القاعة وسعتها.'))
            options = [('section_id', '=', task.section_id.id)]
            if task.venue_id:
                options.append(('venue_id', '=', task.venue_id.id))
            if task.reviewer_id:
                options.append(('reviewer_id', '=', task.reviewer_id.id))
            # Detect conflicts in other classes without exposing their schedules to the teacher.
            if self.sudo().search_count([
                ('company_id', '=', task.company_id.id), ('kind', '=', 'exam'), ('id', '!=', task.id),
                ('exam_start', '<', task.exam_end), ('exam_end', '>', task.exam_start),
            ] + ['|'] * (len(options) - 1) + options, limit=1):
                raise ValidationError(self.env._('يتعارض الموعد مع امتحان آخر للشعبة أو القاعة أو المراجع.'))


class ExamSession(models.Model):
    _inherit = 'mk.edu.exam.session'

    code = fields.Char('رمز الجلسة', copy=False)
    category = fields.Selection([('mid', 'نصف العام'), ('final', 'نهائي'), ('resit', 'إعادة'),
                                 ('periodic', 'دوري')], string='نوع الامتحانات')
    _session_code = models.Constraint('UNIQUE(company_id, code)', 'رمز الجلسة مستخدم.')

    def action_exams(self):
        self.ensure_one()
        self.check_access('read')
        return dict(type='ir.actions.act_window', name=self.name, res_model='mk.edu.task',
                    domain=[('exam_session_id', '=', self.id), ('company_id', '=', self.company_id.id)],
                    views=[(False, 'list'), (False, 'form')],
                    context=dict(default_section_id=self.section_id.id, default_exam_session_id=self.id,
                                 default_kind='exam', default_due=self.start, default_company_id=self.company_id.id))


class Project(models.Model):
    _inherit = 'mk.edu.project'

    area = fields.Char('مجال البحث')
    department = fields.Char('القسم العلمي')
    registered = fields.Date('تاريخ التسجيل')
    panel_ids = fields.One2many('mk.edu.panel', 'project_id', string='مسؤوليات اللجنة')

    @api.constrains('registered', 'due', 'committee_ids')
    def _verify_panel(self):
        for project in self:
            if project.registered and project.registered > project.due:
                raise ValidationError(self.env._('التسجيل يسبق موعد المناقشة.'))
            if project.panel_ids.member_id - project.committee_ids:
                raise ValidationError(self.env._('احذف مسؤولية العضو قبل إزالته من اللجنة.'))


class Panel(models.Model):
    _name = 'mk.edu.panel'
    _inherit = 'mk.edu.record'
    _description = 'مسؤولية عضو لجنة'
    _fixed_fields = {'project_id', 'company_id'}
    _rec_name = 'member_id'

    project_id = fields.Many2one('mk.edu.project', 'المشروع', check_company=True, required=True, ondelete='cascade')
    member_id = fields.Many2one('res.users', 'العضو', check_company=True, required=True)
    role = fields.Selection([('chair', 'رئيس'), ('supervisor', 'مشرف'), ('reader', 'مناقش'),
                             ('secretary', 'مقرر')], string='الدور', required=True)
    _member = models.Constraint('UNIQUE(project_id, member_id)', 'العضو مسجل باللجنة.')
    _chair = models.UniqueIndex("(project_id) WHERE role = 'chair'", 'يوجد رئيس للجنة.')

    @api.constrains('member_id', 'project_id')
    def _member_in_panel(self):
        for row in self:
            if row.member_id not in row.project_id.committee_ids:
                raise ValidationError(self.env._('اختر عضوًا من اللجنة المسجلة.'))


class LibraryDashboard(models.AbstractModel):
    _inherit = 'mk.edu.dashboard'

    @api.model
    def media_overview(self):
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('يلزم تصريح إدارة المدرسة.'))
        today = fields.Date.context_today(self)
        base = [('company_id', '=', self.env.company.id)]
        books = self.env['mk.edu.book']
        loans = self.env['mk.edu.loan']
        cards = []
        for media, name in list(books._fields['media'].selection) + [(False, 'غير مصنف')]:
            copies = base + [('media', '=', media)]
            active = base + [('book_id.media', '=', media), ('state', '=', 'draft')]
            counts = []
            for label, model, domain in [
                ('المتاح', books, copies + [('id', 'not in', loans.search(active).book_id.ids)]),
                ('المعار', loans, active),
                ('متأخر', loans, active + [('due', '<', today)]),
                ('مستحق اليوم', loans, active + [('due', '=', today)]),
                ('مستحق هذا الشهر', loans, active + [('due', '>=', fields.Date.start_of(today, 'month')),
                                                      ('due', '<=', fields.Date.end_of(today, 'month'))]),
            ]:
                counts.append(dict(name=label, count=model.search_count(domain), model=model._name, domain=domain))
            if media or counts[0]['count'] or counts[1]['count']:
                cards.append(dict(name=name, media=media, counts=counts))
        return dict(cards=cards)


class FamilyProfile(models.Model):
    _inherit = 'mk.edu.delegation'

    kinship = fields.Selection([('father', 'الأب'), ('mother', 'الأم'), ('relative', 'قريب'),
                                ('custodian', 'وصي'), ('other', 'أخرى')], string='صلة القرابة')
    family_links = fields.Many2many('mk.edu.delegation', 'mk_edu_family_preview_rel', 'source_id', 'child_id',
                                    compute='_family_preview', string='تفويضات الأبناء السارية')

    @api.depends_context('uid', 'company')
    @api.depends('partner_id', 'company_id', 'role', 'expires', 'active')
    def _family_preview(self):
        for link in self:
            link.family_links = link._live_guardians() if link.partner_id and link.role == 'guardian' else False


class TeachingLoad(models.Model):
    _inherit = 'mk.edu.teacher'

    assigned_hours = fields.Float('إجمالي ساعات المواد', compute='_hours_sum')
    load_currency_id = fields.Many2one(related='company_id.currency_id')
    assigned_cost = fields.Monetary('إجمالي تكلفة المواد', compute='_cost_sum',
                                    currency_field='load_currency_id', groups='mk_edu.group_manager')

    @api.depends('subjects.hours')
    def _hours_sum(self):
        for teacher in self:
            teacher.assigned_hours = sum(teacher.subjects.mapped('hours'))

    @api.depends('subjects.amount')
    def _cost_sum(self):
        for teacher in self:
            teacher.assigned_cost = sum(teacher.subjects.mapped('amount'))

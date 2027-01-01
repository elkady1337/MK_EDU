from odoo import api, fields, models
from odoo.exceptions import AccessError


ROLES = {
    'school': ('mk_edu.group_teacher',),
    'manager': ('mk_edu.group_manager',),
    'finance': ('mk_edu.group_manager', 'account.group_account_invoice'),
    'hr': ('mk_edu.group_manager', 'hr.group_hr_user'),
    'clinic': ('mk_edu_school.group_clinic',),
}


class Navigation(models.AbstractModel):
    _name = 'mk.edu.navigation'
    _description = 'روابط السجلات المدرسية'
    _school_links = {}

    def _school_target(self, key):
        self.ensure_one()
        spec = self._school_links.get(key)
        if not spec:
            raise AccessError(self.env._('الرابط غير متاح.'))
        title, model, role, mode, domain, defaults = spec
        if not all(self.env.user.has_group(group) for group in ROLES[role]):
            raise AccessError(self.env._('هذا الرابط خارج صلاحياتك.'))
        target = self.env[model].with_context(active_test=True)
        target.check_access('read')
        criteria = domain(self)
        if 'company_id' in target._fields:
            company = self.company_id if 'company_id' in self._fields else self.env.company
            criteria = [('company_id', '=', (company or self.env.company).id)] + criteria
        return target, criteria

    @api.depends_context('uid', 'company')
    def _compute_school_counts(self):
        for record in self:
            for key in self._school_links:
                count = -1
                if record.id:
                    try:
                        model, domain = record._school_target(key)
                        count = model.search_count(domain)
                    except AccessError:
                        # Keep inaccessible counters out of the form, including their totals.
                        pass
                record['edu_%s_count' % key] = count

    def action_school_link(self):
        self.ensure_one()
        self.check_access('read')
        key = self.env.context.get('school_link')
        if not isinstance(key, str) or not self.exists():
            raise AccessError(self.env._('الرابط غير متاح.'))
        target, domain = self._school_target(key)
        title, _, _, mode, _, defaults = self._school_links[key]
        modes = {'calendar': ['calendar', 'list', 'form'], 'pivot': ['pivot', 'graph', 'list', 'form']}
        context = {'create': False, 'active_test': True}
        if defaults and target.has_access('create'):
            context = {'create': True, 'active_test': True, **defaults(self)}
            if 'company_id' in self._fields and self.company_id:
                context['default_company_id'] = self.company_id.id
        return {
            'type': 'ir.actions.act_window', 'name': title, 'res_model': target._name,
            'views': [(False, v) for v in modes.get(mode, ['list', 'form'])],
            'domain': domain, 'context': context,
        }


class StudentLinks(models.Model):
    _name = 'mk.edu.student'
    _inherit = ['mk.edu.student', 'mk.edu.navigation']
    _school_links = {
        'enrolled': ('القيود', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('student_id', '=', r.id)], None),
        'presence': ('الحضور', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'work': ('التسليمات', 'mk.edu.submission', 'school', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'marks': ('الدرجات', 'mk.edu.grade', 'school', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'admissions': ('القبول', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'family': ('الأسرة والتفويضات', 'mk.edu.delegation', 'manager', 'list',
            lambda r: [('student_id', '=', r.id)], lambda r: {'default_student_id': r.id}),
        'bills': ('الفواتير', 'account.move', 'finance', 'list',
            lambda r: [('id','in',r.enrollment_ids.invoice_id.ids)], None),
        'terms': ('الأقساط', 'account.move.line', 'finance', 'list',
            lambda r: [('move_id','in',r.enrollment_ids.invoice_id.ids),('display_type','=','payment_term')], None),
        'skills': ('المهارات', 'mk.edu.skill', 'manager', 'list',
            lambda r: [('student_id', '=', r.id)], lambda r: {'default_student_id': r.id}),
        'achievements': ('الإنجازات', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id), ('kind', '=', 'achievement')], None),
        'activities': ('الأنشطة', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id), ('kind', '=', 'activity')], None),
        'discipline': ('السلوك', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id), ('kind', '=', 'conduct')], None),
        'books': ('الإعارات', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'library': ('المكتبة الرقمية', 'mk.edu.resource', 'school', 'list',
            lambda r: [('section_id','in',r.enrollment_ids.section_id.ids),('published','=',True)], None),
        'placements': ('فرص التدريب', 'mk.edu.placement', 'manager', 'list',
            lambda r: [('student_ids', '=', r.id)], None),
        'applications': ('طلبات التدريب', 'mk.edu.placement.application', 'manager', 'list',
            lambda r: [('student_id', '=', r.id)], lambda r: {'default_student_id': r.id}),
        'projects': ('المشروعات', 'mk.edu.project', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'medical': ('العيادة', 'mk.edu.clinic', 'clinic', 'list',
            lambda r: [('student_id', '=', r.id)], None),
        'papers': ('المستندات', 'mk.edu.document', 'manager', 'list',
            lambda r: [('student_id', '=', r.id)], lambda r: {'default_student_id': r.id}),
        'rides': ('النقل', 'mk.edu.passenger', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'stay': ('السكن', 'mk.edu.stay', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'meals': ('الوجبات', 'mk.edu.meal', 'manager', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'period_roll': ('حضور الحصص', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
        'bus_bills': ('فواتير النقل', 'account.move', 'finance', 'list',
            lambda r: [('id', 'in', r.env['mk.edu.agreement'].search([('enrollment_id.student_id', '=', r.id)])._all_bus_moves().ids)], None),
        'inquiries': ('استفسارات القبول', 'mk.edu.inquiry', 'manager', 'list',
            lambda r: [('id', 'in', r.env['mk.edu.admission'].search([('company_id', '=', r.company_id.id), ('enrollment_id.student_id', '=', r.id)]).inquiry_id.ids)], None),
        'exam_attendance': ('حضور الامتحانات', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('enrollment_id.student_id', '=', r.id)], None),
    }

    edu_exam_attendance_count = fields.Integer('عدد · حضور الامتحانات', compute='_compute_school_counts', compute_sudo=False)

    edu_inquiries_count = fields.Integer('عدد · استفسارات القبول', compute='_compute_school_counts', compute_sudo=False)

    edu_bus_bills_count = fields.Integer('عدد · فواتير النقل', compute='_compute_school_counts', compute_sudo=False)
    edu_period_roll_count = fields.Integer('عدد · حضور الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_enrolled_count = fields.Integer('عدد · القيود', compute='_compute_school_counts', compute_sudo=False)
    edu_presence_count = fields.Integer('عدد · الحضور', compute='_compute_school_counts', compute_sudo=False)
    edu_work_count = fields.Integer('عدد · التسليمات', compute='_compute_school_counts', compute_sudo=False)
    edu_marks_count = fields.Integer('عدد · الدرجات', compute='_compute_school_counts', compute_sudo=False)
    edu_admissions_count = fields.Integer('عدد · القبول', compute='_compute_school_counts', compute_sudo=False)
    edu_family_count = fields.Integer('عدد · الأسرة والتفويضات', compute='_compute_school_counts', compute_sudo=False)
    edu_bills_count = fields.Integer('عدد · الفواتير', compute='_compute_school_counts', compute_sudo=False)
    edu_terms_count = fields.Integer('عدد · الأقساط', compute='_compute_school_counts', compute_sudo=False)
    edu_skills_count = fields.Integer('عدد · المهارات', compute='_compute_school_counts', compute_sudo=False)
    edu_achievements_count = fields.Integer('عدد · الإنجازات', compute='_compute_school_counts', compute_sudo=False)
    edu_activities_count = fields.Integer('عدد · الأنشطة', compute='_compute_school_counts', compute_sudo=False)
    edu_discipline_count = fields.Integer('عدد · السلوك', compute='_compute_school_counts', compute_sudo=False)
    edu_books_count = fields.Integer('عدد · الإعارات', compute='_compute_school_counts', compute_sudo=False)
    edu_library_count = fields.Integer('عدد · المكتبة الرقمية', compute='_compute_school_counts', compute_sudo=False)
    edu_placements_count = fields.Integer('عدد · فرص التدريب', compute='_compute_school_counts', compute_sudo=False)
    edu_applications_count = fields.Integer('عدد · طلبات التدريب', compute='_compute_school_counts', compute_sudo=False)
    edu_projects_count = fields.Integer('عدد · المشروعات', compute='_compute_school_counts', compute_sudo=False)
    edu_medical_count = fields.Integer('عدد · العيادة', compute='_compute_school_counts', compute_sudo=False)
    edu_papers_count = fields.Integer('عدد · المستندات', compute='_compute_school_counts', compute_sudo=False)
    edu_rides_count = fields.Integer('عدد · النقل', compute='_compute_school_counts', compute_sudo=False)
    edu_stay_count = fields.Integer('عدد · السكن', compute='_compute_school_counts', compute_sudo=False)
    edu_meals_count = fields.Integer('عدد · الوجبات', compute='_compute_school_counts', compute_sudo=False)


class TeacherLinks(models.Model):
    _name = 'mk.edu.teacher'
    _inherit = ['mk.edu.teacher', 'mk.edu.navigation']
    _school_links = {
        'sections': ('الشعب', 'mk.edu.section', 'school', 'list',
            lambda r: [('teacher_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'subjects': ('المواد', 'mk.edu.subject.cost', 'school', 'list',
            lambda r: [('teacher_id', '=', r.id)], lambda r: {'default_teacher_id': r.id}),
        'tasks': ('التكليفات', 'mk.edu.task', 'school', 'list',
            lambda r: [('section_id.teacher_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'week': ('جدول الحصص', 'mk.edu.lesson', 'school', 'calendar',
            lambda r: [('teacher_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'students': ('الطلاب', 'mk.edu.student', 'school', 'list',
            lambda r: [('id','in',r._teaching_sections().enrollment_ids.student_id.ids)], None),
        'lessons': ('سجل الحصص', 'mk.edu.lesson', 'school', 'list',
            lambda r: [('teacher_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'pending': ('بانتظار التصحيح', 'mk.edu.submission', 'school', 'list',
            lambda r: [('task_id.section_id.teacher_id', '=', r.user_id.id), ('state', '=', 'draft')] if r.user_id else [('id', '=', 0)], None),
        'courses': ('المقررات', 'slide.channel', 'school', 'list',
            lambda r: [('id','in',r._teaching_lessons().course_id.ids)], None),
        'library': ('المصادر', 'mk.edu.resource', 'school', 'list',
            lambda r: [('section_id.teacher_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'projects': ('الإشراف', 'mk.edu.project', 'manager', 'list',
            lambda r: [('supervisor_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'hr': ('الموظف', 'hr.employee', 'hr', 'list',
            lambda r: [('user_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'meetings': ('اجتماعات الشعب', 'calendar.event', 'manager', 'list',
            lambda r: [('school_section_id', 'in', r._teaching_sections().ids)], None),
        'period_roll': ('حضور الحصص', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('lesson_id.teacher_id', '=', r.user_id.id)], None),
        'monthly': ('كشوف الشهور', 'mk.edu.roll.month', 'school', 'list',
            lambda r: [('section_id.teacher_id', '=', r.user_id.id)], None),
        'faculty_loans': ('إعارات المدرس', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('faculty_id', '=', r.id)], lambda r: {'default_faculty_id': r.id}),
        'faculty_health': ('عيادة المدرس', 'mk.edu.faculty.visit', 'clinic', 'list',
            lambda r: [('user_id', '=', r.user_id.id)], lambda r: {'default_user_id': r.user_id.id}),
        'live': ('الاجتماعات المرئية', 'mk.edu.live', 'school', 'list',
            lambda r: [('lesson_id.teacher_id', '=', r.user_id.id)], None),
    }

    edu_live_count = fields.Integer('عدد · الاجتماعات المرئية', compute='_compute_school_counts', compute_sudo=False)

    edu_faculty_health_count = fields.Integer('عدد · عيادة المدرس', compute='_compute_school_counts', compute_sudo=False)

    edu_faculty_loans_count = fields.Integer('عدد · إعارات المدرس', compute='_compute_school_counts', compute_sudo=False)

    edu_monthly_count = fields.Integer('عدد · كشوف الشهور', compute='_compute_school_counts', compute_sudo=False)

    edu_period_roll_count = fields.Integer('عدد · حضور الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_meetings_count = fields.Integer('عدد · اجتماعات الشعب', compute='_compute_school_counts', compute_sudo=False)
    edu_sections_count = fields.Integer('عدد · الشعب', compute='_compute_school_counts', compute_sudo=False)
    edu_subjects_count = fields.Integer('عدد · المواد', compute='_compute_school_counts', compute_sudo=False)
    edu_tasks_count = fields.Integer('عدد · التكليفات', compute='_compute_school_counts', compute_sudo=False)
    edu_week_count = fields.Integer('عدد · جدول الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_students_count = fields.Integer('عدد · الطلاب', compute='_compute_school_counts', compute_sudo=False)
    edu_lessons_count = fields.Integer('عدد · سجل الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_pending_count = fields.Integer('عدد · بانتظار التصحيح', compute='_compute_school_counts', compute_sudo=False)
    edu_courses_count = fields.Integer('عدد · المقررات', compute='_compute_school_counts', compute_sudo=False)
    edu_library_count = fields.Integer('عدد · المصادر', compute='_compute_school_counts', compute_sudo=False)
    edu_projects_count = fields.Integer('عدد · الإشراف', compute='_compute_school_counts', compute_sudo=False)
    edu_hr_count = fields.Integer('عدد · الموظف', compute='_compute_school_counts', compute_sudo=False)

    def _teaching_sections(self):
        return self.env['mk.edu.section'].search([
            ('teacher_id', '=', self.user_id.id), ('company_id', '=', self.company_id.id)])

    def _teaching_lessons(self):
        return self.env['mk.edu.lesson'].search([
            ('teacher_id', '=', self.user_id.id), ('company_id', '=', self.company_id.id)])


class DelegationLinks(models.Model):
    _name = 'mk.edu.delegation'
    _inherit = ['mk.edu.delegation', 'mk.edu.navigation']
    _school_links = {
        'children': ('الأبناء المفوضون', 'mk.edu.student', 'school', 'list',
            lambda r: [('id','in',r._family_students().ids)], None),
        'access': ('التفويضات', 'mk.edu.delegation', 'manager', 'list',
            lambda r: [('partner_id', '=', r.partner_id.id)] if r.partner_id else [('id', '=', 0)], None),
        'active': ('القيود الحالية', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('student_id','in',r._family_students().ids),('state','=','active')], None),
        'requests': ('طلبات الأسرة', 'mk.edu.care', 'manager', 'list',
            lambda r: [('requester_id','=',r.partner_id.id),('enrollment_id.student_id','in',r._family_students().ids)], None),
        'fees': ('فواتير الأسرة', 'account.move', 'finance', 'list',
            lambda r: [('id','in',r._family_students().filtered(lambda s: s.guardian_id == r.partner_id).enrollment_ids.invoice_id.ids),('partner_id','=',r.partner_id.id)], None),
        'bus_bills': ('فواتير النقل', 'account.move', 'finance', 'list',
            lambda r: [('id', 'in', r.env['mk.edu.agreement'].search([
                ('enrollment_id.student_id', 'in', r._family_students().ids),
                ('enrollment_id.student_id.guardian_id', '=', r.partner_id.id),
                ('invoice_id.partner_id', '=', r.partner_id.id)])._all_bus_moves().ids), ('partner_id', '=', r.partner_id.id)], None),
    }

    edu_bus_bills_count = fields.Integer('عدد · فواتير النقل', compute='_compute_school_counts', compute_sudo=False)
    edu_children_count = fields.Integer('عدد · الأبناء المفوضون', compute='_compute_school_counts', compute_sudo=False)
    edu_access_count = fields.Integer('عدد · التفويضات', compute='_compute_school_counts', compute_sudo=False)
    edu_active_count = fields.Integer('عدد · القيود الحالية', compute='_compute_school_counts', compute_sudo=False)
    edu_requests_count = fields.Integer('عدد · طلبات الأسرة', compute='_compute_school_counts', compute_sudo=False)
    edu_fees_count = fields.Integer('عدد · فواتير الأسرة', compute='_compute_school_counts', compute_sudo=False)

    def _family_students(self):
        return self._live_guardians().student_id

    def _live_guardians(self):
        return self.search([('company_id', '=', self.company_id.id), ('partner_id', '=', self.partner_id.id),
                            ('active', '=', True), ('role', '=', 'guardian'),
                            ('expires', '>=', fields.Date.today())])


class AdmissionLinks(models.Model):
    _name = 'mk.edu.admission'
    _inherit = ['mk.edu.admission', 'mk.edu.navigation']
    _school_links = {
        'similar': ('طلبات مشابهة', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('id', '!=', r.id), '|', ('number', '=', r.number), '&',
                       ('name', '=', r.name), ('birth_date', '=', r.birth_date)], None),
        'files': ('المستندات', 'mk.edu.document', 'manager', 'list',
            lambda r: [('admission_id', '=', r.id)], lambda r: {'default_admission_id': r.id}),
        'seats': ('قيود الشعبة', 'mk.edu.enrollment', 'manager', 'list',
            lambda r: [('section_id', '=', r.section_id.id), ('state', '=', 'active')] if r.section_id else [('id', '=', 0)], None),
        'family': ('طلبات الأسرة', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('guardian_id', '=', r.guardian_id.id)] if r.guardian_id else [('id', '=', 0)], None),
        'enrolled': ('القيد الناتج', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
    }

    edu_similar_count = fields.Integer('عدد · طلبات مشابهة', compute='_compute_school_counts', compute_sudo=False)
    edu_files_count = fields.Integer('عدد · المستندات', compute='_compute_school_counts', compute_sudo=False)
    edu_seats_count = fields.Integer('عدد · قيود الشعبة', compute='_compute_school_counts', compute_sudo=False)
    edu_family_count = fields.Integer('عدد · طلبات الأسرة', compute='_compute_school_counts', compute_sudo=False)
    edu_enrolled_count = fields.Integer('عدد · القيد الناتج', compute='_compute_school_counts', compute_sudo=False)


class SectionLinks(models.Model):
    _name = 'mk.edu.section'
    _inherit = ['mk.edu.section', 'mk.edu.navigation']
    _school_links = {
        'active': ('القيود النشطة', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('section_id', '=', r.id), ('state', '=', 'active')], None),
        'teaching': ('المدرس', 'mk.edu.teacher', 'school', 'list',
            lambda r: [('user_id', '=', r.teacher_id.id)] if r.teacher_id else [('id', '=', 0)], None),
        'schedule': ('الجدول', 'mk.edu.lesson', 'school', 'calendar',
            lambda r: [('section_id', '=', r.id)], lambda r: {'default_section_id': r.id}),
        'tasks': ('التقييمات', 'mk.edu.task', 'school', 'list',
            lambda r: [('section_id', '=', r.id)], lambda r: {'default_section_id': r.id}),
        'entries': ('كل طلبات القبول', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id', '=', r.id)], None),
        'draft': ('التقديم', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id', '=', r.id), ('state', '=', 'draft')], None),
        'review': ('المراجعة', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id', '=', r.id), ('state', '=', 'review')], None),
        'waiting': ('الانتظار', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id', '=', r.id), ('state', '=', 'waiting')], None),
        'accepted': ('المقبولون', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id', '=', r.id), ('state', '=', 'done')], None),
        'refused': ('المرفوضون', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id', '=', r.id), ('state', '=', 'rejected')], None),
        'grades': ('تحليل الدرجات', 'mk.edu.grade', 'school', 'pivot',
            lambda r: [('enrollment_id.section_id', '=', r.id)], None),
        'absence': ('الغياب', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id.section_id', '=', r.id), ('status', '=', 'absent')], None),
        'graduates': ('الخريجون', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('section_id','=',r.id),('certificate','!=',False)], None),
        'notices': ('الإعلانات', 'mk.edu.notice', 'school', 'list',
            lambda r: [('section_id', '=', r.id)], lambda r: {'default_section_id': r.id}),
        'digital': ('المصادر', 'mk.edu.resource', 'school', 'list',
            lambda r: [('section_id', '=', r.id)], None),
        'events': ('الفعاليات', 'event.event', 'manager', 'list',
            lambda r: [('school_section_id', '=', r.id)], None),
        'calendar': ('الاجتماعات', 'calendar.event', 'manager', 'calendar',
            lambda r: [('school_section_id', '=', r.id)], None),
        'students': ('طلاب الشعبة', 'mk.edu.student', 'school', 'list',
            lambda r: [('id', 'in', r.enrollment_ids.filtered(lambda e: e.state == 'active').student_id.ids)], None),
        'period_roll': ('حضور الحصص', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('section_id', '=', r.id)], None),
        'monthly': ('كشوف الشهور', 'mk.edu.roll.month', 'school', 'list',
            lambda r: [('section_id', '=', r.id)], None),
        'live': ('الاجتماعات المرئية', 'mk.edu.live', 'school', 'list',
            lambda r: [('lesson_id.section_id', '=', r.id)], None),
        'exam_attendance': ('حضور الامتحانات', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('section_id', '=', r.id)], None),
    }

    edu_exam_attendance_count = fields.Integer('عدد · حضور الامتحانات', compute='_compute_school_counts', compute_sudo=False)

    edu_live_count = fields.Integer('عدد · الاجتماعات المرئية', compute='_compute_school_counts', compute_sudo=False)

    edu_monthly_count = fields.Integer('عدد · كشوف الشهور', compute='_compute_school_counts', compute_sudo=False)

    edu_period_roll_count = fields.Integer('عدد · حضور الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_students_count = fields.Integer('عدد · طلاب الشعبة', compute='_compute_school_counts', compute_sudo=False)
    edu_active_count = fields.Integer('عدد · القيود النشطة', compute='_compute_school_counts', compute_sudo=False)
    edu_teaching_count = fields.Integer('عدد · المدرس', compute='_compute_school_counts', compute_sudo=False)
    edu_schedule_count = fields.Integer('عدد · الجدول', compute='_compute_school_counts', compute_sudo=False)
    edu_tasks_count = fields.Integer('عدد · التقييمات', compute='_compute_school_counts', compute_sudo=False)
    edu_entries_count = fields.Integer('عدد · كل طلبات القبول', compute='_compute_school_counts', compute_sudo=False)
    edu_draft_count = fields.Integer('عدد · التقديم', compute='_compute_school_counts', compute_sudo=False)
    edu_review_count = fields.Integer('عدد · المراجعة', compute='_compute_school_counts', compute_sudo=False)
    edu_waiting_count = fields.Integer('عدد · الانتظار', compute='_compute_school_counts', compute_sudo=False)
    edu_accepted_count = fields.Integer('عدد · المقبولون', compute='_compute_school_counts', compute_sudo=False)
    edu_refused_count = fields.Integer('عدد · المرفوضون', compute='_compute_school_counts', compute_sudo=False)
    edu_grades_count = fields.Integer('عدد · تحليل الدرجات', compute='_compute_school_counts', compute_sudo=False)
    edu_absence_count = fields.Integer('عدد · الغياب', compute='_compute_school_counts', compute_sudo=False)
    edu_graduates_count = fields.Integer('عدد · الخريجون', compute='_compute_school_counts', compute_sudo=False)
    edu_notices_count = fields.Integer('عدد · الإعلانات', compute='_compute_school_counts', compute_sudo=False)
    edu_digital_count = fields.Integer('عدد · المصادر', compute='_compute_school_counts', compute_sudo=False)
    edu_events_count = fields.Integer('عدد · الفعاليات', compute='_compute_school_counts', compute_sudo=False)
    edu_calendar_count = fields.Integer('عدد · الاجتماعات', compute='_compute_school_counts', compute_sudo=False)


class EnrollmentLinks(models.Model):
    _name = 'mk.edu.enrollment'
    _inherit = ['mk.edu.enrollment', 'mk.edu.navigation']
    _school_links = {
        'attendance': ('الحضور', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id', '=', r.id)], None),
        'results': ('الدرجات', 'mk.edu.grade', 'school', 'list',
            lambda r: [('enrollment_id', '=', r.id)], None),
        'review': ('التظلمات', 'mk.edu.review', 'manager', 'list',
            lambda r: [('grade_id.enrollment_id', '=', r.id)], None),
        'tasks': ('التسليمات', 'mk.edu.submission', 'school', 'list',
            lambda r: [('enrollment_id', '=', r.id)], None),
        'family': ('طلبات الأسرة', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.id)], None),
        'loans': ('الكتب', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.id)], lambda r: {'default_enrollment_id': r.id}),
        'transport': ('اشتراكات النقل', 'mk.edu.agreement', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.id)], lambda r: {'default_enrollment_id': r.id}),
        'projects': ('المشروعات', 'mk.edu.project', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.id)], lambda r: {'default_enrollment_id': r.id}),
        'fees': ('الفاتورة', 'account.move', 'finance', 'list',
            lambda r: [('id', '=', r.invoice_id.id)] if r.invoice_id else [('id', '=', 0)], None),
        'meetings': ('فعاليات الشعبة', 'event.event', 'manager', 'list',
            lambda r: [('school_section_id', '=', r.section_id.id)] if r.section_id else [('id', '=', 0)], None),
        'period_roll': ('حضور الحصص', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('enrollment_id', '=', r.id)], None),
        'bus_bills': ('فواتير النقل', 'account.move', 'finance', 'list',
            lambda r: [('id', 'in', r.env['mk.edu.agreement'].search([('enrollment_id', '=', r.id)])._all_bus_moves().ids)], None),
    }

    edu_bus_bills_count = fields.Integer('عدد · فواتير النقل', compute='_compute_school_counts', compute_sudo=False)
    edu_period_roll_count = fields.Integer('عدد · حضور الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_attendance_count = fields.Integer('عدد · الحضور', compute='_compute_school_counts', compute_sudo=False)
    edu_results_count = fields.Integer('عدد · الدرجات', compute='_compute_school_counts', compute_sudo=False)
    edu_review_count = fields.Integer('عدد · التظلمات', compute='_compute_school_counts', compute_sudo=False)
    edu_tasks_count = fields.Integer('عدد · التسليمات', compute='_compute_school_counts', compute_sudo=False)
    edu_family_count = fields.Integer('عدد · طلبات الأسرة', compute='_compute_school_counts', compute_sudo=False)
    edu_loans_count = fields.Integer('عدد · الكتب', compute='_compute_school_counts', compute_sudo=False)
    edu_transport_count = fields.Integer('عدد · اشتراكات النقل', compute='_compute_school_counts', compute_sudo=False)
    edu_projects_count = fields.Integer('عدد · المشروعات', compute='_compute_school_counts', compute_sudo=False)
    edu_fees_count = fields.Integer('عدد · الفاتورة', compute='_compute_school_counts', compute_sudo=False)
    edu_meetings_count = fields.Integer('عدد · فعاليات الشعبة', compute='_compute_school_counts', compute_sudo=False)


class YearLinks(models.Model):
    _name = 'mk.edu.year'
    _inherit = ['mk.edu.year', 'mk.edu.navigation']
    _school_links = {
        'sections': ('الشعب', 'mk.edu.section', 'school', 'list',
            lambda r: [('year_id', '=', r.id)], lambda r: {'default_year_id': r.id}),
        'terms': ('الفصول', 'mk.edu.term', 'school', 'list',
            lambda r: [('year_id', '=', r.id)], lambda r: {'default_year_id': r.id}),
        'alumni': ('الخريجون', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('year_id','=',r.id),('certificate','!=',False)], None),
        'quality': ('الجودة', 'mk.edu.quality', 'manager', 'list',
            lambda r: [('year_id', '=', r.id)], None),
        'events': ('فعاليات العام', 'event.event', 'manager', 'list',
            lambda r: [('school_section_id.year_id', '=', r.id)], None),
        'intake': ('طلبات العام', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('section_id.year_id', '=', r.id)], None),
    }

    edu_intake_count = fields.Integer('عدد · طلبات العام', compute='_compute_school_counts', compute_sudo=False)
    edu_events_count = fields.Integer('عدد · فعاليات العام', compute='_compute_school_counts', compute_sudo=False)
    edu_sections_count = fields.Integer('عدد · الشعب', compute='_compute_school_counts', compute_sudo=False)
    edu_terms_count = fields.Integer('عدد · الفصول', compute='_compute_school_counts', compute_sudo=False)
    edu_alumni_count = fields.Integer('عدد · الخريجون', compute='_compute_school_counts', compute_sudo=False)
    edu_quality_count = fields.Integer('عدد · الجودة', compute='_compute_school_counts', compute_sudo=False)


class TermLinks(models.Model):
    _name = 'mk.edu.term'
    _inherit = ['mk.edu.term', 'mk.edu.navigation']
    _school_links = {
        'lessons': ('الحصص', 'mk.edu.lesson', 'school', 'list',
            lambda r: [('term_id', '=', r.id)], lambda r: {'default_term_id': r.id}),
        'sections': ('شعب العام', 'mk.edu.section', 'school', 'list',
            lambda r: [('year_id', '=', r.year_id.id)] if r.year_id else [('id', '=', 0)], None),
    }

    edu_lessons_count = fields.Integer('عدد · الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_sections_count = fields.Integer('عدد · شعب العام', compute='_compute_school_counts', compute_sudo=False)


class LessonLinks(models.Model):
    _name = 'mk.edu.lesson'
    _inherit = ['mk.edu.lesson', 'mk.edu.navigation']
    _school_links = {
        'teacher': ('المدرس', 'mk.edu.teacher', 'school', 'list',
            lambda r: [('user_id', '=', r.teacher_id.id)] if r.teacher_id else [('id', '=', 0)], None),
        'daily': ('كشف اليوم', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id.section_id','=',r.section_id.id),('date','=',r.date)], None),
        'roster': ('المقيدون', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('section_id', '=', r.section_id.id), ('state', '=', 'active')] if r.section_id else [('id', '=', 0)], None),
        'venue': ('جدول القاعة', 'mk.edu.lesson', 'school', 'calendar',
            lambda r: [('room_id', '=', r.room_id.id)] if r.room_id else [('id', '=', 0)], None),
        'period_roll': ('حضور الحصص', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('lesson_id', '=', r.id)], None),
        'roll_month': ('كشف الشهر', 'mk.edu.roll.month', 'school', 'list',
            lambda r: [('section_id', '=', r.section_id.id), ('month', '=', fields.Date.start_of(r.date, 'month'))], None),
        'live': ('الاجتماعات المرئية', 'mk.edu.live', 'school', 'list',
            lambda r: [('lesson_id', '=', r.id)], None),
        'roll_present': ('حاضر', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('lesson_id', '=', r.id), ('status', '=', 'present')], None),
        'roll_absent': ('غائب', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('lesson_id', '=', r.id), ('status', '=', 'absent')], None),
        'roll_late': ('متأخر', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('lesson_id', '=', r.id), ('status', '=', 'late')], None),
        'roll_excused': ('بعذر', 'mk.edu.period.attendance', 'school', 'list',
            lambda r: [('lesson_id', '=', r.id), ('status', '=', 'excused')], None),
    }

    edu_roll_excused_count = fields.Integer('عدد · بعذر', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_late_count = fields.Integer('عدد · متأخر', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_absent_count = fields.Integer('عدد · غائب', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_present_count = fields.Integer('عدد · حاضر', compute='_compute_school_counts', compute_sudo=False)

    edu_live_count = fields.Integer('عدد · الاجتماعات المرئية', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_month_count = fields.Integer('عدد · كشف الشهر', compute='_compute_school_counts', compute_sudo=False)

    edu_period_roll_count = fields.Integer('عدد · حضور الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_teacher_count = fields.Integer('عدد · المدرس', compute='_compute_school_counts', compute_sudo=False)
    edu_daily_count = fields.Integer('عدد · كشف اليوم', compute='_compute_school_counts', compute_sudo=False)
    edu_roster_count = fields.Integer('عدد · المقيدون', compute='_compute_school_counts', compute_sudo=False)
    edu_venue_count = fields.Integer('عدد · جدول القاعة', compute='_compute_school_counts', compute_sudo=False)


class TaskLinks(models.Model):
    _name = 'mk.edu.task'
    _inherit = ['mk.edu.task', 'mk.edu.navigation']
    _school_links = {
        'answers': ('التسليمات', 'mk.edu.submission', 'school', 'list',
            lambda r: [('task_id', '=', r.id)], None),
        'waiting': ('بانتظار التصحيح', 'mk.edu.submission', 'school', 'list',
            lambda r: [('task_id', '=', r.id), ('state', '=', 'draft')], None),
        'missing': ('لم يسلّموا', 'mk.edu.enrollment', 'school', 'list',
            lambda r: r._roster_domain() + [('id','not in',r.submission_ids.enrollment_id.ids)], None),
        'grades': ('الرصد', 'mk.edu.grade', 'school', 'list',
            lambda r: r._grading_domain(), None),
        'stats': ('الإحصائيات', 'mk.edu.grade', 'school', 'pivot',
            lambda r: r._grading_domain(), None),
        'forms': ('نماذج الإجابة', 'mk.edu.sheet', 'manager', 'list',
            lambda r: [('task_id', '=', r.id)], lambda r: {'default_task_id': r.id}),
        'scans': ('أوراق الطلاب', 'mk.edu.scan', 'manager', 'list',
            lambda r: [('sheet_id.task_id', '=', r.id)], None),
        'quiz': ('بنك الاختبارات', 'survey.survey', 'school', 'list',
            lambda r: [('id', '=', r.quiz_id.id)] if r.quiz_id else [('id', '=', 0)], None),
        'past_due': ('تجاوزوا الموعد', 'mk.edu.enrollment', 'school', 'list',
            lambda r: r._school_target('missing')[1] if r._deadline() < fields.Date.today() else [('id', '=', 0)], None),
        'unmarked': ('دون درجة', 'mk.edu.enrollment', 'school', 'list',
            lambda r: r._roster_domain() + [
                ('id', 'not in', r.env['mk.edu.grade'].search(r._grading_domain()).enrollment_id.ids)], None),
        'attempts': ('المحاولات المكتملة', 'survey.user_input', 'manager', 'list',
            lambda r: r._completed_attempts(), None),
        'exam_attendance': ('حضور الامتحان', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('task_id', '=', r.id)], None),
        'roll_present': ('حاضر', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('task_id', '=', r.id), ('status', '=', 'present')], None),
        'roll_absent': ('غائب', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('task_id', '=', r.id), ('status', '=', 'absent')], None),
        'roll_late': ('متأخر', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('task_id', '=', r.id), ('status', '=', 'late')], None),
        'roll_excused': ('بعذر', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('task_id', '=', r.id), ('status', '=', 'excused')], None),
        'roll_pending': ('بانتظار الرصد', 'mk.edu.exam.mark', 'school', 'list',
            lambda r: [('task_id', '=', r.id), ('status', '=', 'pending')], None),
    }

    edu_roll_pending_count = fields.Integer('عدد · بانتظار الرصد', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_excused_count = fields.Integer('عدد · بعذر', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_late_count = fields.Integer('عدد · متأخر', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_absent_count = fields.Integer('عدد · غائب', compute='_compute_school_counts', compute_sudo=False)

    edu_roll_present_count = fields.Integer('عدد · حاضر', compute='_compute_school_counts', compute_sudo=False)

    edu_exam_attendance_count = fields.Integer('عدد · حضور الامتحان', compute='_compute_school_counts', compute_sudo=False)

    edu_attempts_count = fields.Integer('عدد · المحاولات المكتملة', compute='_compute_school_counts', compute_sudo=False)
    edu_unmarked_count = fields.Integer('عدد · دون درجة', compute='_compute_school_counts', compute_sudo=False)
    edu_past_due_count = fields.Integer('عدد · تجاوزوا الموعد', compute='_compute_school_counts', compute_sudo=False)
    edu_answers_count = fields.Integer('عدد · التسليمات', compute='_compute_school_counts', compute_sudo=False)
    edu_waiting_count = fields.Integer('عدد · بانتظار التصحيح', compute='_compute_school_counts', compute_sudo=False)
    edu_missing_count = fields.Integer('عدد · لم يسلّموا', compute='_compute_school_counts', compute_sudo=False)
    edu_grades_count = fields.Integer('عدد · الرصد', compute='_compute_school_counts', compute_sudo=False)
    edu_stats_count = fields.Integer('عدد · الإحصائيات', compute='_compute_school_counts', compute_sudo=False)
    edu_forms_count = fields.Integer('عدد · نماذج الإجابة', compute='_compute_school_counts', compute_sudo=False)
    edu_scans_count = fields.Integer('عدد · أوراق الطلاب', compute='_compute_school_counts', compute_sudo=False)
    edu_quiz_count = fields.Integer('عدد · بنك الاختبارات', compute='_compute_school_counts', compute_sudo=False)

    def _completed_attempts(self):
        if not self.quiz_id:
            return [('id', '=', 0)]
        students = self.section_id.enrollment_ids.filtered(lambda e: e.state == 'active').student_id
        links = self.env['mk.edu.delegation'].search([
            ('company_id', '=', self.company_id.id), ('student_id', 'in', students.ids),
            ('role', '=', 'student'), ('active', '=', True), ('expires', '>=', fields.Date.today()),
        ])
        return [('survey_id', '=', self.quiz_id.id), ('test_entry', '=', False),
                ('state', '=', 'done'), ('partner_id', 'in', links.partner_id.ids)]

    def _grading_domain(self):
        return [('enrollment_id.section_id', '=', self.section_id.id), ('assessment', '=', self.name),
                ('subject', '=', self.subject), ('maximum', '=', self.maximum)]


class SubmissionLinks(models.Model):
    _name = 'mk.edu.submission'
    _inherit = ['mk.edu.submission', 'mk.edu.navigation']
    _school_links = {
        'task': ('التكليف', 'mk.edu.task', 'school', 'list',
            lambda r: [('id', '=', r.task_id.id)] if r.task_id else [('id', '=', 0)], None),
        'record': ('القيد', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
        'grade': ('الدرجة', 'mk.edu.grade', 'school', 'list',
            lambda r: [('id', '=', r.grade_id.id)] if r.grade_id else [('id', '=', 0)], None),
    }

    edu_task_count = fields.Integer('عدد · التكليف', compute='_compute_school_counts', compute_sudo=False)
    edu_record_count = fields.Integer('عدد · القيد', compute='_compute_school_counts', compute_sudo=False)
    edu_grade_count = fields.Integer('عدد · الدرجة', compute='_compute_school_counts', compute_sudo=False)


class AttendanceLinks(models.Model):
    _name = 'mk.edu.attendance'
    _inherit = ['mk.edu.attendance', 'mk.edu.navigation']
    _school_links = {
        'history': ('سجل الطالب', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
        'same': ('كشف اليوم', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id.section_id','=',r.enrollment_id.section_id.id),('date','=',r.date)], None),
        'leave': ('أعذار اليوم', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id','=',r.enrollment_id.id),('date','=',r.date),('kind','=','leave')], None),
    }

    edu_history_count = fields.Integer('عدد · سجل الطالب', compute='_compute_school_counts', compute_sudo=False)
    edu_same_count = fields.Integer('عدد · كشف اليوم', compute='_compute_school_counts', compute_sudo=False)
    edu_leave_count = fields.Integer('عدد · أعذار اليوم', compute='_compute_school_counts', compute_sudo=False)


class GradeLinks(models.Model):
    _name = 'mk.edu.grade'
    _inherit = ['mk.edu.grade', 'mk.edu.navigation']
    _school_links = {
        'results': ('درجات القيد', 'mk.edu.grade', 'school', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
        'appeal': ('طلبات المراجعة', 'mk.edu.review', 'manager', 'list',
            lambda r: [('grade_id', '=', r.id)], lambda r: {'default_grade_id': r.id}),
        'answers': ('الإجابات', 'mk.edu.submission', 'school', 'list',
            lambda r: [('grade_id', '=', r.id)], None),
    }

    edu_results_count = fields.Integer('عدد · درجات القيد', compute='_compute_school_counts', compute_sudo=False)
    edu_appeal_count = fields.Integer('عدد · طلبات المراجعة', compute='_compute_school_counts', compute_sudo=False)
    edu_answers_count = fields.Integer('عدد · الإجابات', compute='_compute_school_counts', compute_sudo=False)


class SheetLinks(models.Model):
    _name = 'mk.edu.sheet'
    _inherit = ['mk.edu.sheet', 'mk.edu.navigation']
    _school_links = {
        'scans': ('الأوراق', 'mk.edu.scan', 'manager', 'list',
            lambda r: [('sheet_id', '=', r.id)], None),
        'draft': ('بانتظار المسح', 'mk.edu.scan', 'manager', 'list',
            lambda r: [('sheet_id', '=', r.id), ('state', '=', 'draft')], None),
        'review': ('للمراجعة', 'mk.edu.scan', 'manager', 'list',
            lambda r: [('sheet_id', '=', r.id), ('state', '=', 'review')], None),
        'ready': ('جاهزة', 'mk.edu.scan', 'manager', 'list',
            lambda r: [('sheet_id', '=', r.id), ('state', '=', 'ready')], None),
        'posted': ('تم الرصد', 'mk.edu.scan', 'manager', 'list',
            lambda r: [('sheet_id', '=', r.id), ('state', '=', 'done')], None),
    }

    edu_scans_count = fields.Integer('عدد · الأوراق', compute='_compute_school_counts', compute_sudo=False)
    edu_draft_count = fields.Integer('عدد · بانتظار المسح', compute='_compute_school_counts', compute_sudo=False)
    edu_review_count = fields.Integer('عدد · للمراجعة', compute='_compute_school_counts', compute_sudo=False)
    edu_ready_count = fields.Integer('عدد · جاهزة', compute='_compute_school_counts', compute_sudo=False)
    edu_posted_count = fields.Integer('عدد · تم الرصد', compute='_compute_school_counts', compute_sudo=False)


class ScanLinks(models.Model):
    _name = 'mk.edu.scan'
    _inherit = ['mk.edu.scan', 'mk.edu.navigation']
    _school_links = {
        'sheet': ('النموذج', 'mk.edu.sheet', 'manager', 'list',
            lambda r: [('id', '=', r.sheet_id.id)] if r.sheet_id else [('id', '=', 0)], None),
        'grade': ('الدرجة', 'mk.edu.grade', 'school', 'list',
            lambda r: [('id', '=', r.grade_id.id)] if r.grade_id else [('id', '=', 0)], None),
        'submission': ('التسليم', 'mk.edu.submission', 'school', 'list',
            lambda r: [('id', '=', r.submission_id.id)] if r.submission_id else [('id', '=', 0)], None),
    }

    edu_sheet_count = fields.Integer('عدد · النموذج', compute='_compute_school_counts', compute_sudo=False)
    edu_grade_count = fields.Integer('عدد · الدرجة', compute='_compute_school_counts', compute_sudo=False)
    edu_submission_count = fields.Integer('عدد · التسليم', compute='_compute_school_counts', compute_sudo=False)


class CampusLinks(models.Model):
    _name = 'mk.edu.campus'
    _inherit = ['mk.edu.campus', 'mk.edu.navigation']

    def _campus_subjects(self):
        # A registered subject is unique per teacher. Do not mix teachers across campuses.
        self.ensure_one()
        lessons = self.env['mk.edu.lesson'].search([('section_id.campus_id', '=', self.id)])
        pairs = {(lesson.teacher_id.id, lesson.name) for lesson in lessons}
        subjects = self.env['mk.edu.subject.cost'].search([
            ('company_id', '=', self.company_id.id), ('teacher_id.user_id', 'in', lessons.teacher_id.ids),
            ('name', 'in', list({name for _, name in pairs}))])
        return [('id', 'in', subjects.filtered(lambda s: (s.teacher_id.user_id.id, s.name) in pairs).ids)]

    _school_links = {
        'rooms': ('المرافق', 'mk.edu.room', 'manager', 'list',
            lambda r: [('campus_id', '=', r.id)], lambda r: {'default_campus_id': r.id}),
        'sections': ('الشعب', 'mk.edu.section', 'school', 'list',
            lambda r: [('campus_id', '=', r.id)], lambda r: {'default_campus_id': r.id}),
        'students': ('القيود النشطة', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('section_id.campus_id', '=', r.id), ('state', '=', 'active')], None),
        'teachers': ('المدرسون', 'mk.edu.teacher', 'school', 'list',
            lambda r: [('user_id','in',r.section_ids.teacher_id.ids)], None),
        'lessons': ('الحصص', 'mk.edu.lesson', 'school', 'list',
            lambda r: [('section_id.campus_id', '=', r.id)], None),
        'quality': ('مراجعات الجودة', 'mk.edu.quality', 'manager', 'list',
            lambda r: [('campus_id', '=', r.id)], None),
        'branches': ('الفروع التابعة', 'mk.edu.campus', 'manager', 'list',
            lambda r: [('parent_id', '=', r.id)], None),
        'courses': ('المقررات المستخدمة', 'slide.channel', 'school', 'list',
            lambda r: [('id', 'in', r.env['mk.edu.lesson'].search([('section_id.campus_id', '=', r.id)]).course_id.ids)], None),
        'profiles': ('ملفات الطلاب', 'mk.edu.student', 'school', 'list',
            lambda r: [('enrollment_ids', 'any', [('section_id.campus_id', '=', r.id), ('state', '=', 'active')])], None),
        'subjects': ('المواد المجدولة', 'mk.edu.subject.cost', 'school', 'list',
            lambda r: r._campus_subjects(), None),
    }

    edu_subjects_count = fields.Integer('عدد · المواد المجدولة', compute='_compute_school_counts', compute_sudo=False)

    edu_profiles_count = fields.Integer('عدد · ملفات الطلاب', compute='_compute_school_counts', compute_sudo=False)

    edu_courses_count = fields.Integer('عدد · المقررات المستخدمة', compute='_compute_school_counts', compute_sudo=False)

    edu_branches_count = fields.Integer('عدد · الفروع التابعة', compute='_compute_school_counts', compute_sudo=False)

    edu_rooms_count = fields.Integer('عدد · المرافق', compute='_compute_school_counts', compute_sudo=False)
    edu_sections_count = fields.Integer('عدد · الشعب', compute='_compute_school_counts', compute_sudo=False)
    edu_students_count = fields.Integer('عدد · القيود النشطة', compute='_compute_school_counts', compute_sudo=False)
    edu_teachers_count = fields.Integer('عدد · المدرسون', compute='_compute_school_counts', compute_sudo=False)
    edu_lessons_count = fields.Integer('عدد · الحصص', compute='_compute_school_counts', compute_sudo=False)
    edu_quality_count = fields.Integer('عدد · مراجعات الجودة', compute='_compute_school_counts', compute_sudo=False)


class RoomLinks(models.Model):
    _name = 'mk.edu.room'
    _inherit = ['mk.edu.room', 'mk.edu.navigation']
    _school_links = {
        'schedule': ('الحجوزات', 'mk.edu.lesson', 'school', 'calendar',
            lambda r: [('room_id', '=', r.id)], lambda r: {'default_room_id': r.id}),
        'exams': ('الاختبارات', 'mk.edu.task', 'school', 'list',
            lambda r: [('venue_id', '=', r.id)], lambda r: {'default_venue_id': r.id}),
        'beds': ('الإقامة الحالية', 'mk.edu.stay', 'manager', 'list',
            lambda r: [('room_id', '=', r.id), ('state', '=', 'draft')], None),
        'subrooms': ('المرافق الفرعية', 'mk.edu.room', 'manager', 'list',
            lambda r: [('parent_id', '=', r.id)], None),
    }

    edu_subrooms_count = fields.Integer('عدد · المرافق الفرعية', compute='_compute_school_counts', compute_sudo=False)

    edu_schedule_count = fields.Integer('عدد · الحجوزات', compute='_compute_school_counts', compute_sudo=False)
    edu_exams_count = fields.Integer('عدد · الاختبارات', compute='_compute_school_counts', compute_sudo=False)
    edu_beds_count = fields.Integer('عدد · الإقامة الحالية', compute='_compute_school_counts', compute_sudo=False)


class TripLinks(models.Model):
    _name = 'mk.edu.trip'
    _inherit = ['mk.edu.trip', 'mk.edu.navigation']
    _school_links = {
        'riders': ('الركاب', 'mk.edu.passenger', 'manager', 'list',
            lambda r: [('trip_id', '=', r.id)], lambda r: {'default_trip_id': r.id}),
        'awaiting': ('المحجوز', 'mk.edu.passenger', 'manager', 'list',
            lambda r: [('trip_id', '=', r.id), ('state', '=', 'draft')], None),
        'boarded': ('على الحافلة', 'mk.edu.passenger', 'manager', 'list',
            lambda r: [('trip_id', '=', r.id), ('state', '=', 'aboard')], None),
        'delivered': ('تم التسليم', 'mk.edu.passenger', 'manager', 'list',
            lambda r: [('trip_id', '=', r.id), ('state', '=', 'done')], None),
        'contracts': ('اشتراكات الحافلة', 'mk.edu.agreement', 'manager', 'list',
            lambda r: [('vehicle_id', '=', r.vehicle_id.id)] if r.vehicle_id else [('id', '=', 0)], None),
    }

    edu_riders_count = fields.Integer('عدد · الركاب', compute='_compute_school_counts', compute_sudo=False)
    edu_awaiting_count = fields.Integer('عدد · المحجوز', compute='_compute_school_counts', compute_sudo=False)
    edu_boarded_count = fields.Integer('عدد · على الحافلة', compute='_compute_school_counts', compute_sudo=False)
    edu_delivered_count = fields.Integer('عدد · تم التسليم', compute='_compute_school_counts', compute_sudo=False)
    edu_contracts_count = fields.Integer('عدد · اشتراكات الحافلة', compute='_compute_school_counts', compute_sudo=False)


class PassengerLinks(models.Model):
    _name = 'mk.edu.passenger'
    _inherit = ['mk.edu.passenger', 'mk.edu.navigation']
    _school_links = {
        'journey': ('الرحلة', 'mk.edu.trip', 'manager', 'list',
            lambda r: [('id', '=', r.trip_id.id)] if r.trip_id else [('id', '=', 0)], None),
        'rides': ('رحلات القيد', 'mk.edu.passenger', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
        'permits': ('مفوضو الاستلام', 'mk.edu.delegation', 'manager', 'list',
            lambda r: [('student_id','=',r.enrollment_id.student_id.id),('collect','=',True),('expires','>=',fields.Date.today()),('active','=',True)], None),
    }

    edu_journey_count = fields.Integer('عدد · الرحلة', compute='_compute_school_counts', compute_sudo=False)
    edu_rides_count = fields.Integer('عدد · رحلات القيد', compute='_compute_school_counts', compute_sudo=False)
    edu_permits_count = fields.Integer('عدد · مفوضو الاستلام', compute='_compute_school_counts', compute_sudo=False)


class BookLinks(models.Model):
    _name = 'mk.edu.book'
    _inherit = ['mk.edu.book', 'mk.edu.navigation']
    _school_links = {
        'all': ('الإعارات', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('book_id', '=', r.id)], lambda r: {'default_book_id': r.id}),
        'open': ('معار', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('book_id', '=', r.id), ('state', '=', 'draft')], None),
        'overdue': ('متأخر', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('book_id','=',r.id),('state','=','draft'),('due','<',fields.Date.today())], None),
    }

    edu_all_count = fields.Integer('عدد · الإعارات', compute='_compute_school_counts', compute_sudo=False)
    edu_open_count = fields.Integer('عدد · معار', compute='_compute_school_counts', compute_sudo=False)
    edu_overdue_count = fields.Integer('عدد · متأخر', compute='_compute_school_counts', compute_sudo=False)


class LoanLinks(models.Model):
    _name = 'mk.edu.loan'
    _inherit = ['mk.edu.loan', 'mk.edu.navigation']
    _school_links = {
        'book': ('النسخة', 'mk.edu.book', 'manager', 'list',
            lambda r: [('id', '=', r.book_id.id)] if r.book_id else [('id', '=', 0)], None),
        'others': ('إعارات القيد', 'mk.edu.loan', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
    }

    edu_book_count = fields.Integer('عدد · النسخة', compute='_compute_school_counts', compute_sudo=False)
    edu_others_count = fields.Integer('عدد · إعارات القيد', compute='_compute_school_counts', compute_sudo=False)


class ResourceLinks(models.Model):
    _name = 'mk.edu.resource'
    _inherit = ['mk.edu.resource', 'mk.edu.navigation']
    _school_links = {
        'published': ('متاح للشعبة', 'mk.edu.resource', 'school', 'list',
            lambda r: [('section_id','=',r.section_id.id),('published','=',True)], None),
        'category': ('نفس التصنيف', 'mk.edu.resource', 'school', 'list',
            lambda r: [('section_id','=',r.section_id.id),('category','=',r.category)], None),
    }

    edu_published_count = fields.Integer('عدد · متاح للشعبة', compute='_compute_school_counts', compute_sudo=False)
    edu_category_count = fields.Integer('عدد · نفس التصنيف', compute='_compute_school_counts', compute_sudo=False)


class NoticeLinks(models.Model):
    _name = 'mk.edu.notice'
    _inherit = ['mk.edu.notice', 'mk.edu.navigation']
    _school_links = {
        'students': ('المقيدون', 'mk.edu.enrollment', 'school', 'list',
            lambda r: [('section_id', '=', r.section_id.id), ('state', '=', 'active')] if r.section_id else [('id', '=', 0)], None),
        'receipts': ('تأكيدات الاطلاع', 'mk.edu.receipt', 'manager', 'list',
            lambda r: [('notice_id', '=', r.id)], None),
        'all': ('إعلانات الشعبة', 'mk.edu.notice', 'school', 'list',
            lambda r: [('section_id', '=', r.section_id.id)] if r.section_id else [('id', '=', 0)], None),
    }

    edu_students_count = fields.Integer('عدد · المقيدون', compute='_compute_school_counts', compute_sudo=False)
    edu_receipts_count = fields.Integer('عدد · تأكيدات الاطلاع', compute='_compute_school_counts', compute_sudo=False)
    edu_all_count = fields.Integer('عدد · إعلانات الشعبة', compute='_compute_school_counts', compute_sudo=False)


class CareLinks(models.Model):
    _name = 'mk.edu.care'
    _inherit = ['mk.edu.care', 'mk.edu.navigation']
    _school_links = {
        'open': ('طلبات القيد المفتوحة', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id), ('state', '=', 'draft')] if r.enrollment_id else [('id', '=', 0)], None),
        'history': ('سجل المتابعة', 'mk.edu.care', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
        'attendance': ('حضور اليوم المحدد', 'mk.edu.attendance', 'school', 'list',
            lambda r: [('enrollment_id','=',r.enrollment_id.id),('date','=',r.date)], None),
    }

    edu_open_count = fields.Integer('عدد · طلبات القيد المفتوحة', compute='_compute_school_counts', compute_sudo=False)
    edu_history_count = fields.Integer('عدد · سجل المتابعة', compute='_compute_school_counts', compute_sudo=False)
    edu_attendance_count = fields.Integer('عدد · حضور اليوم المحدد', compute='_compute_school_counts', compute_sudo=False)


class ProjectLinks(models.Model):
    _name = 'mk.edu.project'
    _inherit = ['mk.edu.project', 'mk.edu.navigation']
    _school_links = {
        'reports': ('تقارير التقدم', 'mk.edu.project.report', 'manager', 'list',
            lambda r: [('project_id', '=', r.id), ('kind', '=', 'report')], lambda r: {'default_project_id': r.id, 'default_kind': 'report'}),
        'extensions': ('طلبات التمديد', 'mk.edu.project.report', 'manager', 'list',
            lambda r: [('project_id', '=', r.id), ('kind', '=', 'extension')], lambda r: {'default_project_id': r.id, 'default_kind': 'extension'}),
        'teacher': ('المشرف', 'mk.edu.teacher', 'school', 'list',
            lambda r: [('user_id', '=', r.supervisor_id.id)] if r.supervisor_id else [('id', '=', 0)], None),
    }

    edu_reports_count = fields.Integer('عدد · تقارير التقدم', compute='_compute_school_counts', compute_sudo=False)
    edu_extensions_count = fields.Integer('عدد · طلبات التمديد', compute='_compute_school_counts', compute_sudo=False)
    edu_teacher_count = fields.Integer('عدد · المشرف', compute='_compute_school_counts', compute_sudo=False)


class PlacementLinks(models.Model):
    _name = 'mk.edu.placement'
    _inherit = ['mk.edu.placement', 'mk.edu.navigation']
    _school_links = {
        'requests': ('طلبات التدريب', 'mk.edu.placement.application', 'manager', 'list',
            lambda r: [('placement_id', '=', r.id)], lambda r: {'default_placement_id': r.id}),
        'accepted': ('المتدربون', 'mk.edu.student', 'school', 'list',
            lambda r: [('id','in',r.student_ids.ids)], None),
    }

    edu_requests_count = fields.Integer('عدد · طلبات التدريب', compute='_compute_school_counts', compute_sudo=False)
    edu_accepted_count = fields.Integer('عدد · المتدربون', compute='_compute_school_counts', compute_sudo=False)


class DocumentLinks(models.Model):
    _name = 'mk.edu.document'
    _inherit = ['mk.edu.document', 'mk.edu.navigation']
    _school_links = {
        'student': ('ملف الطالب', 'mk.edu.student', 'school', 'list',
            lambda r: [('id', '=', r.student_id.id)] if r.student_id else [('id', '=', 0)], None),
        'request': ('طلب القبول', 'mk.edu.admission', 'manager', 'list',
            lambda r: [('id', '=', r.admission_id.id)] if r.admission_id else [('id', '=', 0)], None),
        'related': ('وثائق مرتبطة', 'mk.edu.document', 'manager', 'list',
            lambda r: [('student_id','=',r.student_id.id)] if r.student_id else [('admission_id','=',r.admission_id.id)] if r.admission_id else [('id','=',r.id)], None),
        'expiring': ('تنتهي خلال شهر', 'mk.edu.document', 'manager', 'list',
            lambda r: r._school_target('related')[1] + [
                ('expires', '>=', fields.Date.today()), ('expires', '<=', fields.Date.add(fields.Date.today(), months=1))], None),
    }

    edu_expiring_count = fields.Integer('عدد · تنتهي خلال شهر', compute='_compute_school_counts', compute_sudo=False)
    edu_student_count = fields.Integer('عدد · ملف الطالب', compute='_compute_school_counts', compute_sudo=False)
    edu_request_count = fields.Integer('عدد · طلب القبول', compute='_compute_school_counts', compute_sudo=False)
    edu_related_count = fields.Integer('عدد · وثائق مرتبطة', compute='_compute_school_counts', compute_sudo=False)


class QualityLinks(models.Model):
    _name = 'mk.edu.quality'
    _inherit = ['mk.edu.quality', 'mk.edu.navigation']
    _school_links = {
        'campus': ('مراجعات الفرع', 'mk.edu.quality', 'manager', 'list',
            lambda r: [('campus_id', '=', r.campus_id.id)] if r.campus_id else [('id', '=', 0)], None),
        'year': ('مراجعات العام', 'mk.edu.quality', 'manager', 'list',
            lambda r: [('year_id', '=', r.year_id.id)] if r.year_id else [('id', '=', 0)], None),
    }

    edu_campus_count = fields.Integer('عدد · مراجعات الفرع', compute='_compute_school_counts', compute_sudo=False)
    edu_year_count = fields.Integer('عدد · مراجعات العام', compute='_compute_school_counts', compute_sudo=False)


class ReviewLinks(models.Model):
    _name = 'mk.edu.review'
    _inherit = ['mk.edu.review', 'mk.edu.navigation']
    _school_links = {
        'grade': ('الدرجة', 'mk.edu.grade', 'school', 'list',
            lambda r: [('id', '=', r.grade_id.id)] if r.grade_id else [('id', '=', 0)], None),
        'history': ('المراجعات', 'mk.edu.review', 'manager', 'list',
            lambda r: [('grade_id', '=', r.grade_id.id)] if r.grade_id else [('id', '=', 0)], None),
    }

    edu_grade_count = fields.Integer('عدد · الدرجة', compute='_compute_school_counts', compute_sudo=False)
    edu_history_count = fields.Integer('عدد · المراجعات', compute='_compute_school_counts', compute_sudo=False)


class MealLinks(models.Model):
    _name = 'mk.edu.meal'
    _inherit = ['mk.edu.meal', 'mk.edu.navigation']
    _school_links = {
        'orders': ('وجبات القيد', 'mk.edu.meal', 'manager', 'list',
            lambda r: [('enrollment_id', '=', r.enrollment_id.id)] if r.enrollment_id else [('id', '=', 0)], None),
    }

    edu_orders_count = fields.Integer('عدد · وجبات القيد', compute='_compute_school_counts', compute_sudo=False)


class StayLinks(models.Model):
    _name = 'mk.edu.stay'
    _inherit = ['mk.edu.stay', 'mk.edu.navigation']
    _school_links = {
        'beds': ('شاغلو الغرفة', 'mk.edu.stay', 'manager', 'list',
            lambda r: [('room_id', '=', r.room_id.id), ('state', '=', 'draft')] if r.room_id else [('id', '=', 0)], None),
    }

    edu_beds_count = fields.Integer('عدد · شاغلو الغرفة', compute='_compute_school_counts', compute_sudo=False)


class ClinicLinks(models.Model):
    _name = 'mk.edu.clinic'
    _inherit = ['mk.edu.clinic', 'mk.edu.navigation']
    _school_links = {
        'visits': ('الزيارات', 'mk.edu.clinic', 'clinic', 'list',
            lambda r: [('student_id', '=', r.student_id.id)] if r.student_id else [('id', '=', 0)], None),
    }

    edu_visits_count = fields.Integer('عدد · الزيارات', compute='_compute_school_counts', compute_sudo=False)


class HrEmployeeLinks(models.Model):
    _name = 'hr.employee'
    _inherit = ['hr.employee', 'mk.edu.navigation']
    _school_links = {
        'teachers': ('الملف الأكاديمي', 'mk.edu.teacher', 'hr', 'list',
            lambda r: [('user_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'sections': ('الشعب', 'mk.edu.section', 'hr', 'list',
            lambda r: [('teacher_id', '=', r.user_id.id)] if r.user_id else [('id', '=', 0)], None),
        'staff_rides': ('نقل الموظف', 'mk.edu.staff.ride', 'hr', 'list',
            lambda r: [('employee_id', '=', r.id)], None),
    }

    edu_staff_rides_count = fields.Integer('عدد · نقل الموظف', compute='_compute_school_counts', compute_sudo=False)

    edu_teachers_count = fields.Integer('عدد · الملف الأكاديمي', compute='_compute_school_counts', compute_sudo=False)
    edu_sections_count = fields.Integer('عدد · الشعب', compute='_compute_school_counts', compute_sudo=False)


class FleetVehicleLinks(models.Model):
    _name = 'fleet.vehicle'
    _inherit = ['fleet.vehicle', 'mk.edu.navigation']
    _school_links = {
        'trips': ('الرحلات المدرسية', 'mk.edu.trip', 'manager', 'list',
            lambda r: [('vehicle_id', '=', r.id)], None),
        'contracts': ('الاشتراكات', 'mk.edu.agreement', 'manager', 'list',
            lambda r: [('vehicle_id', '=', r.id)], lambda r: {'default_vehicle_id': r.id}),
        'staff_rides': ('نقل الموظفين', 'mk.edu.staff.ride', 'manager', 'list',
            lambda r: [('route_id.vehicle_id', '=', r.id)], None),
        'routes': ('خطوط النقل', 'mk.edu.bus.route', 'manager', 'list',
            lambda r: [('vehicle_id', '=', r.id)], None),
    }

    edu_routes_count = fields.Integer('عدد · خطوط النقل', compute='_compute_school_counts', compute_sudo=False)

    edu_staff_rides_count = fields.Integer('عدد · نقل الموظفين', compute='_compute_school_counts', compute_sudo=False)

    edu_trips_count = fields.Integer('عدد · الرحلات المدرسية', compute='_compute_school_counts', compute_sudo=False)
    edu_contracts_count = fields.Integer('عدد · الاشتراكات', compute='_compute_school_counts', compute_sudo=False)


class EventEventLinks(models.Model):
    _name = 'event.event'
    _inherit = ['event.event', 'mk.edu.navigation']
    _school_links = {
        'roster': ('طلاب الشعبة', 'mk.edu.enrollment', 'manager', 'list',
            lambda r: [('section_id', '=', r.school_section_id.id), ('state', '=', 'active')] if r.school_section_id else [('id', '=', 0)], None),
        'school': ('الشعبة', 'mk.edu.section', 'manager', 'list',
            lambda r: [('id', '=', r.school_section_id.id)] if r.school_section_id else [('id', '=', 0)], None),
        'checked_in': ('الحضور الفعلي', 'event.registration', 'manager', 'list',
            lambda r: [('event_id', '=', r.id), ('state', '=', 'done')], None),
        'expected': ('بانتظار الحضور', 'event.registration', 'manager', 'list',
            lambda r: [('event_id', '=', r.id), ('state', '=', 'open')], None),
    }

    edu_expected_count = fields.Integer('عدد · بانتظار الحضور', compute='_compute_school_counts', compute_sudo=False)

    edu_checked_in_count = fields.Integer('عدد · الحضور الفعلي', compute='_compute_school_counts', compute_sudo=False)

    edu_roster_count = fields.Integer('عدد · طلاب الشعبة', compute='_compute_school_counts', compute_sudo=False)
    edu_school_count = fields.Integer('عدد · الشعبة', compute='_compute_school_counts', compute_sudo=False)


class SlideChannelLinks(models.Model):
    _name = 'slide.channel'
    _inherit = ['slide.channel', 'mk.edu.navigation']
    _school_links = {
        'lessons': ('الحصص المدرسية', 'mk.edu.lesson', 'school', 'list',
            lambda r: [('course_id', '=', r.id)], lambda r: {'default_course_id': r.id}),
        'sections': ('الشعب', 'mk.edu.section', 'school', 'list',
            lambda r: [('id','in',r.env['mk.edu.lesson'].search([('course_id','=',r.id)]).section_id.ids)], None),
    }

    edu_lessons_count = fields.Integer('عدد · الحصص المدرسية', compute='_compute_school_counts', compute_sudo=False)
    edu_sections_count = fields.Integer('عدد · الشعب', compute='_compute_school_counts', compute_sudo=False)


class SurveySurveyLinks(models.Model):
    _name = 'survey.survey'
    _inherit = ['survey.survey', 'mk.edu.navigation']
    _school_links = {
        'tasks': ('الاختبارات المدرسية', 'mk.edu.task', 'school', 'list',
            lambda r: [('quiz_id', '=', r.id)], lambda r: {'default_quiz_id': r.id}),
        'submissions': ('التسليمات', 'mk.edu.submission', 'school', 'list',
            lambda r: [('task_id.quiz_id', '=', r.id)], None),
    }

    edu_tasks_count = fields.Integer('عدد · الاختبارات المدرسية', compute='_compute_school_counts', compute_sudo=False)
    edu_submissions_count = fields.Integer('عدد · التسليمات', compute='_compute_school_counts', compute_sudo=False)


class CalendarEventLinks(models.Model):
    _name = 'calendar.event'
    _inherit = ['calendar.event', 'mk.edu.navigation']
    _school_links = {
        'school': ('الشعبة', 'mk.edu.section', 'manager', 'list',
            lambda r: [('id', '=', r.school_section_id.id)] if r.school_section_id else [('id', '=', 0)], None),
        'roster': ('طلاب الشعبة', 'mk.edu.enrollment', 'manager', 'list',
            lambda r: [('section_id', '=', r.school_section_id.id), ('state', '=', 'active')] if r.school_section_id else [('id', '=', 0)], None),
    }

    edu_school_count = fields.Integer('عدد · الشعبة', compute='_compute_school_counts', compute_sudo=False)
    edu_roster_count = fields.Integer('عدد · طلاب الشعبة', compute='_compute_school_counts', compute_sudo=False)


class AccountJournalLinks(models.Model):
    _name = 'account.journal'
    _inherit = ['account.journal', 'mk.edu.navigation']
    _school_links = {
        'tuition': ('فواتير المدرسة', 'account.move', 'finance', 'list',
            lambda r: [('journal_id','=',r.id),('id','in',r._school_invoices().ids)], None),
        'due': ('غير المسدد', 'account.move', 'finance', 'list',
            lambda r: [('journal_id','=',r.id),('id','in',r._school_invoices().ids),('state','=','posted'),('amount_residual','>',0)], None),
        'settled': ('مسدد بالكامل', 'account.move', 'finance', 'list',
            lambda r: r._school_target('tuition')[1] + [
                ('state', '=', 'posted'), ('payment_state', '=', 'paid')], None),
        'staff_charges': ('فواتير نقل الموظفين', 'account.move', 'finance', 'list',
            lambda r: [('journal_id', '=', r.id), ('id', 'in', r.env['mk.edu.staff.ride'].search([('company_id', '=', r.company_id.id)]).invoice_id.ids)], None),
        'bus_charges': ('فواتير نقل الطلاب', 'account.move', 'finance', 'list',
            lambda r: [('journal_id', '=', r.id), ('id', 'in', r.env['mk.edu.agreement'].search([('company_id', '=', r.company_id.id)])._all_bus_moves().ids)], None),
    }

    edu_bus_charges_count = fields.Integer('عدد · فواتير نقل الطلاب', compute='_compute_school_counts', compute_sudo=False)

    edu_staff_charges_count = fields.Integer('عدد · فواتير نقل الموظفين', compute='_compute_school_counts', compute_sudo=False)

    edu_settled_count = fields.Integer('عدد · مسدد بالكامل', compute='_compute_school_counts', compute_sudo=False)
    edu_tuition_count = fields.Integer('عدد · فواتير المدرسة', compute='_compute_school_counts', compute_sudo=False)
    edu_due_count = fields.Integer('عدد · غير المسدد', compute='_compute_school_counts', compute_sudo=False)

    def _school_invoices(self):
        return self.env['mk.edu.enrollment'].search([
            ('company_id', '=', self.company_id.id), ('invoice_id.journal_id', '=', self.id)]).invoice_id

class AgreementLinks(models.Model):
    _name = 'mk.edu.agreement'
    _inherit = ['mk.edu.agreement', 'mk.edu.navigation']
    _school_links = {
        'student': ('القيد', 'mk.edu.enrollment', 'manager', 'list',
                    lambda r: [('id', '=', r.enrollment_id.id)], None),
        'passengers': ('رحلات الاشتراك', 'mk.edu.passenger', 'manager', 'list',
                       lambda r: [('enrollment_id', '=', r.enrollment_id.id),
                                  ('trip_id.vehicle_id', '=', r.vehicle_id.id),
                                  ('trip_id.departure', '>=', r.start),
                                  ('trip_id.departure', '<', fields.Date.add(r.end, days=1))], None),
        'bus_bills': ('فواتير النقل', 'account.move', 'finance', 'list',
            lambda r: [('id', 'in', r._all_bus_moves().ids)], None),
    }
    edu_bus_bills_count = fields.Integer('عدد · فواتير النقل', compute='_compute_school_counts', compute_sudo=False)
    edu_student_count = fields.Integer('عدد القيود', compute='_compute_school_counts', compute_sudo=False)
    edu_passengers_count = fields.Integer('عدد الرحلات', compute='_compute_school_counts', compute_sudo=False)


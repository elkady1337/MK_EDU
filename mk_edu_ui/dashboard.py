from odoo import api, fields, models
from odoo.exceptions import AccessError


# Each entry resolves through the actual menu, including its access restrictions.
SECTIONS = (
    ('الطلاب والقبول', (
        ('mk_edu_school.admission_menu', 'طلبات الالتحاق', 'inbox'),
        ('mk_edu.student_menu', 'الطلاب', 'group'),
        ('mk_edu.section_menu', 'الشعب الدراسية', 'account_tree'),
        ('mk_edu.enrollment_menu', 'القيود', 'badge'),
        ('mk_edu.attendance_menu', 'الحضور والغياب', 'checklist'),
        ('mk_edu_school.alumni_menu', 'الخريجون', 'school'),
    )),
    ('التعليم والتقييم', (
        ('mk_edu_ui.courses_menu', 'التعلم الإلكتروني', 'laptop'),
        ('mk_edu_school.lesson_menu', 'جدول الحصص', 'schedule'),
        ('mk_edu_ui.homework_menu', 'الواجبات', 'edit'),
        ('mk_edu_school.submission_menu', 'التصحيح', 'task'),
        ('mk_edu_ui.exam_menu', 'الامتحانات', 'article'),
        ('mk_edu.grade_menu', 'دفتر الدرجات', 'star'),
        ('mk_edu_ui.quiz_menu', 'الاختبارات القصيرة', 'check_circle'),
        ('mk_edu_ui.surveys_menu', 'بنك الاختبارات', 'format_list_numbered'),
        ('mk_edu_ui.sheet_menu', 'أوراق الإجابة', 'view_module'),
        ('mk_edu_ui.project_menu', 'مشروعات التخرج', 'school'),
        ('mk_edu_ui.placement_menu', 'فرص التدريب', 'work'),
    )),
    ('الحياة المدرسية', (
        ('mk_edu_school.campus_menu', 'الفروع', 'account_balance'),
        ('mk_edu_ui.facilities_menu', 'المرافق', 'account_balance'),
        ('mk_edu_school.trip_menu', 'النقل المدرسي', 'directions_bus'),
        ('mk_edu_ui.fleet_menu', 'الأسطول', 'directions_car'),
        ('mk_edu_school.book_menu', 'المكتبة الورقية', 'book'),
        ('mk_edu_school.loan_menu', 'الإعارات', 'sync_alt'),
        ('mk_edu_school.resource_menu', 'المكتبة الرقمية', 'folder_open'),
        ('mk_edu_ui.events_menu', 'الفعاليات', 'confirmation_number'),
        ('mk_edu_school.notice_menu', 'لوحة الإعلانات', 'campaign'),
        ('mk_edu_ui.meetings_menu', 'التقويم', 'calendar_today'),
    )),
    ('الإدارة والمتابعة', (
        ('mk_edu_school.indicators_menu', 'مؤشرات الأداء', 'bar_chart'),
        ('mk_edu_ui.people_menu', 'الموارد البشرية', 'badge'),
        ('mk_edu_ui.accounts_menu', 'المحاسبة', 'calculate'),
        ('mk_edu_ui.document_menu', 'المستندات', 'description'),
        ('mk_edu_ui.approvals_menu', 'الموافقات', 'check'),
        ('mk_edu_school.quality_menu', 'الجودة والاعتماد', 'star'),
    )),
)

DOMAINS = {
    'mk_edu_school.alumni_menu': [('certificate', '!=', False)],
    'mk_edu_ui.approvals_menu': [('state', '=', 'draft')],
    **{f'mk_edu_ui.{kind}_menu': [('kind', '=', kind)] for kind in ('homework', 'exam', 'quiz')},
}


class SchoolDashboard(models.AbstractModel):
    _name = 'mk.edu.dashboard'
    _description = 'لوحة المدرسة'

    @api.model
    def overview(self):
        if not self.env.user.has_group('mk_edu.group_teacher'):
            raise AccessError(self.env._('هذه اللوحة للعاملين بالمدرسة فقط.'))
        today = fields.Date.context_today(self)
        focus = {
            'mk_edu_school.admission_menu': ('طلبات قيد المراجعة', 'review', [('state', '=', 'review')]),
            'mk_edu.attendance_menu': ('غياب اليوم', 'missing', [('date', '=', today), ('status', '=', 'absent')]),
            'mk_edu_school.submission_menu': ('إجابات تنتظر التصحيح', 'draft', [('state', '=', 'draft')]),
            'mk_edu_school.loan_menu': ('إعارات متأخرة', 'overdue', [('state', '=', 'draft'), ('due', '<', today)]),
        }
        queue = []
        visible = self.env['ir.ui.menu']._visible_menu_ids()
        groups = []
        for title, entries in SECTIONS:
            cards = []
            for xmlid, label, icon in entries:
                menu = self.env.ref(xmlid)
                if menu.id not in visible:
                    continue
                action = menu.action
                # Read technical metadata only after checking menu visibility.
                model = self.env[action.sudo().res_model]
                count = None
                if model._name.startswith('mk.edu.'):
                    try:
                        count = model.search_count(DOMAINS.get(xmlid, []))
                    except AccessError:
                        continue
                if xmlid in focus:
                    name, search, domain = focus[xmlid]
                    queue.append(dict(label=name, count=model.search_count(domain), action=action.id,
                                      context={f'search_default_{search}': 1}))
                cards.append(dict(key=xmlid, action=action.id, icon=icon, label=label, count=count))
            if cards:
                groups.append(dict(title=title, cards=cards))
        return dict(company=self.env.company.name, groups=groups, queue=queue)



    @api.model
    def timetable(self, date=False, section_id=False):
        if not self.env.user.has_group('mk_edu.group_teacher'):
            raise AccessError(self.env._('هذه اللوحة للعاملين بالمدرسة فقط.'))
        today = fields.Date.context_today(self)
        anchor = fields.Date.to_date(date) if date else today
        start = fields.Date.subtract(anchor, days=(anchor.weekday() + 2) % 7)
        stop = fields.Date.add(start, days=7)
        sections = self.env['mk.edu.section'].search([], order='name, id')
        domain = [('date', '>=', start), ('date', '<', stop)]
        if section_id:
            domain.append(('section_id', '=', int(section_id)))
        days = []
        for offset, label in enumerate(('السبت', 'الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة')):
            day = fields.Date.add(start, days=offset)
            days.append(dict(day=day, label=label, today=day == today))
        slots = {}
        for lesson in self.env['mk.edu.lesson'].search(domain, order='period, date, section_id, id'):
            periods = slots.setdefault(lesson.period, [[] for day in days])
            periods[(lesson.date - start).days].append(dict(
                id=lesson.id, subject=lesson.name, room=lesson.room_id.name,
                teacher=lesson.teacher_id.name, section=lesson.section_id.name,
            ))
        return dict(start=start, prev=fields.Date.subtract(start, days=7), next=stop,
                    days=days, rows=[dict(period=k, cells=v) for k, v in slots.items()],
                    sections=[dict(id=s.id, name=s.name) for s in sections])

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class Student(models.Model):
    _inherit = 'mk.edu.student'

    photo = fields.Image('صورة الطالب', max_width=512, max_height=512)


class Project(models.Model):
    _name = 'mk.edu.project'
    _inherit = 'mk.edu.record'
    _description = 'مشروع التخرج'
    _order = 'due, id'

    name = fields.Char('الموضوع', required=True)
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'قيد الطالب', required=True, check_company=True)
    supervisor_id = fields.Many2one('res.users', 'المشرف', required=True, check_company=True)
    due = fields.Date('موعد المناقشة', required=True)
    state = fields.Selection([('draft', 'مقترح'), ('review', 'للمناقشة'), ('done', 'مكتمل')],
                             string='المرحلة', default='draft', required=True)
    notes = fields.Text('ملاحظات المناقشة')


class Sheet(models.Model):
    _name = 'mk.edu.sheet'
    _inherit = 'mk.edu.record'
    _description = 'نموذج ورقة إجابة'

    name = fields.Char('رمز النموذج', required=True)
    task_id = fields.Many2one('mk.edu.task', 'الاختبار', required=True, check_company=True,
                              domain=[('kind', 'in', ('exam', 'quiz'))])
    questions = fields.Integer('عدد الأسئلة', required=True)
    choices = fields.Selection([('3', '٣ اختيارات'), ('4', '٤ اختيارات'), ('5', '٥ اختيارات')],
                               string='نوع الورقة', required=True, default='4')
    file = fields.Binary('ملف النموذج', attachment=True)
    _positive = models.Constraint('CHECK(questions > 0)', 'حدد عدد الأسئلة.')
    _unique = models.Constraint('UNIQUE(task_id, name)', 'الرمز مستخدم في الاختبار.')

    @api.constrains('task_id')
    def _check_task(self):
        self.task_id.check_access('read')
        if any(task.kind == 'homework' for task in self.task_id):
            raise ValidationError(self.env._('اختر امتحاناً أو اختباراً قصيراً.'))


class Placement(models.Model):
    _name = 'mk.edu.placement'
    _inherit = 'mk.edu.record'
    _description = 'فرصة تدريب'
    _order = 'start desc, id'

    name = fields.Char('الفرصة', required=True)
    partner_id = fields.Many2one('res.partner', 'جهة التدريب', required=True, check_company=True)
    start = fields.Date('بداية التدريب', required=True)
    end = fields.Date('نهاية التدريب', required=True)
    student_ids = fields.Many2many('mk.edu.student', string='المتدربون', check_company=True)
    state = fields.Selection([('draft', 'مسودة'), ('open', 'متاحة'), ('done', 'منتهية')],
                             string='الحالة', required=True, default='draft')
    _dates = models.Constraint('CHECK("end" >= start)', 'راجع نهاية التدريب.')


class Document(models.Model):
    _name = 'mk.edu.document'
    _inherit = 'mk.edu.record'
    _description = 'مستند مدرسي'
    _order = 'write_date desc, id desc'

    name = fields.Char('اسم الوثيقة', required=True)
    folder = fields.Selection([('admission', 'القبول'), ('student', 'شؤون الطلاب'),
                               ('certificate', 'الشهادات'), ('admin', 'الإدارة')],
                              string='المجلد', required=True, default='admission')
    admission_id = fields.Many2one('mk.edu.admission', 'ملف القبول', check_company=True)
    student_id = fields.Many2one('mk.edu.student', 'الطالب', check_company=True)
    file = fields.Binary('المستند', required=True, attachment=True)
    filename = fields.Char('اسم الملف')
    expires = fields.Date('انتهاء الصلاحية')


class Task(models.Model):
    _inherit = 'mk.edu.task'

    submission_ids = fields.One2many('mk.edu.submission', 'task_id', 'الإجابات')
    pending_count = fields.Integer('بانتظار التصحيح', compute='_compute_pending')

    @api.depends('submission_ids.state')
    def _compute_pending(self):
        for task in self:
            task.pending_count = len(task.submission_ids.filtered(lambda sub: sub.state == 'draft'))


class Campus(models.Model):
    _inherit = 'mk.edu.campus'

    section_ids = fields.One2many('mk.edu.section', 'campus_id', 'الشعب')
    room_ids = fields.One2many('mk.edu.room', 'campus_id', 'القاعات والغرف')
    learners = fields.Integer('المقاعد المستخدمة', compute='_compute_learners')

    @api.depends('section_ids.occupied')
    def _compute_learners(self):
        for campus in self:
            campus.learners = sum(campus.section_ids.mapped('occupied'))


class Trip(models.Model):
    _inherit = 'mk.edu.trip'

    passenger_ids = fields.One2many('mk.edu.passenger', 'trip_id', 'الركاب')
    available = fields.Integer('المقاعد الشاغرة', compute='_compute_available')

    @api.depends('capacity', 'passenger_ids')
    def _compute_available(self):
        for trip in self:
            trip.available = trip.capacity - len(trip.passenger_ids)


class Book(models.Model):
    _inherit = 'mk.edu.book'

    loan_ids = fields.One2many('mk.edu.loan', 'book_id', 'حركة الإعارة')
    availability = fields.Char('الإتاحة', compute='_compute_availability')

    @api.depends('loan_ids.state', 'loan_ids.due')
    def _compute_availability(self):
        today = fields.Date.context_today(self)
        for book in self:
            loans = book.loan_ids.filtered(lambda loan: loan.state == 'draft')
            book.availability = 'متأخر' if any(l.due < today for l in loans) else 'معار' if loans else 'متاح'



class Admission(models.Model):
    _inherit = 'mk.edu.admission'

    state = fields.Selection(group_expand=True)

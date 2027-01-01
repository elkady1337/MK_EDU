from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class Delegation(models.Model):
    _name = 'mk.edu.delegation'
    _inherit = 'mk.edu.record'
    _description = 'تفويض أسرة'

    student_id = fields.Many2one('mk.edu.student', 'الطالب', check_company=True, required=True)
    partner_id = fields.Many2one('res.partner', 'صاحب الحساب', check_company=True, required=True)
    role = fields.Selection([('guardian', 'ولي أمر'), ('student', 'حساب الطالب'), ('pickup', 'استلام فقط')],
                            required=True, string='الصلة')
    expires = fields.Date('صالح حتى', required=True)
    collect = fields.Boolean('مفوض بالاستلام')
    active = fields.Boolean('ساري', default=True)
    _rec_name = 'partner_id'
    _unique = models.Constraint('UNIQUE(student_id, partner_id)', 'يوجد تفويض لهذا الحساب.')
    _learner = models.UniqueIndex("(company_id, partner_id) WHERE role = 'student' AND active",
                                  'حساب الطالب مرتبط بملف آخر.')
    _student = models.UniqueIndex("(student_id) WHERE role = 'student' AND active",
                                  'أرشف حساب الطالب القديم أولاً.')
    _pickup = models.Constraint("CHECK(role != 'student' OR NOT collect)", 'لا يفوض الطالب باستلام نفسه.')

    @api.model
    def _my_records(self, learner=False, guardian=False):
        user = self.env.user
        if not user.has_group('base.group_portal'):
            raise AccessError(self.env._('هذه الخدمة لحسابات البوابة.'))
        # Portal accounts have no direct model access. Use only their own exact contact and active school.
        links = self.sudo().with_context(active_test=True).search([
            ('partner_id', '=', user.partner_id.id), ('company_id', '=', self.env.company.id),
            ('expires', '>=', fields.Date.today()), ('active', '=', True),
            ('role', 'in', ['student'] if learner else ['guardian'] if guardian else ['student', 'guardian']),
        ])
        return links.student_id.enrollment_ids.filtered(
            lambda e: e.company_id.id == self.env.company.id and e.state in ('active', 'done'))

    @api.model
    def _linked_record(self, enrollment, guardian=False):
        records = self._my_records(guardian=guardian)
        selected = records.filtered(lambda r: r.id == enrollment and r.state == 'active')
        if not selected:
            raise AccessError(self.env._('القيد غير متاح.'))
        return selected

    @api.model
    def _portal_data(self, role=None, enrollment=None):
        records = self._my_records(learner=role == 'student', guardian=role == 'guardian')
        if enrollment is not None:
            records = records.filtered(lambda r: r.id == enrollment)
        learners = self._my_records(learner=True)
        guardians = self._my_records(guardian=True)
        cards = []
        for record in records:
            section = record.section_id
            domain = [('section_id', '=', section.id), ('company_id', '=', record.company_id.id)]
            # Keep recordsets off the page. Return only the explicitly public fields below.
            resources = record.env['mk.edu.resource'].search(domain + [('published', '=', True)])
            today = fields.Date.today()
            notices = record.env['mk.edu.notice'].search(domain + [
                ('published', '=', True),
                '|', ('date_from', '=', False), ('date_from', '<=', today),
                '|', ('date_to', '=', False), ('date_to', '>=', today),
            ], order='id desc')
            notices = notices._for_viewer(record, record in learners and role != 'guardian',
                                          record in guardians and role != 'student')
            lessons = record.env['mk.edu.lesson'].search(domain + [('date', '>=', today)],
                                                          order='date, period', limit=30)
            tasks = record.env['mk.edu.task'].search(domain, order='due, id')
            submissions = record.env['mk.edu.submission'].search([('enrollment_id', '=', record.id)])
            submitted = {item.task_id.id: item for item in submissions}
            marks = {(g.subject, g.assessment, g.maximum) for g in record.grade_ids}
            work = []
            for task in tasks:
                if not task._available_to(record):
                    continue
                item = submitted.get(task.id)
                marked = (task.subject, task.name, task.maximum) in marks
                state = ('marked' if marked or (item and item.state == 'done') else 'sent' if item else
                         'late' if not task._allows_submission() or task._deadline() < today or record.state != 'active' else 'open')
                work.append({
                    'id': task.id, 'name': task.name, 'subject': task.subject, 'kind': task.kind,
                    'due': task._deadline(), 'instructions': task.instructions, 'state': state,
                    'answer': item._current_answer() if item and record in learners else '',
                    'feedback': item.feedback if item and item.state == 'done' else '',
                    'submit': record in learners and record.state == 'active'
                              and task.kind == 'homework' and task._allows_submission() and (state == 'open' or
                                  (state == 'sent' and item._can_retry())),
                })
            attendance = record.attendance_ids.sorted('date', reverse=True)
            present = len(attendance.filtered(lambda a: a.status in ('present', 'late')))
            tickets = []
            if role == 'guardian':
                requests = record.env['mk.edu.care'].search([
                    ('enrollment_id', '=', record.id), ('requester_id', '=', self.env.user.partner_id.id),
                    ('kind', 'in', ['leave', 'complaint', 'support']),
                ], order='id desc')
                tickets = [(r.date, r.kind, r.state, r.note, r.response if r.state != 'draft' else '')
                           for r in requests]
            trips, meals, stays = [], [], []
            if role == 'guardian':
                rides = record.passenger_ids.sorted(lambda p: p.trip_id.departure, reverse=True)
                trips = [(p.trip_id.name, fields.Datetime.context_timestamp(self, p.trip_id.departure)
                          .strftime('%Y-%m-%d %H:%M %z'), p.seat, p.state) for p in rides[:10]]
                meals = [(m.date, m.product_id.name, m.quantity, m.state)
                         for m in record.meal_ids.sorted('date', reverse=True)[:10]]
                stays = [s.arrival for s in record.stay_ids if s.state == 'draft']
            schedule = []
            bill = None
            if role == 'guardian' and record.student_id.guardian_id == self.env.user.partner_id:
                move = record.invoice_id
                if move.state == 'posted' and move.partner_id == self.env.user.partner_id:
                    terms = move.line_ids.filtered(lambda line: line.display_type == 'payment_term')
                    for line in terms.sorted('date_maturity'):
                        balance = line.amount_residual_currency
                        state = ('paid' if line.currency_id.is_zero(balance) else
                                 'overdue' if line.date_maturity and line.date_maturity < today else 'due')
                        schedule.append((line.date_maturity, line.amount_currency, balance, state))
                    bill = (move.name, move.amount_total, move.amount_residual, move.currency_id.name)
                elif not record.tuition or record.discount == 100:
                    bill = ('', 0, 0, record.currency_id.name)
            cards.append({
                'student': record.student_id.name, 'section': section.display_name, 'id': record.id,
                'trips': trips, 'meals': meals, 'stays': stays,
                'loans': [(loan.book_id.name, loan.due, loan.due < today)
                          for loan in record.loan_ids.filtered(lambda l: l.state == 'draft').sorted('due')],
                'schedule': schedule, 'tickets': tickets,
                'urgent': [w for w in work if w['state'] == 'open' and w['due'] == today],
                'absent_today': any(a.date == today and a.status == 'absent' for a in attendance),
                'attendance': [(a.date, a.status) for a in attendance[:30]],
                'rate': round(100 * present / len(attendance)) if attendance else None,
                'counts': {key: len(attendance.filtered(lambda a: a.status == key))
                           for key in ('present', 'absent', 'late', 'excused')},
                'campus': section.campus_id.name, 'number': record.student_id.number,
                'teacher': section.teacher_id.name, 'active': record.state == 'active', 'bill': bill,
                'notices': [(n.name, n.message) for n in notices],
                **self._notice_details(record, notices),
                'resources': [(r.name, r.url) for r in resources],
                'lessons': [(s.date, s.period, s.name, s.room_id.name) for s in lessons],
                'tasks': work, 'pending': sum(t['kind'] == 'homework' and t['state'] == 'open' for t in work),
                'exams': sum(t['kind'] != 'homework' and t['state'] == 'open' for t in work),
                'sent': sum(t['state'] in ('marked', 'sent') for t in work),
                'published': record.published, 'certificate': record.certificate,
                'grades': [(g.subject, g.assessment, g.final_score, g.maximum)
                           for g in record.grade_ids] if record.published else [],
                'average': round(record.average, 2) if record.published else None,
            })
        return cards

    @api.model
    def _notice_details(self, record, notices):
        return {}

    @api.model
    def _family_request(self, enrollment, kind, day, note):
        record = self._linked_record(enrollment, guardian=True)
        record.lock_for_update()
        if kind not in ('leave', 'complaint', 'support') or not note.strip() or len(note) > 1500:
            return 'invalid'
        try:
            date = fields.Date.to_date(day) if len(day) == 10 else None
        except ValueError:
            return 'invalid'
        if not date or not record.year_id.date_start <= date <= record.year_id.date_end:
            return 'date'
        care = record.env['mk.edu.care']
        if kind == 'leave':
            if record.attendance_ids.filtered(lambda a: a.date == date and a.status != 'absent'):
                return 'conflict'
            if care.search_count([('enrollment_id', '=', record.id), ('kind', '=', kind),
                                  ('date', '=', date), ('state', '=', 'draft')]):
                return 'duplicate'
        care.create({'enrollment_id': record.id, 'company_id': record.company_id.id,
                     'kind': kind, 'date': date, 'note': note.strip(),
                     'requester_id': self.env.user.partner_id.id})
        return 'sent'

    @api.model
    def _submit(self, enrollment, task, answer):
        record = self._my_records(learner=True).filtered(lambda r: r.id == enrollment and r.state == 'active')
        if not record or not answer.strip() or len(answer) > 8000:
            raise AccessError(self.env._('طلب غير صالح.'))
        assignment = record.env['mk.edu.task'].search([
            ('id', '=', task), ('section_id', '=', record.section_id.id),
            ('kind', '=', 'homework'),
        ])
        if assignment:
            assignment.lock_for_update()
        if (not assignment or assignment._deadline() < fields.Date.today()
                or not assignment._available_to(record) or not assignment._allows_submission()):
            raise AccessError(self.env._('التكليف غير متاح.'))
        record.lock_for_update()
        submissions = record.env['mk.edu.submission']
        existing = submissions.search([('enrollment_id', '=', record.id), ('task_id', '=', task)])
        if existing:
            existing._resubmit(answer.strip())
        else:
            submissions.create({'enrollment_id': record.id, 'task_id': task, 'answer': answer.strip(),
                                'company_id': record.company_id.id})


class Student(models.Model):
    _inherit = 'mk.edu.student'

    def _can_collect(self, partner):
        return bool(partner and self.env['mk.edu.delegation'].search_count([
            ('student_id', '=', self.id), ('partner_id', '=', partner.id), ('collect', '=', True),
            ('active', '=', True), ('expires', '>=', fields.Date.today()),
        ]))


class Notice(models.Model):
    _name = 'mk.edu.notice'
    _inherit = 'mk.edu.record'
    _description = 'تعميم'

    def _for_viewer(self, enrollment, learner, guardian):
        return self
    _fixed_fields = {'company_id', 'section_id'}

    name = fields.Char('الموضوع', required=True)
    message = fields.Text('النص', required=True)
    section_id = fields.Many2one('mk.edu.section', 'الشعبة', check_company=True, required=True)
    published = fields.Boolean('منشور')
    date_from = fields.Date('بداية العرض')
    date_to = fields.Date('نهاية العرض')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_from and rec.date_to and rec.date_from > rec.date_to:
                raise ValidationError(self.env._('تاريخ نهاية العرض يسبق البداية.'))


class Care(models.Model):
    _name = 'mk.edu.care'
    _inherit = 'mk.edu.service'
    _description = 'متابعة طلابية'

    kind = fields.Selection([
        ('conduct', 'سلوك'), ('achievement', 'تكريم'), ('activity', 'نشاط'), ('skill', 'مهارة'),
        ('leave', 'إجازة'), ('complaint', 'شكوى'), ('support', 'خطة دعم'), ('property', 'عهدة'),
    ], string='نوع المتابعة', required=True)
    date = fields.Date('التاريخ', required=True, default=fields.Date.context_today)
    requester_id = fields.Many2one('res.partner', 'مقدم الطلب', readonly=True, copy=False, check_company=True)
    note = fields.Text('التفاصيل', required=True)
    response = fields.Text('الإجراء والنتيجة')
    state = fields.Selection([('draft', 'مفتوح'), ('done', 'معتمد'), ('rejected', 'مرفوض')],
                             string='الحالة', required=True, default='draft', readonly=True)

    _open_leave = models.UniqueIndex(
        "(enrollment_id, date) WHERE requester_id IS NOT NULL AND kind = 'leave' AND state = 'draft'",
        'يوجد طلب إجازة مفتوح لنفس اليوم.')

    def write(self, vals):
        self.check_access('write')
        if 'requester_id' in vals or (set(vals) & {'kind', 'date', 'note'} and self.mapped('requester_id')):
            raise ValidationError(self.env._('لا يمكن تغيير بيانات طلب الأسرة. سجّل القرار في الرد.'))
        return super().write(vals)

    def _decide(self, status):
        self._require('draft')
        self._active(self.date)
        if not (self.response or '').strip():
            raise ValidationError(self.env._('سجل الإجراء أولاً.'))
        if self.kind == 'leave' and status == 'done':
            attendance = self.env['mk.edu.attendance']
            current = attendance.search([('enrollment_id', '=', self.enrollment_id.id), ('date', '=', self.date)])
            if current:
                if current.status != 'absent':
                    raise ValidationError(self.env._('راجع الحضور قبل اعتماد الإجازة.'))
                current.write({'status': 'excused'})
            else:
                attendance.create({'enrollment_id': self.enrollment_id.id, 'date': self.date,
                                   'status': 'excused', 'company_id': self.company_id.id})
        self._transition(state=status)

    def action_approve(self):
        self._decide('done')

    def action_reject(self):
        self._decide('rejected')


class Clinic(models.Model):
    _name = 'mk.edu.clinic'
    _inherit = 'mk.edu.workflow'
    _description = 'زيارة العيادة'
    _rec_name = 'student_id'

    student_id = fields.Many2one('mk.edu.student', 'الطالب', required=True, check_company=True)
    date = fields.Date('تاريخ الزيارة', required=True, default=fields.Date.context_today)
    note = fields.Text('ملاحظات طبية', required=True)
    followup = fields.Text('المتابعة')
    state = fields.Selection([('draft', 'مفتوحة'), ('done', 'مغلقة')], required=True, readonly=True,
                             string='الحالة', default='draft')

    def action_close(self):
        self._require('draft')
        if not self.followup:
            raise ValidationError(self.env._('سجل المتابعة.'))
        self._transition(state='done')


class SchoolQuality(models.Model):
    _name = 'mk.edu.quality'
    _inherit = 'mk.edu.workflow'
    _description = 'متابعة الجودة والاعتماد'
    _controlled = {'state': 'draft', 'reviewer_id': False, 'review_date': False}

    name = fields.Char('معيار المراجعة', required=True)
    campus_id = fields.Many2one('mk.edu.campus', 'الفرع', check_company=True, required=True)
    year_id = fields.Many2one('mk.edu.year', 'السنة', check_company=True, required=True)
    responsible_id = fields.Many2one('res.users', 'المسؤول', check_company=True, required=True)
    due = fields.Date('موعد المراجعة', required=True)
    evidence = fields.Binary('دليل التنفيذ', attachment=True)
    finding = fields.Text('نتيجة المراجعة')
    correction = fields.Text('الإجراء التصحيحي')
    reviewer_id = fields.Many2one('res.users', 'المراجع', readonly=True)
    review_date = fields.Date('تاريخ الاعتماد', readonly=True)
    state = fields.Selection([('draft', 'قيد الإعداد'), ('review', 'للمراجعة'),
                              ('revise', 'إعادة للعمل'), ('done', 'معتمد')],
                             default='draft', required=True, readonly=True, string='الحالة')

    def write(self, vals):
        if {'responsible_id', 'year_id', 'campus_id', 'name'} & vals.keys() and any(r.state != 'draft' for r in self):
            raise ValidationError(self.env._('لا يمكن تغيير هوية المراجعة بعد الإرسال.'))
        return super().write(vals)

    def action_submit(self):
        self._require('draft', 'revise')
        if not self.evidence or (self.state == 'revise' and not self.correction):
            raise ValidationError(self.env._('أرفق الدليل واستكمل الإجراء التصحيحي عند الإعادة.'))
        self._transition(state='review')

    def _review(self):
        self._require('review')
        if self.responsible_id == self.env.user or not self.finding or not self.evidence:
            raise ValidationError(self.env._('يلزم دليل ونتيجة ومراجع غير المسؤول عن التنفيذ.'))

    def action_revise(self):
        self._review()
        self._transition(state='revise')

    def action_sign(self):
        self._review()
        self._transition(state='done', review_date=fields.Date.today(), reviewer_id=self.env.uid)


class SchoolInquiry(models.Model):
    _name = 'mk.edu.inquiry'
    _inherit = 'mk.edu.record'
    _description = 'استفسار قبول'
    _order = 'id desc'

    name = fields.Char('ولي الأمر', required=True)
    phone = fields.Char('رقم التواصل', required=True)
    stage = fields.Selection([('primary', 'الابتدائية'), ('middle', 'الإعدادية'),
                              ('secondary', 'الثانوية')], required=True, string='المرحلة')
    handled = fields.Boolean('تم التواصل')

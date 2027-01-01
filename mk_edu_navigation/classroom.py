import re
from datetime import timedelta

from odoo import Command, api, fields, http, models
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request


def _meet_url(value):
    if not re.fullmatch(r'https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}', value or ''):
        raise ValidationError('استخدم رابط Google Meet المباشر دون معاملات إضافية.')
    return value


class Lesson(models.Model):
    _inherit = 'mk.edu.lesson'

    live_ids = fields.One2many('mk.edu.live', 'lesson_id', string='لقاءات الحصة', readonly=True)

    live_provider = fields.Selection([('discuss', 'أودو'), ('meet', 'Google Meet')],
                                     string='منصة اللقاء', required=True, default='discuss', copy=False)
    meet_url = fields.Char('رابط Meet جاهز', copy=False, groups='mk_edu.group_manager,mk_edu.group_teacher')
    meet_event_id = fields.Many2one('calendar.event', string='موعد تقويم المدرس', readonly=True, copy=False,
                                    ondelete='set null', groups='mk_edu.group_manager,mk_edu.group_teacher')

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, meet_event_id=False) for vals in vals_list])

    @api.constrains('meet_url', 'live_provider')
    def _check_meet_link(self):
        for lesson in self:
            if lesson.meet_url:
                _meet_url(lesson.meet_url)
                if lesson.live_provider != 'meet':
                    raise ValidationError(self.env._('امسح رابط Meet قبل اختيار أودو.'))

    def action_plan_meet(self):
        self._authorize_host()
        self.lock_for_update()
        if self.teacher_id != self.env.user or self.live_provider != 'meet' or self.meet_url:
            raise ValidationError(self.env._('التخطيط متاح لمدرس الحصة دون رابط جاهز.'))
        if not self.meet_event_id:
            if not self.live_start or self.live_start + timedelta(minutes=self.live_duration) <= fields.Datetime.now():
                raise ValidationError(self.env._('حدّد موعدًا ساريًا للقاء.'))
            if not self.env.user.is_google_calendar_synced() or self.env['ir.config_parameter'].sudo().get_bool(
                    'google_calendar.disable_auto_videocall_link'):
                raise ValidationError(self.env._('اربط تقويم Google وفعّل إنشاء روابط الاجتماعات التلقائية أولًا.'))
            # No roster or school notes go to the calendar. Only the organizer is invited.
            event = self.env['calendar.event'].with_context({}, dont_notify=True).create({
                'name': self.live_subject or 'حصة مرئية', 'start': self.live_start,
                'stop': self.live_start + timedelta(minutes=self.live_duration),
                'privacy': 'private', 'user_id': self.env.uid, 'videocall_location': False,
                'partner_ids': [Command.set(self.env.user.partner_id.ids)],
            })
            super(Lesson, self.sudo().with_context({})).write({'meet_event_id': event.id})
        return dict(type='ir.actions.act_window', res_model='calendar.event', res_id=self.meet_event_id.id,
                    views=[(False, 'form')], target='current')

    def _meeting_target(self):
        if self.live_provider != 'meet':
            return False
        if self.meet_url:
            return _meet_url(self.meet_url)
        event = self.meet_event_id
        if not event or not event.active or event.user_id != self.teacher_id or event.start != self.live_start or (
                event.stop != self.live_start + timedelta(minutes=self.live_duration)):
            raise ValidationError(self.env._('راجع موعد التقويم والمدرس أو أدخل رابطًا جاهزًا.'))
        if not event.videocall_location:
            raise ValidationError(self.env._('رابط Meet لم يصل بعد. راجع مزامنة تقويم Google.'))
        return _meet_url(event.videocall_location)

    live_subject = fields.Char('موضوع اللقاء')
    live_start = fields.Datetime('موعد اللقاء')
    live_duration = fields.Integer('المدة بالدقائق', required=True, default=120)
    live_notes = fields.Text('تعليمات للطلاب')
    _positive_duration = models.Constraint('CHECK(live_duration > 0)', 'حدد مدة موجبة.')

    @api.constrains('live_start', 'date')
    def _live_date(self):
        for lesson in self:
            if lesson.live_start and fields.Datetime.context_timestamp(lesson, lesson.live_start).date() != lesson.date:
                raise ValidationError(self.env._('حدّد موعدًا في يوم الحصة.'))

    def write(self, vals):
        if 'meet_event_id' in vals:
            raise ValidationError(self.env._('استخدم زر التخطيط في التقويم.'))
        if {'live_provider', 'meet_url', 'live_start', 'live_subject', 'live_duration', 'live_notes'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            if self.live_ids.filtered(lambda r: not r.ended):
                raise ValidationError(self.env._('أنهِ اللقاء الحالي قبل تغيير بياناته.'))
        return super().write(vals)

    has_live = fields.Boolean(compute='_has_live')

    @api.depends('live_ids.ended')
    def _has_live(self):
        for lesson in self:
            lesson.has_live = any(not room.ended and room.expires > fields.Datetime.now() for room in lesson.live_ids)

    def _authorize_host(self):
        self.ensure_one()
        self.check_access('read')
        if self.company_id != self.env.company or not (self.env.user.has_group('mk_edu.group_manager')
                or (self.env.user.has_group('mk_edu.group_teacher') and self.teacher_id == self.env.user)):
            raise AccessError(self.env._('هذه الحصة غير متاحة.'))

    def action_live(self):
        self._authorize_host()
        self.lock_for_update()
        if self.date != fields.Date.context_today(self):
            raise ValidationError(self.env._('يفتح اللقاء في يوم الحصة.'))
        now = fields.Datetime.now()
        finish = (self.live_start or now) + timedelta(minutes=self.live_duration)
        if self.live_start and not self.live_start <= now < finish:
            raise ValidationError(self.env._('اللقاء خارج موعده المحدد.'))
        room = self.live_ids.filtered(lambda r: not r.ended)
        if room and room.expires <= fields.Datetime.now():
            room._finish()
            room = False
        if not room:
            target = self._meeting_target()
            channel = not target and self.env['discuss.channel']._create_group(
                self.env.user, default_display_mode='video_full_screen', name=self.live_subject or self.name)
            # Live records have no direct create/write ACL. The checked lesson fixes every value.
            room = self.env['mk.edu.live'].sudo().with_context({}).create(dict(lesson_id=self.id, channel_id=channel.id if channel else False, meet_target=target,
                company_id=self.company_id.id, host_id=self.env.uid, expires=finish, started=now,
                topic=self.live_subject or self.name))
        return room._enter(self.env.user)

    def action_end_live(self):
        self._authorize_host()
        self.lock_for_update()
        for room in self.live_ids.filtered(lambda r: not r.ended):
            room._finish()
        return {'type': 'ir.actions.client', 'tag': 'reload'}


class Live(models.Model):
    _name = 'mk.edu.live'
    _inherit = 'mk.edu.record'
    _description = 'اجتماع مرئي للحصة'
    _order = 'started desc'
    _rec_name = 'lesson_id'

    lesson_id = fields.Many2one('mk.edu.lesson', 'الحصة', required=True, check_company=True, ondelete='restrict')
    host_id = fields.Many2one('res.users', 'من بدأ اللقاء', required=True, check_company=True)
    topic = fields.Char('الموضوع', required=True)
    channel_id = fields.Many2one('discuss.channel', ondelete='restrict', groups='base.group_system')
    meet_target = fields.Char(groups='base.group_system', copy=False)
    _one_platform = models.Constraint('CHECK((channel_id IS NULL) <> (meet_target IS NULL))', 'اختر منصة واحدة.')
    started = fields.Datetime('البداية', default=fields.Datetime.now, required=True)
    expires = fields.Datetime('الإغلاق التلقائي', default=lambda self: fields.Datetime.now() + timedelta(hours=2),
                              required=True)
    ended = fields.Datetime('النهاية')
    joined_ids = fields.Many2many('mk.edu.enrollment', string='طلاب فتحوا الغرفة', check_company=True)
    _single = models.UniqueIndex('(lesson_id) WHERE ended IS NULL', 'يوجد اجتماع قائم لهذه الحصة.')

    def _enter(self, user, enrollment=None):
        self.ensure_one()
        room = self.sudo()
        room.lock_for_update()
        if room.ended or fields.Datetime.now() >= room.expires:
            raise AccessError(self.env._('انتهى الاجتماع.'))
        if enrollment:
            room.write({'joined_ids': [Command.link(enrollment.id)]})
        if room.meet_target:
            return dict(type='ir.actions.act_url', url=_meet_url(room.meet_target), target='new')
        channel = room.channel_id
        if user.partner_id.id not in channel.channel_member_ids.partner_id.ids:
            channel._add_members(users=user.sudo(), post_joined_message=False)
        return dict(type='ir.actions.act_url', url=f'/discuss/channel/{channel.id}?fullscreen=1', target='new')

    def _finish(self):
        room = self.sudo()
        room.lock_for_update()
        if not room.ended:
            room.write({'ended': fields.Datetime.now()})
            room.channel_id.channel_member_ids.unlink()

    @api.model
    def _expire_rooms(self):
        for room in self.search([('ended', '=', False)]):
            if room.expires <= fields.Datetime.now():
                room._finish()
            else:
                room._clean_members()

    def _clean_members(self):
        for room in self.sudo():
            room.lock_for_update()
            room.channel_id.channel_member_ids.filtered(
                lambda member: not member.partner_id or not room._may_join(member.partner_id)).unlink()


class Member(models.Model):
    _inherit = 'discuss.channel.member'

    @api.constrains('channel_id', 'partner_id', 'guest_id')
    def _classroom_only(self):
        # Do not let a forwarded Discuss invite add a guest to a school room.
        for member in self.sudo():
            room = self.env['mk.edu.live'].sudo().search([('channel_id', '=', member.channel_id.id)], limit=1)
            if not room:
                continue
            partner = member.partner_id
            if (not partner or room.ended or room.expires <= fields.Datetime.now()
                    or not room._may_join(partner)):
                raise AccessError(self.env._('انضم عبر حساب المدرسة المصرح به.'))


class RoomAccess(models.Model):
    _inherit = 'mk.edu.live'

    def _may_join(self, partner):
        if partner in (self.host_id.partner_id, self.lesson_id.teacher_id.partner_id):
            return True
        return bool(self.env['mk.edu.delegation'].search_count([
            ('partner_id', '=', partner.id), ('role', '=', 'student'), ('active', '=', True),
            ('expires', '>=', fields.Date.today()), ('company_id', '=', self.company_id.id),
            ('student_id', 'in', self.joined_ids.filtered(lambda r: r.state == 'active').student_id.ids)
        ], limit=1))


class Family(models.Model):
    _inherit = 'mk.edu.delegation'

    def write(self, vals):
        self.check_access('write')
        students = self.filtered(lambda link: link.role == 'student').student_id
        result = super().write(vals)
        if students:
            self.env['mk.edu.live'].sudo().search([
                ('ended', '=', False), ('joined_ids.student_id', 'in', students.ids)
            ])._clean_members()
        return result

    @api.model
    def _portal_data(self, role=None, enrollment=None):
        cards = super()._portal_data(role, enrollment)
        learners = self._my_records(learner=True) if role == 'student' else self.env['mk.edu.enrollment']
        for card in cards:
            card['rooms'] = []
            # Only signed rows of this specific delegated student. Never return committee notes.
            card['exam_attendance'] = [
                (line.task_id.name, line.date, dict(MARKS)[line.status])
                for line in self.env['mk.edu.exam.mark'].sudo().search([
                    ('company_id', '=', self.env.company.id), ('enrollment_id', '=', card['id']),
                    ('task_id.signed_at', '!=', False)], order='date desc, id desc')]
            reg = learners.filtered(lambda e: e.id == card['id'] and e.state == 'active')
            if reg:
                card['rooms'] = [(room.id, room.topic, room.lesson_id.period, room.lesson_id.live_notes)
                    for room in reg.env['mk.edu.live'].search([('company_id', '=', self.env.company.id),
                        ('lesson_id.section_id', '=', reg.section_id.id), ('ended', '=', False),
                        ('expires', '>', fields.Datetime.now())])]
        return cards

    @api.model
    def _join_school(self, room_id, enrollment):
        reg = self._my_records(learner=True).filtered(lambda e: e.state == 'active' and e.id == enrollment)
        if not reg:
            raise AccessError(self.env._('القيد غير متاح.'))
        room = reg.env['mk.edu.live'].search([('id', '=', room_id), ('company_id', '=', self.env.company.id),
                                             ('lesson_id.section_id', '=', reg.section_id.id)], limit=1)
        if not room:
            raise AccessError(self.env._('غرفة غير متاحة.'))
        return room._enter(self.env.user, reg)


class LiveController(http.Controller):
    @http.route('/my/school/live/<int:room>/<int:reg>', type='http', auth='user', methods=['POST'], website=True)
    def join(self, room, reg, **kw):
        try:
            url = request.env['mk.edu.delegation']._join_school(room, reg)['url']
            return request.redirect(url, local=not url.startswith('https://meet.google.com/'))
        except AccessError:
            raise request.not_found() from None

    @http.route('/my/teacher/live/<int:lesson>', type='http', auth='user', methods=['POST'], website=True)
    def launch(self, lesson, close='', **kw):
        try:
            record = request.env['mk.edu.lesson'].search([('id', '=', lesson)], limit=1)
            if not record:
                raise request.not_found()
            if close == '1':
                record.action_end_live()
                return request.redirect('/my/teacher?section=%s#periods' % record.section_id.id)
            url = record.action_live()['url']
            return request.redirect(url, local=not url.startswith('https://meet.google.com/'))
        except (AccessError, ValidationError):
            raise request.not_found() from None


class ExamTask(models.Model):
    _inherit = 'mk.edu.task'

    exam_rows = fields.One2many('mk.edu.exam.mark', 'task_id', string='محضر الحضور', copy=False)
    signed_by = fields.Many2one('res.users', 'اعتمد المحضر', readonly=True, copy=False)
    signed_at = fields.Datetime('وقت الاعتماد', readonly=True, copy=False)
    exam_notes = fields.Text('ملاحظات اللجنة', copy=False)
    roll_summary = fields.Char('ملخص الحضور', compute='_roll_summary')

    @api.depends('exam_rows.status')
    def _roll_summary(self):
        for task in self:
            values = task.exam_rows.mapped('status')
            task.roll_summary = ' · '.join(f'{label} {values.count(key)}' for key, label in MARKS)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, signed_by=False, signed_at=False) for vals in vals_list])

    def write(self, vals):
        if {'signed_by', 'signed_at'} & vals.keys():
            raise ValidationError(self.env._('استخدم إجراء اعتماد المحضر.'))
        if {'exam_notes', 'venue_id', 'exam_start', 'exam_end', 'exam_session_id', 'exam_code', 'reviewer_id'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(self.mapped('signed_at')):
                raise ValidationError(self.env._('المحضر معتمد.'))
        return super().write(vals)

    def _mark_choices(self):
        return MARKS

    def _exam_roster(self):
        self.ensure_one()
        self.check_access('write')
        self.lock_for_update()
        if self.kind != 'exam' or self.company_id != self.env.company or self.signed_at:
            raise ValidationError(self.env._('اختر امتحانًا غير معتمد في المدرسة الحالية.'))
        return self.env['mk.edu.enrollment'].search(self._roster_domain())

    def action_prepare_exam(self):
        roster = self._exam_roster()
        if not roster:
            raise ValidationError(self.env._('لا يوجد طلاب نشطون.'))
        rows = self.exam_rows
        removed = rows.filtered(lambda r: r.enrollment_id not in roster)
        if any(row.status != 'pending' or row.note for row in removed):
            raise ValidationError(self.env._('يوجد طالب غير نشط له تسجيل. راجع اللجنة قبل تحديث الكشف.'))
        missing = roster - rows.enrollment_id
        removed.sudo().unlink()
        # The server decides membership. No arbitrary create/unlink rights on attendance rows.
        self.env['mk.edu.exam.mark'].sudo().with_context({}).create([
            dict(task_id=self.id, enrollment_id=reg.id, company_id=self.company_id.id, seat=reg.seat)
            for reg in missing])
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_print_minutes(self):
        self.ensure_one()
        self.check_access('read')
        if self.kind != 'exam' or not self.exam_rows:
            raise ValidationError(self.env._('جهّز كشف الامتحان أولًا.'))
        return self.env.ref('mk_edu_navigation.report_minutes').report_action(self)

    def action_sign_exam(self):
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('اعتماد المحضر لإدارة المدرسة.'))
        roster = self._exam_roster()
        if not roster or set(self.exam_rows.enrollment_id.ids) != set(roster.ids):
            raise ValidationError(self.env._('حدّث المحضر لمطابقة المقيدين.'))
        if self.due > fields.Date.context_today(self) or any(row.status == 'pending' for row in self.exam_rows):
            raise ValidationError(self.env._('راجع التاريخ واستكمل جميع الحالات قبل الاعتماد.'))
        super().write({'signed_by': self.env.uid, 'signed_at': fields.Datetime.now()})
        return {'type': 'ir.actions.client', 'tag': 'reload'}


MARKS = [('pending', 'لم يسجل'), ('present', 'حاضر'), ('absent', 'غائب'),
         ('late', 'متأخر'), ('excused', 'بعذر')]


class ExamMark(models.Model):
    _name = 'mk.edu.exam.mark'
    _inherit = 'mk.edu.record'
    _description = 'حضور امتحان'
    _rec_name = 'enrollment_id'
    _order = 'seat, id'

    task_id = fields.Many2one('mk.edu.task', 'الامتحان', required=True, check_company=True, ondelete='restrict')
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'قيد الطالب', required=True,
                                    check_company=True, ondelete='restrict')
    venue_id = fields.Many2one(related='task_id.venue_id', string='القاعة')
    score_display = fields.Char('الدرجة المعتمدة', compute='_read_grade')
    result = fields.Char('وفق حد النجاح', compute='_read_grade')

    @api.depends_context('uid', 'company')
    @api.depends('task_id.pass_score', 'enrollment_id.grade_ids.final_score', 'task_id.maximum')
    def _read_grade(self):
        for task, rows in self.grouped('task_id').items():
            grades = self.env['mk.edu.grade'].search(task._grading_domain() + [
                ('company_id', '=', task.company_id.id), ('enrollment_id', 'in', rows.enrollment_id.ids)])
            values = {grade.enrollment_id.id: grade.final_score for grade in grades}
            for row in rows:
                score = values.get(row.enrollment_id.id)
                row.score_display = 'لم ترصد' if score is None else f'{score:g} / {task.maximum:g}'
                row.result = ('—' if score is None or not task.pass_score else
                              'اجتاز' if score >= task.pass_score else 'دون الحد')

    locked = fields.Datetime(related='task_id.signed_at')
    seat = fields.Integer('المقعد')
    status = fields.Selection(MARKS, string='الحالة', required=True, default='pending')
    note = fields.Char('ملاحظة')
    section_id = fields.Many2one(related='task_id.section_id', string='الشعبة', store=True)
    date = fields.Date(related='task_id.due', string='التاريخ', store=True)
    _unique = models.Constraint('UNIQUE(task_id, enrollment_id)', 'الطالب في الكشف بالفعل.')

    def write(self, vals):
        self.check_access('write')
        if vals.keys() - {'status', 'note'}:
            raise ValidationError(self.env._('يمكن تعديل الحالة والملاحظة فقط.'))
        for exam in self.task_id.sorted('id'):
            roster = exam._exam_roster()
            if exam.due > fields.Date.context_today(exam) or self.filtered(
                    lambda r: r.task_id == exam and r.enrollment_id not in roster):
                raise ValidationError(self.env._('راجع تاريخ الامتحان وحالة القيد.'))
        return super().write(vals)

    @api.constrains('status', 'note')
    def _excuse(self):
        if any(r.status == 'excused' and not (r.note or '').strip() for r in self):
            raise ValidationError(self.env._('اكتب سبب الغياب بعذر.'))


class ExamSection(models.Model):
    _inherit = 'mk.edu.section'

    def _exam_day(self, day):
        self.ensure_one()
        self.check_access('read')
        return self.env['mk.edu.task'].search([('section_id', '=', self.id), ('company_id', '=', self.env.company.id),
                                               ('kind', '=', 'exam'), ('due', '=', day)])


class ExamPortal(http.Controller):
    @http.route('/my/teacher/exam/<int:task>', type='http', auth='user', methods=['POST'], website=True,
                csrf=True, sitemap=False)
    def save_minutes(self, task, prepare='', **kw):
        env = request.env
        if not env.user.has_group('mk_edu.group_teacher'):
            raise request.not_found()
        exam = env['mk.edu.task'].search([('id', '=', task), ('section_id.teacher_id', '=', env.uid),
            ('company_id', '=', env.company.id), ('kind', '=', 'exam')], limit=1)
        if not exam or exam.due > fields.Date.context_today(exam):
            raise request.not_found()
        try:
            with env.cr.savepoint():
                if prepare == '1':
                    exam.action_prepare_exam()
                else:
                    roster = exam._exam_roster()
                    rows = exam.exam_rows
                    if (not rows or set(roster.ids) != set(rows.enrollment_id.ids) or
                            {key for key in kw if key.startswith('status_')} != {f'status_{r.id}' for r in rows}):
                        raise ValidationError(env._('حدّث المحضر ثم أعد المحاولة.'))
                    for row in rows:
                        value = kw.get(f'status_{row.id}')
                        note = kw.get(f'note_{row.id}', '').strip()
                        if value not in dict(MARKS) or len(note) > 250:
                            raise ValidationError(env._('راجع الحالة وطول الملاحظة.'))
                        if value != row.status or note != (row.note or ''):
                            row.write({'status': value, 'note': note})
        except (ValidationError, AccessError) as exc:
            return request.make_response(str(exc), headers=[('Content-Type', 'text/plain; charset=utf-8')], status=400)
        return request.redirect(f'/my/teacher?section={exam.section_id.id}&day={exam.due}#exam-{exam.id}')

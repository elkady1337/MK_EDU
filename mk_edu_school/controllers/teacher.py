from datetime import date, timedelta
from math import isfinite
from urllib.parse import urlencode

from psycopg2.errors import UniqueViolation
from werkzeug.exceptions import Forbidden, NotFound

from odoo import fields, http
from odoo.exceptions import ValidationError
from odoo.http import request


STATUS = {'present': 'حاضر', 'absent': 'غائب', 'late': 'متأخر', 'excused': 'بعذر'}
KINDS = {'homework': 'واجب', 'quiz': 'اختبار قصير', 'exam': 'امتحان'}


def _id(value):
    if not isinstance(value, str) or not value.isdecimal() or len(value) > 9:
        raise NotFound()
    return int(value)


def _date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValidationError('اختر تاريخًا صحيحًا.') from None


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError('أدخل قيمة رقمية صحيحة.') from None
    if not isfinite(number) or number < 0:
        raise ValidationError('أدخل قيمة رقمية غير سالبة.')
    return number


class TeacherPortal(http.Controller):

    def _classes(self):
        env = request.env
        if not env.user.has_group('mk_edu.group_teacher'):
            raise Forbidden()
        return env['mk.edu.section'].search([
            ('teacher_id', '=', env.uid), ('company_id', '=', env.company.id),
        ]).sorted(lambda item: (-item.year_id.date_start.toordinal(), item.name, item.id))

    def _select(self, sections, key):
        selected = sections.browse(_id(key))
        if selected not in sections:
            raise NotFound()
        return selected

    def _render(self, **data):
        response = request.render('mk_edu_school.teacher_dashboard', {
            'title': 'بوابة المدرس', 'public_page': False, 'statuses': STATUS,
            'kinds': KINDS, 'today': fields.Date.today(), 'error': '', **data,
        })
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response

    @http.route('/my/teacher', type='http', auth='user', website=True, methods=['GET'], sitemap=False)
    def dashboard(self, section='', day='', **kw):
        classes = self._classes()
        if not classes:
            return self._render(classes=classes)
        selected = self._select(classes, section) if section else classes[0]
        today = fields.Date.today()
        try:
            target = _date(day) if day else min(max(today, selected.year_id.date_start), selected.year_id.date_end)
        except ValidationError:
            raise NotFound() from None
        if not selected.year_id.date_start <= target <= selected.year_id.date_end:
            raise NotFound()
        week = target - timedelta(days=(target.weekday() + 1) % 7)
        env = request.env
        lessons = env['mk.edu.lesson'].search([
            ('section_id', 'in', classes.ids), ('date', '>=', week),
            ('date', '<', week + timedelta(days=7)),
        ], order='date, period, id')
        roster = selected.enrollment_ids.filtered(lambda e: e.state == 'active').sorted('seat')
        attendance = env['mk.edu.attendance'].search([
            ('enrollment_id', 'in', roster.ids), ('date', '=', target),
        ])
        tasks = selected.task_ids.sorted(lambda t: (t.due, t.id), reverse=True)
        submissions = env['mk.edu.submission'].search([
            ('enrollment_id', 'in', roster.ids), ('task_id', 'in', tasks.ids),
        ], order='id desc')
        grades = selected.enrollment_ids.grade_ids
        waiting = {}
        for item in submissions.filtered(lambda sub: sub.state == 'draft'):
            waiting.setdefault(item.task_id.id, []).append(item.id)
        return self._render(
            classes=classes, selected=selected, target=target, lessons=lessons, week=week,
            end_week=week + timedelta(days=6), roster=roster, tasks=tasks,
            entries={a.enrollment_id.id: a.status for a in attendance},
            pending=submissions.filtered(lambda item: item.state == 'draft'),
            waiting=waiting, received={(s.enrollment_id.id, s.task_id.id) for s in submissions},
            corrected=set(submissions.filtered(lambda sub: sub.state == 'done').task_id.ids),
            grades=grades, marked={(g.enrollment_id.id, g.subject, g.assessment) for g in grades},
            locked=bool(selected.enrollment_ids.filtered(lambda r: r.state == 'done')),
        )

    @http.route('/my/teacher/<string:operation>', type='http', auth='user', website=True,
                methods=['POST'], csrf=True, sitemap=False)
    def save(self, operation, section='', day='', **values):
        handlers = {'attendance': self._attendance, 'task': self._task,
                    'mark': self._mark, 'grade': self._grade}
        if operation not in handlers:
            raise NotFound()
        classes = self._classes()
        selected = self._select(classes, section)
        selected.lock_for_update(allow_referencing=True)
        if selected.teacher_id != request.env.user:
            raise Forbidden()
        query = {'section': selected.id}
        try:
            with request.env.cr.savepoint():
                if day:
                    target = _date(day)
                    if not selected.year_id.date_start <= target <= selected.year_id.date_end:
                        raise ValidationError('التاريخ خارج العام الدراسي.')
                    query['day'] = target.isoformat()
                handlers[operation](selected, day, values)
        except (ValidationError, UniqueViolation) as exc:
            message = str(exc) if isinstance(exc, ValidationError) else 'السجل موجود بالفعل. راجع البيانات قبل المحاولة.'
            response = self._render(classes=classes, error=message, selected=selected)
            response.status_code = 400
            return response
        return request.redirect('/my/teacher?' + urlencode(query) + '#' + operation)

    def _attendance(self, section, day, values):
        target = _date(day)
        if target > fields.Date.today():
            raise ValidationError('لا يمكن تسجيل الحضور ليوم قادم.')
        roster = section.enrollment_ids.filtered(lambda e: e.state == 'active')
        keys = {f'status_{e.id}' for e in roster}
        if not roster or keys != {k for k in values if k.startswith('status_')}:
            raise ValidationError('تغيّر كشف الطلاب. أعد فتح الشعبة قبل الحفظ.')
        roster.lock_for_update(allow_referencing=True)
        model = request.env['mk.edu.attendance']
        existing = {a.enrollment_id.id: a for a in model.search([
            ('enrollment_id', 'in', roster.ids), ('date', '=', target),
        ])}
        new = []
        for record in roster:
            status = values[f'status_{record.id}']
            if status not in STATUS:
                raise ValidationError('حدّد حالة كل طالب.')
            if record.id in existing:
                if existing[record.id].status != status:
                    existing[record.id].write({'status': status})
            else:
                new.append({'enrollment_id': record.id, 'date': target, 'status': status})
        if new:
            model.create(new)

    def _task(self, section, day, values):
        name = values.get('name', '').strip()
        subject = values.get('subject', '').strip()
        kind = values.get('kind')
        instructions = values.get('instructions', '').strip()
        due = _date(values.get('due'))
        maximum = _number(values.get('maximum'))
        if not (0 < len(name) <= 120 and 0 < len(subject) <= 80 and kind in KINDS and len(instructions) <= 5000):
            raise ValidationError('راجع اسم المهمة والمادة والتعليمات.')
        if not maximum or not max(fields.Date.today(), section.year_id.date_start) <= due <= section.year_id.date_end:
            raise ValidationError('حدّد درجة كبرى موجبة وموعدًا من اليوم حتى نهاية السنة.')
        request.env['mk.edu.task'].create({
            'name': name, 'subject': subject, 'kind': kind, 'due': due,
            'maximum': maximum, 'instructions': instructions, 'section_id': section.id,
            'weight': _number(values.get('weight')) if section.weighted else 0,
        })

    def _mark(self, section, day, values):
        submission = request.env['mk.edu.submission'].search([
            ('id', '=', _id(values.get('submission'))), ('task_id.section_id', '=', section.id),
            ('enrollment_id.section_id', '=', section.id), ('enrollment_id.state', '=', 'active'),
        ])
        if not submission:
            raise NotFound()
        score = _number(values.get('score'))
        feedback = values.get('feedback', '').strip()
        if score > submission.task_id.maximum or len(feedback) > 2000:
            raise ValidationError('راجع الدرجة وطول التعليق.')
        submission.write({'score': score, 'feedback': feedback})
        submission.action_mark()

    def _grade(self, section, day, values):
        record = self._select(section.enrollment_ids.filtered(lambda e: e.state == 'active'), values.get('enrollment'))
        task = self._select(section.task_ids, values.get('task'))
        score = _number(values.get('score'))
        if task.kind == 'homework' or task.due > fields.Date.today() or score > task.maximum:
            raise ValidationError('اختر اختبارًا حلّ موعده وأدخل درجة ضمن الحد المسموح.')
        if request.env['mk.edu.submission'].search_count([('enrollment_id', '=', record.id), ('task_id', '=', task.id)]):
            raise ValidationError('لهذا الطالب تسليم مرتبط بالاختبار. استخدم التصحيح.')
        request.env['mk.edu.grade'].create({
            'enrollment_id': record.id, 'subject': task.subject, 'assessment': task.name,
            'score': score, 'maximum': task.maximum, 'date': task.due,
        })

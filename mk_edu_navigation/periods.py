from odoo import api, fields, http, models
from odoo.exceptions import ValidationError
from odoo.http import request
from odoo.addons.mk_edu_school.controllers.teacher import STATUS, TeacherPortal, _id


class PeriodAttendance(models.Model):
    _name = 'mk.edu.period.attendance'
    _inherit = 'mk.edu.record'
    _description = 'حضور الحصة'
    _rec_name = 'enrollment_id'
    _order = 'date desc, period, id'
    _fixed_fields = {'company_id', 'lesson_id', 'enrollment_id'}

    lesson_id = fields.Many2one('mk.edu.lesson', 'الحصة', required=True, check_company=True, ondelete='restrict')
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'القيد', required=True, check_company=True, ondelete='restrict')
    date = fields.Date(related='lesson_id.date', store=True, string='اليوم')
    period = fields.Integer(related='lesson_id.period', store=True, string='رقم الحصة')
    section_id = fields.Many2one(related='lesson_id.section_id', store=True, string='الشعبة')
    status = fields.Selection(list(STATUS.items()), string='الحالة', required=True)
    _once = models.Constraint('UNIQUE(lesson_id, enrollment_id)', 'تم تحضير الطالب لهذه الحصة بالفعل.')

    def _validate_period(self):
        for row in self:
            lesson = row.lesson_id
            reg = row.enrollment_id
            lesson.check_access('read')
            reg.check_access('read')
            reg.lock_for_update(allow_referencing=True)
            if (lesson.section_id != reg.section_id or reg.state != 'active'
                    or lesson.date > fields.Date.today()):
                raise ValidationError(self.env._('راجع الشعبة وحالة القيد وتاريخ الحصة.'))

    @api.model_create_multi
    def create(self, vals_list):
        rows = super().create(vals_list)
        rows._validate_period()
        return rows

    def write(self, vals):
        self.check_access('write')
        self._validate_period()
        return super().write(vals)


class Lesson(models.Model):
    _inherit = 'mk.edu.lesson'

    period_roll_ids = fields.One2many('mk.edu.period.attendance', 'lesson_id', string='كشف الحصة')

    pending_roll_ids = fields.Many2many('mk.edu.enrollment', compute='_pending_roll',
                                       string='طلاب نشطون بلا تسجيل للحصة')
    pending_count = fields.Integer(compute='_pending_roll', string='بلا تسجيل حاليًا')

    @api.depends('section_id.enrollment_ids.state', 'period_roll_ids.enrollment_id')
    @api.depends_context('uid')
    def _pending_roll(self):
        for lesson in self:
            active = lesson.section_id.enrollment_ids.filtered(lambda e: e.state == 'active')
            missing = active - lesson.period_roll_ids.enrollment_id
            lesson.pending_roll_ids = missing
            lesson.pending_count = len(missing)

    def _period_values(self):
        self.ensure_one()
        self.check_access('read')
        return {r.enrollment_id.id: r.status for r in self.period_roll_ids}

    def _save_roll(self, marks=None):
        self.ensure_one()
        self.check_access('read')
        self.lock_for_update(allow_referencing=True)
        if self.date > fields.Date.today():
            raise ValidationError(self.env._('لم يحن يوم الحصة بعد.'))
        roster = self.section_id.enrollment_ids.filtered(lambda e: e.state == 'active')
        if not roster or (marks is not None and (set(marks) != set(roster.ids)
                                                or any(v not in STATUS for v in marks.values()))):
            raise ValidationError(self.env._('راجع قائمة الطلاب وحدد حالة لكل طالب.'))
        rows = {r.enrollment_id.id: r for r in self.period_roll_ids}
        new = []
        for reg in roster:
            if reg.id not in rows:
                new.append(dict(company_id=self.company_id.id, enrollment_id=reg.id,
                                lesson_id=self.id, status=marks[reg.id] if marks else 'present'))
            elif marks and rows[reg.id].status != marks[reg.id]:
                rows[reg.id].write({'status': marks[reg.id]})
        if new:
            self.env['mk.edu.period.attendance'].create(new)

    def action_period_roll(self):
        self._save_roll()
        return self.with_context(school_link='period_roll').action_school_link()


class TeacherPeriods(TeacherPortal):
    @http.route('/my/teacher/period', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def save_period(self, section='', lesson='', **params):
        selected = self._select(self._classes(), section)
        item = request.env['mk.edu.lesson'].search([
            ('id', '=', _id(lesson)), ('section_id', '=', selected.id), ('teacher_id', '=', request.env.uid)])
        if not item:
            raise request.not_found()
        marks = {_id(key[5:]): val for key, val in params.items() if key.startswith('mark_')}
        try:
            with request.env.cr.savepoint():
                item._save_roll(marks)
        except ValidationError as exc:
            return self._render(classes=selected, selected=selected, error=str(exc))
        return request.redirect('/my/teacher?section=%s&day=%s#periods' % (selected.id, item.date))


class FamilyPeriods(models.Model):
    _inherit = 'mk.edu.delegation'

    @api.model
    def _portal_data(self, role=None, enrollment=None):
        cards = super()._portal_data(role, enrollment)
        for card in cards:
            # Only ids already resolved by the active portal delegation may enter these queries.
            domain = [('enrollment_id', '=', card['id']), ('company_id', '=', self.env.company.id)]
            rows = self.env['mk.edu.period.attendance'].sudo().search(domain)
            card['periods'] = [(r.date, r.period, r.lesson_id.name, STATUS[r.status]) for r in rows]
            card['bus_bills'] = []
            if role == 'guardian':
                partner = self.env.user.partner_id.id
                contracts = self.env['mk.edu.agreement'].sudo().search(domain + [
                    ('enrollment_id.student_id.guardian_id', '=', partner),
                    ('invoice_id.partner_id', '=', partner)])
                card['bus_bills'] = [(a.name, m.name, m.amount_total, m.amount_residual, a.currency_id.name)
                                     for a in contracts for m in a._all_bus_moves()
                                     if m.state == 'posted' and m.partner_id.id == partner and m.company_id == a.company_id]
        return cards


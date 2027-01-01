from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SchoolActivity(models.AbstractModel):
    _name = 'mk.edu.activity'
    _inherit = 'mk.edu.record'
    _description = 'Student activity'
    _rec_name = 'enrollment_id'
    _order = 'date desc, id'
    _fixed_fields = {'company_id', 'enrollment_id'}

    enrollment_id = fields.Many2one('mk.edu.enrollment', required=True, check_company=True,
                                    ondelete='restrict', domain=[('state', '=', 'active')])
    date = fields.Date(default=fields.Date.context_today, required=True)

    @api.constrains('enrollment_id', 'date')
    def _check_activity(self):
        enrollments = self.enrollment_id
        enrollments.check_access('read')
        enrollments.lock_for_update(allow_referencing=True)
        for record in self:
            year = record.enrollment_id.year_id
            if record.enrollment_id.state != 'active' or not year.date_start <= record.date <= year.date_end:
                raise ValidationError(self.env._('An active enrollment and a date within its year are required.'))

    def write(self, vals):
        self.check_access('write')
        self._check_activity()
        return super().write(vals)


class Attendance(models.Model):
    _name = 'mk.edu.attendance'
    _inherit = 'mk.edu.activity'
    _description = 'Daily attendance'

    status = fields.Selection([
        ('present', 'Present'), ('absent', 'Absent'), ('late', 'Late'), ('excused', 'Excused'),
    ], required=True)
    note = fields.Char()

    _daily = models.Constraint('UNIQUE(enrollment_id, date)', 'Attendance already recorded.')


class Grade(models.Model):
    _name = 'mk.edu.grade'
    _inherit = 'mk.edu.activity'
    _description = 'Assessment result'

    subject = fields.Char(required=True)
    assessment = fields.Char(required=True)
    score = fields.Float(required=True)
    maximum = fields.Float(required=True, default=100)

    _range = models.Constraint('CHECK(maximum > 0 AND score BETWEEN 0 AND maximum)', 'Invalid score.')
    _exam = models.Constraint('UNIQUE(enrollment_id, subject, assessment)', 'Duplicate assessment.')

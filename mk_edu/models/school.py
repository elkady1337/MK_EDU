from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SchoolRecord(models.AbstractModel):
    _name = 'mk.edu.record'
    _description = 'School record'
    _check_company_auto = True

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    _fixed_fields = {'company_id'}

    def write(self, vals):
        if self._fixed_fields.intersection(vals):
            raise ValidationError(self.env._('School record identifiers cannot be changed.'))
        return super().write(vals)


class AcademicYear(models.Model):
    _name = 'mk.edu.year'
    _inherit = 'mk.edu.record'
    _description = 'Academic year'
    _order = 'date_start desc, id'
    _fixed_fields = {'company_id', 'date_start', 'date_end'}

    name = fields.Char(required=True)
    date_start = fields.Date(required=True)
    date_end = fields.Date(required=True)

    _dates = models.Constraint('CHECK(date_start < date_end)', 'Invalid academic year dates.')
    _unique = models.Constraint('UNIQUE(company_id, name)', 'Academic year already exists.')


class SchoolSection(models.Model):
    _name = 'mk.edu.section'
    _inherit = 'mk.edu.record'
    _description = 'Class section'
    _fixed_fields = {'company_id', 'year_id', 'capacity'}

    name = fields.Char(required=True, string='Grade and section')
    year_id = fields.Many2one('mk.edu.year', required=True, check_company=True, ondelete='restrict')
    teacher_id = fields.Many2one('res.users', required=True, check_company=True)
    capacity = fields.Integer(required=True, default=30)
    enrollment_ids = fields.One2many('mk.edu.enrollment', 'section_id', readonly=True)

    _capacity = models.Constraint('CHECK(capacity > 0)', 'Capacity must be positive.')
    _unique = models.Constraint('UNIQUE(year_id, name)', 'Duplicate section.')

    @api.depends('name', 'year_id.name')
    def _compute_display_name(self):
        for section in self:
            section.display_name = f'{section.name} · {section.year_id.name}'


class SchoolStudent(models.Model):
    _name = 'mk.edu.student'
    _inherit = 'mk.edu.record'
    _description = 'Student'
    _rec_names_search = ['name', 'number', 'english_name']
    _fixed_fields = {'company_id', 'number'}

    name = fields.Char(required=True, string='Arabic name')
    english_name = fields.Char()
    number = fields.Char(required=True, string='Student number', copy=False)
    birth_date = fields.Date(required=True)
    guardian_id = fields.Many2one('res.partner', required=True, ondelete='restrict',
                                  check_company=True, groups='mk_edu.group_manager')
    enrollment_ids = fields.One2many('mk.edu.enrollment', 'student_id', readonly=True)

    _number = models.Constraint('UNIQUE(company_id, number)', 'Duplicate student number.')

    @api.constrains('birth_date')
    def _check_birth_date(self):
        for student in self:
            if student.birth_date >= fields.Date.context_today(student):
                raise ValidationError(self.env._('Birth date must be in the past.'))

    @api.depends('name', 'number')
    def _compute_display_name(self):
        for student in self:
            student.display_name = f'[{student.number}] {student.name}'

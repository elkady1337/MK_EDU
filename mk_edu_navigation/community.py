import re

from odoo import Command, api, fields, http, models
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request
from odoo.addons.mk_edu_school.controllers.portal import SchoolPortal


class Section(models.Model):
    _inherit = 'mk.edu.section'

    intake_public = fields.Boolean('نشر دورة التقديم على الموقع', groups='mk_edu.group_manager', copy=False)
    intake_label = fields.Char('عنوان التقديم على الموقع')
    intake_stage = fields.Selection([('primary', 'ابتدائي'), ('middle', 'إعدادي'), ('secondary', 'ثانوي')],
                                    string='المرحلة المعلنة')
    intake_message = fields.Text('وصف التقديم المنشور')

    @api.constrains('intake_public', 'intake_label', 'intake_stage')
    def _check_publishing(self):
        for row in self:
            if row.intake_public and (not (row.intake_label or '').strip() or not row.intake_stage):
                raise ValidationError(self.env._('حدّد عنوانًا عامًا ومرحلة قبل النشر.'))

    @api.model
    def _windows(self, company):
        today = fields.Date.today()
        # Only the public label, dates, stage and message are returned by the website.
        return self.sudo().search([
            ('company_id', '=', company.id), ('intake_public', '=', True),
            ('year_id.date_end', '>=', today),
            '|', ('applications_from', '=', False), ('applications_from', '<=', today),
            '|', ('applications_to', '=', False), ('applications_to', '>=', today)])


class Inquiry(models.Model):
    _inherit = 'mk.edu.inquiry'

    intake_id = fields.Many2one('mk.edu.section', 'سجل التقديم', check_company=True, readonly=True)

    def action_start_admission(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('هذه الخدمة لإدارة المدرسة.'))
        return dict(type='ir.actions.act_window', res_model='mk.edu.admission', views=[(False, 'form')],
                    name='فتح طلب التحاق', context={'default_section_id': self.intake_id.id,
                                                    'default_company_id': self.company_id.id,
                                                    'default_inquiry_id': self.id})


class Admission(models.Model):
    _inherit = 'mk.edu.admission'

    inquiry_id = fields.Many2one('mk.edu.inquiry', 'استفسار الموقع', check_company=True, copy=False)
    inquiry_phone = fields.Char(related='inquiry_id.phone', string='هاتف الاستفسار')

    @api.constrains('inquiry_id', 'section_id')
    def _match_section(self):
        for rec in self:
            if rec.inquiry_id.intake_id and rec.inquiry_id.intake_id != rec.section_id:
                raise ValidationError(self.env._('اختر شعبة الاستفسار.'))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if records.inquiry_id:
            records.inquiry_id.write({'handled': True})
        return records


class IntakeSite(SchoolPortal):
    def _render(self, template, **values):
        if template == 'school_site':
            records = request.env['mk.edu.section']._windows(request.env.website.company_id)
            values['windows'] = [dict(id=s.id, label=s.intake_label, info=s.intake_message,
                                      start=s.applications_from, end=s.applications_to,
                                      questions=s.web_template_id._public_fields() if s.web_template_id else [],
                                      intro=s.web_template_id.intro, submit=s.web_template_id.submit_label)
                                 for s in records]
        return super()._render(template, **values)

    @http.route('/school/window', type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def window(self, contact='', phone='', intake='', fax='', **kw):
        company = request.env.website.company_id
        if not intake.isdecimal() or len(intake) > 9:
            raise request.not_found()
        section = request.env['mk.edu.section']._windows(company).filtered(lambda s: s.id == int(intake))
        if not section:
            raise request.not_found()
        contact = contact.strip()
        phone = re.sub(r'[\s()-]', '', phone)
        if fax or not 2 <= len(contact) <= 80 or not re.fullmatch(r'\+?\d{7,15}', phone):
            return self._render('school_site', message='error')
        try:
            answers = section.web_template_id._validated(kw) if section.web_template_id else {}
        except ValidationError:
            return self._render('school_site', message='error')
        inquiries = request.env['mk.edu.inquiry'].sudo()
        if not inquiries.search_count([('company_id', '=', company.id), ('phone', '=', phone),
                                       ('intake_id', '=', section.id), ('handled', '=', False),
                                       ('student_name', '=', answers.get('student_name', False)),
                                       ('birth', '=', answers.get('birth', False))]):
            inquiries.create(dict(name=contact, phone=phone, stage=section.intake_stage,
                                  intake_id=section.id, company_id=company.id, **answers))
        return request.redirect('/school/received#apply')


class Alumni(models.Model):
    _name = 'mk.edu.alumni'
    _inherit = ['mk.edu.record', 'mail.thread']
    _description = 'دفعة الخريجين'
    _fixed_fields = {'year_id', 'company_id'}

    name = fields.Char('الدفعة', required=True)
    year_id = fields.Many2one('mk.edu.year', 'العام', check_company=True, required=True)
    graduate_ids = fields.Many2many('mk.edu.enrollment', string='الخريجون', check_company=True)
    event_ids = fields.Many2many('event.event', string='فعاليات الدفعة', check_company=True)
    fee = fields.Monetary('قيمة المشاركة للفرد')
    currency_id = fields.Many2one(related='company_id.currency_id')
    invoice_ids = fields.One2many('account.move', 'school_cohort_id', string='فواتير الدفعة',
                                  groups='account.group_account_invoice')
    _cost = models.Constraint('CHECK(fee >= 0)', 'قيمة المشاركة غير صالحة.')

    @api.constrains('year_id', 'graduate_ids')
    def _graduates(self):
        for row in self:
            if any(not e.certificate or e.year_id != row.year_id for e in row.graduate_ids):
                raise ValidationError(self.env._('اختر خريجين بشهادات لنفس العام.'))

    def action_collect(self):
        self.ensure_one()
        self.check_access('write')
        graduates = self.env['mk.edu.enrollment'].search([
            ('company_id', '=', self.company_id.id), ('year_id', '=', self.year_id.id),
            ('certificate', '!=', False)])
        self.write({'graduate_ids': [Command.link(e.id) for e in graduates]})

    def action_invoice(self):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(self.env._('يلزم تصريح الفوترة.'))
        self.lock_for_update()
        if not self.graduate_ids or self.fee <= 0:
            raise ValidationError(self.env._('اختر المشاركين وحدّد قيمة المشاركة.'))
        remaining = self.graduate_ids - self.invoice_ids.school_graduate_id
        if not remaining:
            raise ValidationError(self.env._('صدرت فواتير جميع المشاركين.'))
        self.env['account.move'].with_company(self.company_id).create([
            dict(move_type='out_invoice', company_id=self.company_id.id, partner_id=e.student_id.guardian_id.id,
                 school_cohort_id=self.id, school_graduate_id=e.id,
                 invoice_line_ids=[Command.create(dict(name=self.name + ' · ' + e.display_name,
                                                        price_unit=self.fee, quantity=1))]) for e in remaining])


class AlumniInvoice(models.Model):
    _inherit = 'account.move'

    school_cohort_id = fields.Many2one('mk.edu.alumni', 'دفعة الخريجين', copy=False, check_company=True,
                                        ondelete='restrict', groups='mk_edu.group_manager')
    school_graduate_id = fields.Many2one('mk.edu.enrollment', 'قيد الخريج', copy=False, check_company=True,
                                         ondelete='restrict', groups='mk_edu.group_manager')
    _cohort = models.Constraint('UNIQUE(school_cohort_id, school_graduate_id)', 'صدرت فاتورة لهذا الخريج بالدفعة.')

class CohortBoard(models.Model):
    _inherit = 'mk.edu.alumni'

    require_payment = fields.Boolean('قصر المشاركة على المسددين', copy=False)
    discussion = fields.Boolean('فتح مناقشات الخريجين', copy=False)
    post_ids = fields.One2many('mk.edu.alumni.post', 'cohort_id', string='مشاركات الخريجين')


class AlumniPost(models.Model):
    _name = 'mk.edu.alumni.post'
    _inherit = 'mk.edu.record'
    _description = 'مشاركة خريج'
    _rec_name = 'cohort_id'
    _order = 'id desc'
    _fixed_fields = {'company_id', 'cohort_id', 'enrollment_id', 'body'}

    cohort_id = fields.Many2one('mk.edu.alumni', 'الدفعة', check_company=True, required=True)
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'الخريج', check_company=True, required=True)
    body = fields.Text('المشاركة', required=True)
    published = fields.Boolean('نشر للدفعة')
    reply = fields.Text('رد المدرسة')


class AlumniPortal(models.Model):
    _inherit = 'mk.edu.delegation'

    @api.model
    def _boards(self, enrollment):
        reg = self._my_records(learner=True).filtered(lambda e: e.id == enrollment and e.certificate)
        if not reg:
            raise AccessError(self.env._('يلزم حساب خريج ضمن الدفعة.'))
        boards = reg.env['mk.edu.alumni'].search([
            ('company_id', '=', reg.company_id.id), ('year_id', '=', reg.year_id.id),
            ('discussion', '=', True), ('graduate_ids', 'in', reg.ids)])

        return boards.filtered(lambda b: not b.require_payment or not b.fee or any(
            inv.school_graduate_id == reg and inv.state == 'posted' and inv.amount_residual == 0
            and inv.payment_state != 'reversed' for inv in b.invoice_ids))

    @api.model
    def _post_to_board(self, enrollment, cohort, body):
        board = self._boards(enrollment).filtered(lambda b: b.id == cohort)
        text = body.strip()
        if not board or not 1 <= len(text) <= 1200:
            raise AccessError(self.env._('المشاركة غير متاحة.'))
        # No model access for portal users. Derive the author from a verified graduate membership.
        posts = board.env['mk.edu.alumni.post']
        if not posts.search_count([('cohort_id', '=', cohort), ('enrollment_id', '=', enrollment),
                                   ('body', '=', text), ('published', '=', False)]):
            posts.create(dict(company_id=board.company_id.id, enrollment_id=enrollment, cohort_id=cohort, body=text))

    @api.model
    def _portal_data(self, role=None, enrollment=None):
        cards = super()._portal_data(role, enrollment)
        for card in cards:
            if role != 'student' or not card['certificate']:
                continue
            card['boards'] = []
            for board in self._boards(card['id']):
                rows = board.env['mk.edu.alumni.post'].search([
                    ('cohort_id', '=', board.id), ('company_id', '=', board.company_id.id),
                    '|', ('published', '=', True), ('enrollment_id', '=', card['id'])], limit=50)
                card['boards'].append(dict(id=board.id, name=board.name,
                    posts=[(p.body, p.published, p.reply if p.published else '') for p in rows]))
        return cards


class AlumniDiscussion(http.Controller):
    @http.route('/my/student/alumni/<int:enrollment>/<int:cohort>', type='http', auth='user',
                methods=['POST'], website=True, csrf=True)
    def post(self, enrollment, cohort, body='', **kwargs):
        try:
            request.env['mk.edu.delegation']._post_to_board(enrollment, cohort, body)
        except AccessError:
            raise request.not_found()
        return request.redirect('/my/student?enrollment=%s#graduates' % enrollment)

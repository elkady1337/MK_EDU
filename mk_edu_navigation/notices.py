from odoo import api, fields, http, models
from odoo.exceptions import AccessError
from odoo.http import request


class Receipt(models.Model):
    _name = 'mk.edu.receipt'
    _inherit = 'mk.edu.record'
    _description = 'تأكيد الاطلاع على الإعلان'
    _rec_name = 'partner_id'

    notice_id = fields.Many2one('mk.edu.notice', 'الإعلان', required=True, check_company=True, ondelete='cascade')
    enrollment_id = fields.Many2one('mk.edu.enrollment', 'القيد', required=True, check_company=True)
    partner_id = fields.Many2one('res.partner', 'صاحب الحساب', required=True, check_company=True)
    _once = models.Constraint('UNIQUE(notice_id, enrollment_id, partner_id)', 'تم تأكيد الاطلاع مسبقًا.')


class Delegation(models.Model):
    _inherit = 'mk.edu.delegation'

    @api.model
    def _notice_details(self, record, notices):
        data = super()._notice_details(record, notices)
        if record.state == 'active' and notices:
            seen = record.env['mk.edu.receipt'].search([
                ('enrollment_id', '=', record.id), ('partner_id', '=', self.env.user.partner_id.id),
                ('notice_id', 'in', notices.ids),
            ]).notice_id
            data['receipt_rows'] = [(n.id, n in seen) for n in notices]
        return data

    @api.model
    def _acknowledge(self, enrollment, notice):
        record = self._linked_record(enrollment)
        today = fields.Date.today()
        # The portal only supplies ids. Resolve the author and school from the active delegation.
        message = record.env['mk.edu.notice'].search([
            ('id', '=', notice), ('section_id', '=', record.section_id.id),
            ('company_id', '=', record.company_id.id), ('published', '=', True),
            '|', ('date_from', '=', False), ('date_from', '<=', today),
            '|', ('date_to', '=', False), ('date_to', '>=', today),
        ])
        message = message._for_viewer(record, record in self._my_records(learner=True),
                                      record in self._my_records(guardian=True))
        if not message:
            raise AccessError(self.env._('الإعلان غير متاح.'))
        record.lock_for_update()
        receipts = record.env['mk.edu.receipt']
        vals = dict(enrollment_id=record.id, notice_id=message.id, partner_id=self.env.user.partner_id.id,
                    company_id=record.company_id.id)
        if not receipts.search_count([(k, '=', v) for k, v in vals.items()]):
            receipts.create(vals)
        return 'student' if record in self._my_records(learner=True) else 'parent'


class NoticePortal(http.Controller):
    @http.route('/my/school/ack', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def acknowledge(self, enrollment='', notice='', **kwargs):
        if not all(v.isdecimal() and len(v) <= 10 for v in (enrollment, notice)):
            raise request.not_found()
        try:
            page = request.env['mk.edu.delegation']._acknowledge(int(enrollment), int(notice))
        except AccessError:
            raise request.not_found()
        return request.redirect('/my/%s?enrollment=%s#notices' % (page, int(enrollment)))


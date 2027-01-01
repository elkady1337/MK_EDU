from odoo import api, fields, http, models
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request
from odoo.tools.binary import BinaryBytes


class Sheet(models.Model):
    _inherit = 'mk.edu.sheet'

    learner_upload = fields.Boolean('السماح برفع الإجابة من حساب الطالب', copy=False)
    learner_result = fields.Boolean('عرض درجة الورقة بعد الرصد والنشر', copy=False)


class Delegation(models.Model):
    _inherit = 'mk.edu.delegation'

    @api.model
    def _papers(self, enrollment):
        # Resolve the current account and active enrollment before reading the private paper.
        record = self._my_records(learner=True).filtered(lambda e: e.id == enrollment and e.state == 'active')
        if not record:
            raise AccessError(self.env._('لا يوجد تفويض للطالب.'))
        return record.env['mk.edu.scan'].search([
            ('company_id', '=', record.company_id.id), ('enrollment_id', '=', record.id),
            ('sheet_id.task_id.section_id', '=', record.section_id.id),
            ('sheet_id.learner_upload', '=', True), ('sheet_id.task_id.due', '>=', fields.Date.today()),
            ('state', '=', 'draft'),
        ])

    @api.model
    def _student_scan(self, enrollment, scan):
        item = self._papers(enrollment).filtered(lambda r: r.id == scan)
        if not item or item.image:
            raise AccessError(self.env._('الورقة غير متاحة.'))
        return item

    @api.model
    def _upload_paper(self, enrollment, scan, data):
        item = self._student_scan(enrollment, scan)
        item.lock_for_update()
        if not data or len(data) > 12_000_000 or item.image or item.state != 'draft':
            raise ValidationError(self.env._('راجع حجم الملف أو حالة الورقة.'))
        with self.env.cr.savepoint():
            item.image = BinaryBytes(data, 'answer')
            item.action_read()

    @api.model
    def _portal_data(self, role=None, enrollment=None):
        cards = super()._portal_data(role, enrollment)
        if role != 'student':
            return cards
        for card in cards:
            papers = self.env['mk.edu.scan'].sudo().search([
                ('enrollment_id', '=', card['id']), ('company_id', '=', self.env.company.id),
                '|', ('sheet_id.learner_upload', '=', True), ('sheet_id.learner_result', '=', True),
            ])
            by_task = {}
            for scan in papers:
                sheet = scan.sheet_id
                task = sheet.task_id
                can_upload = (sheet.learner_upload and scan.enrollment_id.state == 'active'
                              and scan.state == 'draft' and not scan.image and task.due >= fields.Date.today())
                show = sheet.learner_result and scan.grade_id and scan.enrollment_id.published
                by_task.setdefault(task.id, []).append({
                    'name': sheet.name, 'id': scan.id if can_upload else False,
                    'result': str(scan.grade_id.final_score) if show else '',
                    'received': bool(scan.image),
                })
            for task in card['tasks']:
                task['papers'] = by_task.get(task['id'], [])
        return cards


class StudentPapers(http.Controller):
    @http.route('/my/student/paper/<int:enrollment>/<int:scan>', type='http', auth='user',
                website=True, methods=['GET', 'POST'], csrf=True, sitemap=False)
    def paper(self, enrollment, scan, **kwargs):
        family = request.env['mk.edu.delegation']
        try:
            if request.httprequest.method == 'GET':
                item = family._student_scan(enrollment, scan)
                return request.make_response(bytes(item.paper), headers=[
                    ('Content-Type', 'application/pdf'), ('Cache-Control', 'private, no-store'),
                    ('Content-Disposition', 'attachment; filename="paper.pdf"')])
            upload = request.httprequest.files.get('answer_file')
            family._upload_paper(enrollment, scan, upload.read(12_000_001) if upload else b'')
        except AccessError:
            raise request.not_found()
        except ValidationError:
            return request.make_response('تعذرت مطابقة الورقة. راجع رمز الطالب والزوايا الأربع وحجم الملف ثم أعد الرفع.',
                                         headers=[('Content-Type', 'text/plain; charset=utf-8')], status=400)
        return request.redirect('/my/student?enrollment=%s' % enrollment)

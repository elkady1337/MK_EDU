from io import BytesIO

import xlsxwriter

from odoo import api, fields, http, models
from odoo.exceptions import AccessError
from odoo.http import request


class Student(models.Model):
    _inherit = 'mk.edu.student'

    book_grade_ids = fields.Many2many('mk.edu.grade', compute='_book_rows', string='دفتر الدرجات',
                                      groups='mk_edu.group_teacher')

    @api.depends_context('uid', 'company')
    @api.depends('enrollment_ids.grade_ids.final_score')
    def _book_rows(self):
        for student in self:
            student.book_grade_ids = student._visible_marks() if student.id else False

    def _visible_marks(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('mk_edu.group_teacher') or self.company_id not in self.env.companies:
            raise AccessError(self.env._('اختر المدرسة المصرح بها أولًا.'))
        return self.env['mk.edu.grade'].search([
            ('company_id', '=', self.company_id.id), ('enrollment_id.student_id', '=', self.id)],
            order='enrollment_id desc, subject, assessment')

    def _check_download(self):
        if not self.env.user.has_group('base.group_allow_export'):
            raise AccessError(self.env._('يلزم تصريح تصدير البيانات.'))
        return self._visible_marks()

    def action_gradebook_file(self):
        self._check_download()
        return dict(type='ir.actions.act_url', url=f'/school/gradebook/{self.id}.xlsx', target='download')

    def _workbook(self):
        records = self._check_download()
        output = BytesIO()
        with xlsxwriter.Workbook(output, {'in_memory': True, 'strings_to_formulas': False,
                                           'strings_to_urls': False}) as book:
            sheet = book.add_worksheet('درجات الطالب')
            sheet.right_to_left()
            head = book.add_format({'bg_color': '#174961', 'font_color': 'white', 'bold': True, 'align': 'right'})
            percent = book.add_format({'num_format': '0.00%'})
            sheet.set_column(0, 3, 26)
            sheet.set_column(4, 6, 16)
            sheet.merge_range(0, 0, 0, 6, self.display_name, head)
            sheet.set_row(0, 28)
            sheet.write_row(1, 0, ['العام', 'الشعبة', 'المادة', 'التقييم', 'المعتمد', 'النهاية', 'النسبة'], head)
            sheet.freeze_panes(2, 0)
            for i, grade in enumerate(records, 2):
                reg = grade.enrollment_id
                sheet.write_row(i, 0, [reg.year_id.name, reg.section_id.name, grade.subject,
                                      grade.assessment, grade.final_score, grade.maximum])
                sheet.write_number(i, 6, grade.final_score / grade.maximum, percent)
            sheet.autofilter(1, 0, len(records) + 1, 6)
        return output.getvalue()


class Gradebook(http.Controller):
    @http.route('/school/gradebook/<int:student_id>.xlsx', type='http', auth='user', methods=['GET'])
    def download(self, student_id):
        try:
            student = request.env['mk.edu.student'].search([('id', '=', student_id)], limit=1)
            if not student:
                raise request.not_found()
            content = student._workbook()
        except AccessError:
            raise request.not_found() from None
        return request.make_response(content, headers=[
            ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            ('Content-Disposition', 'attachment; filename="gradebook.xlsx"'),
            ('Cache-Control', 'private, no-store'),
        ])

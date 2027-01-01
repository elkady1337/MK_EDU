import secrets

import cv2
import pypdfium2 as pdfium
from PIL import Image

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.binary import BinaryBytes
from odoo.tools.misc import file_open

from . import optical


def normalize(value):
    return ''.join((value or '').upper().split())


class Sheet(models.Model):
    _inherit = 'mk.edu.sheet'

    answer_key = fields.Char('مفتاح الإجابة', groups='mk_edu.group_manager', copy=False)
    scan_ids = fields.One2many('mk.edu.scan', 'sheet_id', 'أوراق الطلاب')

    @api.constrains('answer_key', 'questions', 'choices')
    def _validate_key(self):
        for sheet in self:
            key = normalize(sheet.answer_key)
            if sheet.answer_key and (not 1 <= sheet.questions <= 100 or len(key) != sheet.questions
                                     or set(key) - set('ABCDE'[:int(sheet.choices)])):
                raise ValidationError(self.env._('أدخل حرفاً صحيحاً لكل سؤال حسب عدد الاختيارات، بحد أقصى ١٠٠ سؤالاً.'))

    def write(self, vals):
        if {'task_id', 'questions', 'choices', 'answer_key', 'name'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            if self.scan_ids:
                raise ValidationError(self.env._('تم إصدار أوراق بهذا النموذج. أنشئ نموذجاً جديداً لتغيير المفتاح.'))
        return super().write(vals)

    def action_issue(self):
        self.ensure_one()
        self.check_access('write')
        self.lock_for_update()
        students = self.task_id.section_id.enrollment_ids.filtered(lambda e: e.state == 'active')
        missing = students - self.scan_ids.enrollment_id
        if not students:
            raise ValidationError(self.env._('لا يوجد طلاب نشطون في الشعبة.'))
        if missing:
            self.env['mk.edu.scan'].create([dict(sheet_id=self.id, enrollment_id=e.id,
                                                company_id=self.company_id.id) for e in missing])
        return dict(type='ir.actions.act_window', name=self.name, res_model='mk.edu.scan',
                    view_mode='list,form', domain=[('sheet_id', '=', self.id)],
                    context={'default_sheet_id': self.id})


class Scan(models.Model):
    _name = 'mk.edu.scan'
    _inherit = 'mk.edu.service'
    _description = 'تصحيح ورقة إجابة'
    _order = 'id desc'
    _controlled = dict(state='draft', submission_id=False, detected=False, corrected=False,
                       score=0, preview=False, reviewer_id=False, reviewed_at=False,
                       reason=False, paper=False, code=False, filename=False)

    sheet_id = fields.Many2one('mk.edu.sheet', 'نموذج الاختبار', required=True, check_company=True, ondelete='restrict')
    section_id = fields.Many2one(related='sheet_id.task_id.section_id')
    code = fields.Char('رمز الورقة', readonly=True)
    paper = fields.Binary('ورقة الطباعة', readonly=True, attachment=True)
    filename = fields.Char(readonly=True)
    image = fields.Binary('إجابة الطالب', attachment=True)
    preview = fields.Binary('معاينة القراءة', readonly=True, attachment=True)
    detected = fields.Char('القراءة الأصلية', readonly=True)
    corrected = fields.Char('الإجابات المعتمدة')
    reason = fields.Text('سبب المراجعة')
    score = fields.Float('الدرجة المحسوبة', readonly=True)
    maximum = fields.Float(related='sheet_id.task_id.maximum', string='النهاية الكبرى')
    reviewer_id = fields.Many2one('res.users', 'اعتمدها', readonly=True)
    reviewed_at = fields.Datetime('وقت الاعتماد', readonly=True)
    submission_id = fields.Many2one('mk.edu.submission', 'التسليم', readonly=True, check_company=True)
    grade_id = fields.Many2one(related='submission_id.grade_id', string='درجة السجل')
    state = fields.Selection([('draft', 'بانتظار المسح'), ('review', 'تحتاج مراجعة'),
                              ('ready', 'جاهزة للرصد'), ('done', 'تم الرصد')],
                             required=True, default='draft', readonly=True, string='الحالة')
    _unique = models.Constraint('UNIQUE(sheet_id, enrollment_id)', 'تم إصدار ورقة لهذا الطالب بالفعل.')

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        with file_open('web/static/fonts/sign/NotoSansArabic-Regular.ttf', 'rb') as stream:
            font = stream.read()
        for rec in records:
            sheet = rec.sheet_id
            sheet.check_access('read')
            sheet.lock_for_update()
            task = sheet.task_id
            rec._active(task.due)
            if not sheet.answer_key or task.section_id != rec.enrollment_id.section_id:
                raise ValidationError(self.env._('تحقق من مفتاح الإجابة وشعبة الطالب.'))
            code = 'MK-' + secrets.token_hex(7)
            filename = code + '.pdf'
            pdf = optical.template(code, f'{task.name} / {sheet.name}', rec.enrollment_id.student_id.name,
                                   sheet.questions, int(sheet.choices), font)
            rec._transition(code=code, filename=filename, paper=BinaryBytes(pdf, filename))
        return records

    def _result(self, answers):
        key = normalize(self.sheet_id.answer_key)
        if answers and (len(answers) != len(key) or set(answers) - set('ABCDE'[:int(self.sheet_id.choices)] + '-')):
            raise ValidationError(self.env._('راجع عدد الإجابات والاختيارات. استخدم شرطة للسؤال المتروك.'))
        correct = sum(a == b for a, b in zip(answers, key))
        return round(correct * self.maximum / len(key), 2)

    def write(self, vals):
        if set(vals) - {'image', 'corrected', 'reason'}:
            raise ValidationError(self.env._('لا يمكن تغيير بيانات الإصدار أو الرصد مباشرة.'))
        for rec in self:
            rec._require('draft', 'review', 'ready')
            if 'image' in vals:
                rec._transition(image=vals['image'], detected=False, corrected=False, preview=False,
                                reason=False, score=0, state='draft')
            elif vals:
                if not rec.detected:
                    raise ValidationError(self.env._('اقرأ الورقة أولاً.'))
                answers = normalize(vals.get('corrected', rec.corrected))
                rec._transition(corrected=answers, reason=vals.get('reason', rec.reason),
                                score=rec._result(answers), state='review')
        return True

    def action_read(self):
        self._require('draft', 'review', 'ready')
        self._active(self.sheet_id.task_id.due)
        if not self.image:
            raise ValidationError(self.env._('ارفع صورة الورقة أولاً.'))
        try:
            answers, preview = optical.analyze(bytes(self.image), self.code, self.sheet_id.questions,
                                               int(self.sheet_id.choices))
        except (ValueError, OSError, cv2.error, pdfium.PdfiumError, Image.DecompressionBombError) as exc:
            raise ValidationError(self.env._('تعذرت المطابقة. تأكد من رمز الطالب والزوايا الأربع وجودة الصورة أو ارفع PDF من صفحة واحدة.')) from exc
        ambiguous = '?' in answers
        self._transition(detected=answers, corrected=False if ambiguous else answers, reason=False,
                         score=0 if ambiguous else self._result(answers),
                         state='review' if ambiguous or '-' in answers else 'ready',
                         preview=BinaryBytes(preview, 'review.jpg'))

    def action_read_selected(self):
        self.check_access('write')
        failed = []
        for scan in self:
            if scan.state != 'draft':
                continue
            try:
                with self.env.cr.savepoint():
                    scan.action_read()
            except ValidationError:
                failed.append(scan.id)
        if failed:
            return {
                'type': 'ir.actions.act_window', 'res_model': self._name,
                'name': self.env._('تعذرت قراءة %s ورقة · راجع كل ورقة منفردة', len(failed)),
                'views': [(False, 'list'), (False, 'form')], 'domain': [('id', 'in', failed)],
            }
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_post(self):
        self._require('ready', 'review')
        task = self.sheet_id.task_id
        self._active(task.due)
        if not self.corrected or (self.state == 'review' and not (self.reason or '').strip()):
            raise ValidationError(self.env._('أكمل الإجابات وسجّل سبب المراجعة قبل الرصد.'))
        score = self._result(self.corrected)
        submissions = self.env['mk.edu.submission']
        if (submissions.search_count([('task_id', '=', task.id), ('enrollment_id', '=', self.enrollment_id.id)])
                or self.env['mk.edu.grade'].search_count([('enrollment_id', '=', self.enrollment_id.id),
                                                         ('subject', '=', task.subject), ('assessment', '=', task.name)])):
            raise ValidationError(self.env._('يوجد تسليم أو درجة لهذا الطالب والاختبار بالفعل.'))
        submission = submissions.create(dict(company_id=self.company_id.id, enrollment_id=self.enrollment_id.id,
                                             task_id=task.id, answer=self.corrected, score=score,
                                             feedback='تم تصحيح ورقة الإجابة ومراجعتها.'))
        submission.action_mark()
        self._transition(state='done', score=score, submission_id=submission.id,
                         reviewer_id=self.env.uid, reviewed_at=fields.Datetime.now())



class SchoolDashboard(models.AbstractModel):
    _inherit = 'mk.edu.dashboard'

    @api.model
    def overview(self):
        board = super().overview()
        menu = self.env.ref('mk_edu_omr.scan_menu')
        if menu.id in self.env['ir.ui.menu']._visible_menu_ids():
            for group in board['groups']:
                if any(c['key'] == 'mk_edu_ui.sheet_menu' for c in group['cards']):
                    group['cards'].append(dict(key='mk_edu_omr.scan_menu', action=menu.action.id,
                                               icon='checklist', label='التصحيح الضوئي',
                                               count=self.env['mk.edu.scan'].search_count([])))
        return board

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class SchoolDashboard(models.AbstractModel):
    _inherit = 'mk.edu.dashboard'

    @api.model
    def overview(self):
        board = super().overview()
        visible = self.env['ir.ui.menu']._visible_menu_ids()
        profiles = []
        for key, label, icon in [
            ('teacher', 'المدرسون', 'school'), ('guardians', 'أولياء الأمور', 'family_restroom'),
            ('admissions', 'سجل القبول والشواغر', 'badge'), ('analysis', 'مؤشرات الفترة', 'bar_chart'),
            ('agreement', 'اشتراكات النقل', 'directions_bus'), ('alumni', 'دفعات الخريجين', 'school'),
            ('period', 'كشف حضور الحصص', 'event'), ('session', 'جلسات الامتحانات', 'quiz'),
            ('approval_tpl', 'قوالب الموافقات', 'checklist'),
            ('live', 'الاجتماعات المرئية', 'videocam'), ('mark', 'حضور الامتحانات', 'checklist'),
            ('placement_application', 'طلبات التدريب', 'work'),
            ('project_report', 'تقارير المشروعات', 'description'),
        ]:
            menu = self.env.ref('mk_edu_navigation.%s_menu' % key)
            if menu.id in visible:
                profiles.append(dict(key=key, action=menu.action.id, icon=icon, label=label, count=None))
        board['groups'].insert(0, dict(title='الملفات والمتابعة', cards=profiles))
        return board

    @api.model
    def admissions_summary(self, year=False):
        if not self.env.user.has_group('mk_edu.group_manager'):
            raise AccessError(self.env._('يلزم حساب إدارة المدرسة.'))
        company = self.env.company
        years = self.env['mk.edu.year'].search([('company_id', '=', company.id)])
        today = fields.Date.context_today(self)
        current = years.filtered(lambda y: y.date_start <= today <= y.date_end)
        selected = years.filtered(lambda y: y.id == year) if year else (current or years)[:1]
        if year and not selected:
            raise AccessError(self.env._('العام غير متاح.'))
        sections = self.env['mk.edu.section'].search([
            ('company_id', '=', company.id), ('year_id', 'in', selected.ids)], order='name, id')
        admissions = self.env['mk.edu.admission']
        rows = admissions._read_group([('section_id', 'in', sections.ids)], ['section_id', 'state'], ['__count'])
        counts = {(s.id, state): total for s, state, total in rows}
        cards = []
        for section in sections:
            stages = [dict(key=state, label=label, count=counts.get((section.id, state), 0))
                      for state, label in admissions._fields['state'].selection]
            cards.append(dict(id=section.id, name=section.name, campus=section.campus_id.name,
                              capacity=section.capacity, remaining=section.remaining, stages=stages,
                              needed=max(0, section.minimum_students - section.occupied),
                              template=section.web_template_id.name, published=section.intake_public,
                              start=section.applications_from, end=section.applications_to,
                              total=sum(item['count'] for item in stages)))
        return dict(years=[dict(id=y.id, name=y.name) for y in years], selected=selected.id, cards=cards)

    @api.model
    def indicators_period(self, period='month'):
        if not self.env.user.has_group('mk_edu.group_teacher'):
            raise AccessError(self.env._('للعاملين بالمدرسة فقط.'))
        today = fields.Date.context_today(self)
        if period not in ('today', 'week', 'month', 'year', 'quarter', 'last_month', 'last_quarter', 'last_year', 'all'):
            raise ValidationError(self.env._('الفترة غير متاحة.'))
        start = today if period == 'today' else False
        end = today
        if period.startswith('last_'):
            unit = period[5:]
            end = fields.Date.subtract(fields.Date.start_of(today, unit), days=1)
            start = fields.Date.start_of(end, unit)
        elif period in ('month', 'year', 'quarter'):
            start = fields.Date.start_of(today, period)
        elif period == 'week':
            start = fields.Date.subtract(today, days=6)
        metrics = []
        for label, key, date, filters in [
            ('حضور', 'attendance', 'date', [('status', '=', 'present')]),
            ('تأخير', 'attendance', 'date', [('status', '=', 'late')]),
            ('غياب دون عذر', 'attendance', 'date', [('status', '=', 'absent')]),
            ('غياب بعذر', 'attendance', 'date', [('status', '=', 'excused')]),
            ('حضور الحصص', 'period.attendance', 'date', [('status', '=', 'present')]),
            ('غياب الحصص', 'period.attendance', 'date', [('status', '=', 'absent')]),
            ('الحصص', 'lesson', 'date', []),
            ('التقييمات المستحقة', 'task', 'due', []),
            ('درجات مرصودة', 'grade', 'date', []),
            ('طلبات الأسرة المفتوحة', 'care', 'date', [('requester_id', '!=', False), ('state', '=', 'draft')]),
            ('طلبات مقبولة حسب التقديم', 'admission', 'create_date', [('state', '=', 'done')]),
            ('خريجون', 'enrollment', 'graduated_on', [('certificate', '!=', False)]),
        ]:
            model = self.env['mk.edu.' + key]
            if not model.has_access('read'):
                continue
            domain = [('company_id', '=', self.env.company.id)] + filters
            if start:
                domain.extend([(date, '>=', str(start)), (date, '<', str(fields.Date.add(end, days=1)))])
            metrics.append(dict(name=label, model=model._name, count=model.search_count(domain), domain=domain))
        available = {m['name']: m for m in metrics}
        formulas = self.env['mk.edu.metric.formula'].search([
            ('user_id', '=', self.env.uid), ('company_id', '=', self.env.company.id)])
        calculated = [f._evaluate(available) for f in formulas
                      if f.numerator in available and f.denominator in available]
        preferences = self.env['mk.edu.metric.preference'].search([
            ('user_id', '=', self.env.uid), ('company_id', '=', self.env.company.id)])
        order = {p.metric: i for i, p in enumerate(preferences)}
        hidden = set(preferences.filtered(lambda p: not p.visible).mapped('metric'))
        metrics = [m for m in metrics if m['name'] not in hidden]
        metrics.sort(key=lambda m: order.get(m['name'], len(order)))
        return dict(start=str(start) if start else False, end=str(end), metrics=metrics, calculated=calculated)


class Preferences(models.Model):
    _name = 'mk.edu.metric.preference'
    _inherit = 'mk.edu.record'
    _description = 'ترتيب مؤشرات المستخدم'
    _order = 'sequence, id'
    _rec_name = 'metric'
    _fixed_fields = {'company_id', 'user_id'}

    user_id = fields.Many2one('res.users', 'المستخدم', required=True, default=lambda self: self.env.user,
                              check_company=True, readonly=True, ondelete='cascade')
    sequence = fields.Integer('الترتيب', default=10)
    metric = fields.Selection([(name, name) for name in (
        'حضور', 'تأخير', 'غياب دون عذر', 'غياب بعذر', 'حضور الحصص', 'غياب الحصص', 'الحصص',
        'التقييمات المستحقة', 'درجات مرصودة', 'طلبات الأسرة المفتوحة', 'طلبات مقبولة حسب التقديم', 'خريجون')],
        string='المؤشر', required=True)
    visible = fields.Boolean('عرض', default=True)
    _metric = models.Constraint('UNIQUE(company_id, user_id, metric)', 'المؤشر موجود في اختياراتك.')

class Formula(models.Model):
    _name = 'mk.edu.metric.formula'
    _inherit = 'mk.edu.record'
    _description = 'مؤشر محسوب'
    _fixed_fields = {'company_id', 'user_id'}

    name = fields.Char('اسم المؤشر', required=True)
    user_id = fields.Many2one('res.users', 'صاحب المؤشر', default=lambda self: self.env.user,
                              check_company=True, readonly=True, required=True, ondelete='cascade')
    numerator = fields.Selection(selection='_sources', string='القيمة الأولى', required=True)
    operator = fields.Selection([('sum', 'مجموع'), ('difference', 'فرق'), ('percent', 'نسبة مئوية'),
                                 ('share', 'حصة الأولى من مجموع القيمتين ٪')], string='الحساب', required=True)
    denominator = fields.Selection(selection='_sources', string='القيمة الثانية', required=True)
    _unique = models.Constraint('UNIQUE(company_id, user_id, name)', 'اختر اسمًا آخر للمؤشر.')

    @api.model
    def _sources(self):
        return self.env['mk.edu.metric.preference']._fields['metric'].selection

    def _evaluate(self, available):
        self.ensure_one()
        first, second = available[self.numerator], available[self.denominator]
        a, b = first['count'], second['count']
        if self.operator == 'sum':
            result = str(a + b)
        elif self.operator == 'difference':
            result = str(a - b)
        else:
            divisor = b if self.operator == 'percent' else a + b
            result = f'{100 * a / divisor:.1f}٪' if divisor else '—'
        return dict(id=self.id, name=self.name, result=result, first=first, second=second)

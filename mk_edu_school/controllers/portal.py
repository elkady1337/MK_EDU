import re

import vobject

from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import request


class SchoolPortal(http.Controller):

    def _render(self, template, **values):
        values['public_page'] = template == 'school_site'
        values['title'] = ('الرئيسية' if values['public_page'] else
                           'بوابة ولي الأمر' if values['parent'] else 'بوابة الطالب')
        response = request.render('mk_edu_school.' + template, values)
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response

    @http.route('/school', type='http', auth='public', website=True, methods=['GET'])
    def home(self, **kw):
        return self._render('school_site', message='')

    @http.route('/school/inquiry', type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def inquiry(self, contact='', phone='', stage='', fax='', **kw):
        contact = contact.strip()
        phone = re.sub(r'[\s()-]', '', phone)
        if (fax or not 2 <= len(contact) <= 80 or not re.fullmatch(r'\+?\d{7,15}', phone)
                or stage not in ('primary', 'middle', 'secondary')):
            return self._render('school_site', message='error')
        # Public visitors may only leave these three fields for the current website company.
        requests = request.env['mk.edu.inquiry'].sudo()
        company = request.env.website.company_id
        if not requests.search_count([('company_id', '=', company.id), ('phone', '=', phone),
                                      ('stage', '=', stage), ('handled', '=', False)]):
            requests.create({'name': contact, 'phone': phone, 'stage': stage, 'company_id': company.id})
        return request.redirect('/school/received#apply')

    @http.route('/school/received', type='http', auth='public', website=True, methods=['GET'], sitemap=False)
    def received(self, **kw):
        return self._render('school_site', message='ok')

    @http.route('/my/school', type='http', auth='user', website=True, methods=['GET'])
    def school(self, **kw):
        return self._dashboard()

    @http.route('/my/student', type='http', auth='user', website=True, methods=['GET'])
    def student(self, enrollment='', **kw):
        return self._dashboard('student', enrollment)

    @http.route('/my/parent', type='http', auth='user', website=True, methods=['GET'])
    def parent(self, enrollment='', **kw):
        return self._dashboard('guardian', enrollment)

    def _dashboard(self, role=None, enrollment=''):
        family = request.env['mk.edu.delegation']
        portal = request.env.user.has_group('base.group_portal')
        if not role:
            role = 'student' if portal and family._my_records(learner=True) else 'guardian'
        records = family._my_records(learner=role == 'student', guardian=role == 'guardian') if portal else []
        options = sorted(records, key=lambda r: (r.state != 'active', -r.year_id.date_start.toordinal(), r.id))
        if enrollment and (not enrollment.isdecimal() or len(enrollment) > 10 or
                           int(enrollment) not in [r.id for r in options]):
            raise request.not_found()
        selected = int(enrollment) if enrollment else options[0].id if options else None
        card = family._portal_data(role, selected)[0] if selected else None
        return self._render('school_portal', c=card, parent=role == 'guardian', today=fields.Date.today(),
                            feedback={
                                'invalid': 'اكتب التفاصيل في حدود ١٥٠٠ حرف واختر نوع الطلب.',
                                'date': 'اختر تاريخًا داخل العام الدراسي.',
                                'duplicate': 'يوجد طلب إجازة مفتوح لنفس اليوم.',
                                'conflict': 'راجع الإدارة، يوجد حضور أو عذر مسجل لهذا اليوم.',
                                'sent': 'استلمت الإدارة الطلب للمراجعة.',
                            }.get(request.params.get('result')),
                            options=[(r.id, r.student_id.name, r.section_id.display_name) for r in options])

    @http.route('/my/parent/request', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def family_request(self, enrollment='', kind='', day='', note='', **kw):
        if not re.fullmatch('[0-9]{1,10}', enrollment):
            raise request.not_found()
        try:
            result = request.env['mk.edu.delegation']._family_request(int(enrollment), kind, day, note)
        except AccessError:
            raise request.not_found()
        return request.redirect('/my/parent?enrollment=%s&result=%s#requests' % (int(enrollment), result))

    @http.route('/my/school/submit', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def submit(self, enrollment='', task='', answer='', **kw):
        if not enrollment.isdecimal() or not task.isdecimal() or max(len(enrollment), len(task)) > 10:
            raise request.not_found()
        try:
            request.env['mk.edu.delegation']._submit(int(enrollment), int(task), answer)
        except AccessError:
            raise request.not_found()
        return request.redirect('/my/student?enrollment=%s#task-%s' % (int(enrollment), int(task)))

    @http.route('/my/school/calendar/<int:enrollment>', type='http', auth='user', methods=['GET'])
    def calendar(self, enrollment, **kw):
        try:
            reg = request.env['mk.edu.delegation']._linked_record(enrollment)
        except AccessError:
            raise request.not_found()
        today = fields.Date.today()
        domain = [('company_id', '=', reg.company_id.id), ('section_id', '=', reg.section_id.id)]
        lessons = reg.env['mk.edu.lesson'].search(domain + [('date', '>=', today)])
        tasks = reg.env['mk.edu.task'].search(domain + [('due', '>=', today)])
        events = [('lesson', x.id, x.date, 'الحصة %s · %s' % (x.period, x.name)) for x in lessons]
        events += [('task', x.id, x.due, '%s · %s' % (x.subject, x.name)) for x in tasks]
        cal = vobject.iCalendar()
        for kind, key, date, title in events:
            event = cal.add('vevent')
            event.add('uid').value = '%s-%s-%s@mkedu.local' % (reg.id, kind, key)
            event.add('dtstart').value = date
            event.add('summary').value = ' '.join(title.splitlines())
            event.add('transp').value = 'TRANSPARENT'
        return request.make_response(cal.serialize().encode('utf-8'), headers=[
            ('Content-Type', 'text/calendar; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename="school.ics"'), ('Cache-Control', 'private, no-store')])

from lxml import html

from odoo.tests.common import HttpCase
from .test_operations import SchoolScenario


class TestTeacherPortal(SchoolScenario, HttpCase):

    def setUp(self):
        super().setUp()
        self.request.tuition = 0
        self.record = self.admit()
        self.link(self.record.student_id, self.learner, 'student')
        self.link(self.record.student_id, self.parent, 'guardian')

    def login_page(self, login, url):
        self.authenticate(login, login)
        page = self.url_open(url, timeout=60)
        self.assertEqual(page.status_code, 200)
        tokens = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')
        self.token = tokens[0] if tokens else ''
        return page.text

    def send(self, operation, status=200, **values):
        data = dict(section=self.section.id, day=str(self.today), csrf_token=self.token)
        data.update(values)
        response = self.url_open('/my/teacher/' + operation, data=data, timeout=60)
        self.assertEqual(response.status_code, status)
        return response.text

    def test_roundtrip(self):
        self.login_page('educator', '/my/teacher')
        key = f'status_{self.record.id}'
        self.send('attendance', **{key: 'absent'})
        self.send('attendance', **{key: 'late'})
        self.assertEqual(self.record.attendance_ids.status, 'late')
        self.send('task', subject='Science', name='Water-MK', maximum='10', due=str(self.today),
                  kind='homework', instructions='Explain')
        task = self.section.task_ids
        page = self.login_page('learner', '/my/student')
        self.assertIn('Water-MK', page)
        self.assertIn('متأخر', page)
        self.assertEqual(self.url_open('/my/teacher').status_code, 403)
        self.send('attendance', status=403, **{key: 'present'})
        answer = self.url_open('/my/school/submit', data={
            'task': task.id, 'enrollment': self.record.id, 'answer': 'Evaporation-MK', 'csrf_token': self.token,
        })
        self.assertEqual(answer.status_code, 200)
        page = self.login_page('educator', '/my/teacher')
        self.assertIn('Evaporation-MK', page)
        sub = self.school['mk.edu.submission'].search([('task_id', '=', task.id)])
        self.send('mark', status=400, submission=sub.id, score='11')
        self.assertFalse(self.record.grade_ids)
        self.send('mark', submission=sub.id, score='9', feedback='Great-MK')
        self.send('mark', status=400, submission=sub.id, score='10')
        self.send('task', subject='Science', name='Paper-MK', maximum='20', due=str(self.today), kind='exam')
        exam = self.section.task_ids.filtered(lambda t: t.kind == 'exam')
        self.send('grade', enrollment=self.record.id, task=exam.id, score='18')
        self.assertEqual(self.record.average, 90)
        page = self.login_page('family', '/my/parent')
        self.assertIn('Great-MK', page)
        self.assertNotIn('Evaporation-MK', page)
        self.assertIn('بعد اعتماد النتيجة', page)
        self.assertEqual(self.url_open('/my/teacher').status_code, 403)
        self.record.action_complete()
        self.record.action_publish()
        for login, url in [('family', '/my/parent'), ('learner', '/my/student')]:
            page = self.login_page(login, url)
            self.assertIn('90.0', page)
            self.assertIn('Great-MK', page)

    def test_section_isolation(self):
        other = self.section.copy({'name': 'Different-MK', 'teacher_id': self.director.id})
        self.login_page('educator', '/my/teacher')
        self.assertEqual(self.url_open(f'/my/teacher?section={other.id}').status_code, 404)
        self.send('task', status=404, section=other.id, subject='Science', name='Not allowed-MK',
                  maximum='10', due=str(self.today), kind='homework')
        self.assertFalse(other.task_ids)
        self.send('attendance', status=400, status_999999='present')
        self.assertFalse(self.record.attendance_ids)

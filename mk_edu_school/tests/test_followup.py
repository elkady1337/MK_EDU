from datetime import timedelta

import vobject
from lxml import html

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged

from .test_operations import SchoolScenario


@tagged('post_install', '-at_install')
class TestFollowup(SchoolScenario, HttpCase):

    def setUp(self):
        super().setUp()
        self.reg = self.admit()
        self.linked = self.link(self.reg.student_id, self.parent, 'guardian')
        self.family = self.env['mk.edu.delegation'].with_user(self.parent)

    def card(self):
        return self.family._portal_data('guardian', self.reg.id)[0]

    def test_scope(self):
        self.assertEqual(self.family._linked_record(self.reg.id).id, self.reg.id)
        with self.assertRaises(AccessError):
            self.family.with_user(self.other)._linked_record(self.reg.id)
        self.linked.expires = self.today - timedelta(days=1)
        with self.assertRaises(AccessError):
            self.family._linked_record(self.reg.id)

    def task(self, days=0, name=None):
        return self.school['mk.edu.task'].create({
            'name': name or 'Geometry %s' % days, 'subject': 'Math', 'section_id': self.section.id,
            'kind': 'homework', 'due': self.today + timedelta(days=days), 'maximum': 20,
        })

    def test_priority(self):
        item = self.task()
        self.task(1)
        self.assertEqual([w['id'] for w in self.card()['urgent']], item.ids)
        self.link(self.reg.student_id, self.learner, 'student')
        self.family.with_user(self.learner)._submit(self.reg.id, item.id, 'Answer')
        self.assertFalse(self.card()['urgent'])

    def test_leave(self):
        day = str(self.today)
        send = self.family._family_request
        self.assertEqual(send(self.reg.id, 'leave', day, '  '), 'invalid')
        self.assertEqual(send(self.reg.id, 'leave', '2020-01-01', 'x'), 'date')
        with self.assertRaises(AccessError):
            self.family.with_user(self.other)._family_request(self.reg.id, 'leave', day, 'x')
        a = self.school['mk.edu.attendance'].create({'enrollment_id': self.reg.id, 'date': day, 'status': 'absent'})
        self.assertTrue(self.card()['absent_today'])
        self.assertEqual(send(self.reg.id, 'leave', day, 'Doctor'), 'sent')
        self.assertEqual(send(self.reg.id, 'leave', day, 'Doctor'), 'duplicate')
        self.assertEqual(a.status, 'absent')
        ticket = self.school['mk.edu.care'].search([('enrollment_id', '=', self.reg.id)])
        ticket.response = 'OK'
        ticket.action_approve()
        self.assertEqual(a.status, 'excused')
        self.assertEqual(send(self.reg.id, 'leave', day, 'Doctor'), 'conflict')

    def test_request_http(self):
        self.authenticate('family', 'family')
        page = self.url_open('/my/parent')
        token = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')[0]
        res = self.url_open('/my/parent/request', data=dict(csrf_token=token, enrollment=str(self.reg.id),
                            kind='support', day=str(self.today), note='Extra class'))
        self.assertIn('Extra class', res.text)
        ticket = self.school['mk.edu.care'].search([('enrollment_id', '=', self.reg.id)])
        with self.assertRaises(ValidationError):
            ticket.write({'note': 'Changed'})
        with self.assertRaises(ValidationError):
            ticket.write({'requester_id': self.other.partner_id.id})
        ticket.response = 'Wednesday'
        self.assertFalse(self.card()['tickets'][0][-1])
        with self.assertRaisesRegex(ValidationError, 'طلبات الأسرة'):
            self.reg.action_complete()
        with self.assertRaisesRegex(ValidationError, 'طلبات الأسرة'):
            self.reg.action_withdraw()
        ticket.action_reject()
        self.assertIn('Wednesday', self.url_open('/my/parent').text)
        self.link(self.reg.student_id, self.other, 'guardian')
        self.assertFalse(self.family.with_user(self.other)._portal_data('guardian')[0]['tickets'])

    def test_loans(self):
        book = self.school['mk.edu.book'].create({'name': 'Atlas', 'barcode': 'B019'})
        yesterday = self.today - timedelta(days=1)
        loan = self.school['mk.edu.loan'].create({'book_id': book.id, 'enrollment_id': self.reg.id,
                                                  'issued': yesterday, 'due': yesterday})
        self.assertEqual(self.card()['loans'], [('Atlas', yesterday, True)])
        loan.action_return()
        self.assertFalse(self.card()['loans'])

    def test_calendar(self):
        item = self.task(name='اختبار, طويل' * 12)
        self.authenticate('family', 'family')
        path = '/my/school/calendar/%s' % self.reg.id
        page = self.url_open(path)
        self.assertEqual(page.status_code, 200)
        event = vobject.readOne(page.content.decode()).vevent
        self.assertIn(item.name, event.summary.value)
        self.assertEqual(event.dtstart.value, self.today)
        self.authenticate('neighbour', 'neighbour')
        self.assertEqual(self.url_open(path).status_code, 404)

    def test_notice(self):
        model = self.school['mk.edu.notice']
        data = dict(name='Trip', message='Tomorrow', section_id=self.section.id, published=True)
        for start, end in [(1, 2), (-2, -1), (0, 0)]:
            model.create(dict(data, date_from=self.today + timedelta(days=start),
                              date_to=self.today + timedelta(days=end)))
        self.assertEqual(self.card()['notices'], [('Trip', 'Tomorrow')])
        with self.assertRaises(ValidationError):
            model.create(dict(data, date_from=self.today, date_to=self.today - timedelta(days=1)))

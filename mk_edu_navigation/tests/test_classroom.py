from datetime import timedelta

from lxml import html
from odoo.tools.binary import BinaryBytes

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from .test_periods import PeriodScenario


@tagged('post_install', '-at_install')
class TestClassroom(PeriodScenario, TransactionCase):
    def test_video(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        first, second = self.lessons()
        lesson = first.with_user(self.teacher)
        url = lesson.action_live()['url']
        self.assertEqual(lesson.action_live()['url'], url)
        room = lesson.live_ids
        self.assertEqual(len(room), 1)
        portal = self.env['mk.edu.delegation'].with_user(self.learner)
        self.assertTrue(portal._portal_data('student')[0]['rooms'])
        self.assertEqual(portal._join_school(room.id, reg.id)['url'], url)
        self.assertEqual(room.joined_ids.ids, [reg.id])
        with self.assertRaises(AccessError):
            portal.with_user(self.parent)._join_school(room.id, reg.id)
        with self.assertRaises(AccessError):
            first.with_user(self.parent).action_live()
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            room.sudo().channel_id._add_members(users=self.other, post_joined_message=False)
        channel = room.sudo().channel_id
        for attendee in (self.teacher, self.learner):
            member = channel.channel_member_ids.filtered(lambda m: m.partner_id == attendee.partner_id)
            member.with_user(attendee).sudo()._rtc_join_call(camera=True)
        self.assertEqual(len(channel.rtc_session_ids), 2)
        self.assertTrue(all(channel.rtc_session_ids.mapped('is_camera_on')))
        self.assertFalse(first.period_roll_ids)
        link = self.school['mk.edu.delegation'].search([('student_id', '=', reg.student_id.id),
                                                        ('role', '=', 'student')])
        link.active = False
        self.assertNotIn(self.learner.partner_id.id, room.sudo().channel_id.channel_member_ids.partner_id.ids)
        self.assertEqual(len(channel.rtc_session_ids), 1)
        link.active = True
        lesson.action_end_live()
        self.assertTrue(room.ended)
        self.assertFalse(channel.rtc_session_ids)
        self.assertFalse(room.sudo().channel_id.channel_member_ids)
        with self.assertRaises(AccessError):
            portal._join_school(room.id, reg.id)

    def test_minutes(self):
        reg = self.admit()
        exam = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='Art',
            kind='exam', name='Final-MK', due=self.today))
        teacher = exam.with_user(self.teacher)
        teacher.action_prepare_exam()
        teacher.action_prepare_exam()
        self.assertEqual(len(teacher.exam_rows), 1)
        row = teacher.exam_rows
        self.assertEqual(row.status, 'pending')
        with self.assertRaises(ValidationError):
            exam.action_sign_exam()
        with self.assertRaises(AccessError):
            teacher.action_sign_exam()
        with self.assertRaises(AccessError):
            row.with_user(self.parent).write({'status': 'present'})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            row.status = 'excused'
        row.write(dict(status='excused', note='إذن'))
        with self.assertRaises(ValidationError):
            row.seat = 9
        exam.action_sign_exam()
        self.assertEqual(exam.signed_by.id, self.director.id)
        self.assertEqual(teacher.action_print_minutes()['report_type'], 'qweb-html')
        content, kind = self.school['ir.actions.report']._render_qweb_html(
            'mk_edu_navigation.minutes_print', exam.ids)
        self.assertIn('اعتمد المحضر', content.decode())
        self.assertIn(reg.student_id.name, html.fromstring(content.decode()).text_content())
        with self.assertRaises(ValidationError):
            row.status = 'present'
        with self.assertRaises(ValidationError):
            exam.signed_at = False
        self.assertFalse(reg.attendance_ids)

    def test_status_links(self):
        reg = self.admit()
        first, second = self.lessons().with_user(self.teacher)
        first.action_period_roll()
        second._save_roll({reg.id: 'absent'})
        exam = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='Math',
            kind='exam', name='Roster-MK', due=self.today))
        exam.action_prepare_exam()

        def verify(record, key, expected):
            action = record.with_context(school_link='roll_' + key).action_school_link()
            self.assertEqual(record.env[action['res_model']].search(action['domain']).ids, expected)
            self.assertEqual(record['edu_roll_' + key + '_count'], len(expected))

        verify(first, 'present', first.period_roll_ids.ids)
        verify(first, 'absent', [])
        verify(second, 'absent', second.period_roll_ids.ids)
        verify(exam, 'pending', exam.exam_rows.ids)
        exam.exam_rows.write({'status': 'excused', 'note': 'تصريح-MK'})
        exam.invalidate_recordset()
        verify(exam, 'pending', [])
        verify(exam, 'excused', exam.exam_rows.ids)
        with self.assertRaises(AccessError):
            verify(first.with_user(self.parent), 'present', [])

    def test_classroom_cards(self):
        for role in (self.teacher, self.school.user):
            cards = self.env['mk.edu.dashboard'].with_user(role).overview()['groups'][0]['cards']
            targets = {card['key']: card['action'] for card in cards}
            self.assertEqual('approval_tpl' in targets, role.id == self.director.id)
            for key in ('live', 'mark'):
                self.assertEqual(targets[key], self.env.ref('mk_edu_navigation.' + key + '_action').id)

    def test_department_views_by_role(self):
        from ast import literal_eval
        import logging
        from lxml import etree

        menu_ids = self.env['ir.model.data'].search([
            ('model', '=', 'ir.ui.menu'), ('module', '=like', 'mk_edu%')]).mapped('res_id')
        menus = self.env['ir.ui.menu'].browse(menu_ids).exists().filtered('active')
        for role, user in [('director', self.director), ('teacher', self.teacher), ('doctor', self.doctor)]:
            visible = self.env['ir.ui.menu'].with_user(user)._visible_menu_ids()
            actions = menus.filtered(lambda m: m.id in visible and m.action and m.action.type == 'ir.actions.act_window')
            self.assertTrue(actions, role)
            tabs = set()
            links = set()
            views = set()
            for menu in actions:
                action = menu.action
                model = self.env[action.res_model].with_user(user)
                with self.subTest(role=role, action=action.name):
                    model.check_access('read')
                    data = model.get_views(action.views, {'action_id': action.id})
                    for _, mode in action.views:
                        arch = etree.fromstring(data['views'][mode]['arch'].encode())
                        views.add((action.id, mode))
                        for page in arch.xpath('//page'):
                            tabs.add((action.id, mode, page.getroottree().getpath(page)))
                        for btn in arch.xpath("//button[@name='action_school_link' and not(ancestor::field)]"):
                            key = literal_eval(btn.get('context'))['school_link']
                            self.assertIn(key, model._school_links)
                            links.add((model._name, key))
            logging.getLogger(__name__).info(
                'School views %s menus=%s views=%s pages=%s links=%s',
                role, len(actions), len(views), len(tabs), len(links))
        for user in (self.parent, self.learner):
            with self.assertRaises(AccessError):
                self.env['mk.edu.dashboard'].with_user(user).overview()

    def test_school_approval(self):
        from odoo.tests.common import new_test_user
        reviewer = new_test_user(self.env, login='second-MK', name='Second-MK', groups='mk_edu.group_manager',
                                 context={'no_reset_password': True})
        reg = self.admit()
        case = self.school['mk.edu.care'].create(dict(enrollment_id=reg.id, date=self.today,
            kind='leave', note='طلب-MK', response='إذن-MK', approval_min=2,
            reviewer_ids=[(6, 0, [reviewer.id, self.director.id])]))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            case.approval_min = 3
        with self.assertRaises(AccessError):
            case.with_user(self.teacher).action_approve()
        case.action_approve()
        self.assertEqual(case.approve_left, 1)
        self.assertFalse(reg.attendance_ids)
        self.assertEqual(case.state, 'draft')
        with self.assertRaises(ValidationError):
            case.action_approve()
        with self.assertRaises(ValidationError):
            case.approval_min = 1
        with self.assertRaises(ValidationError):
            case.agreed_ids = False
        case.with_user(reviewer).action_approve()
        self.assertEqual(case.state, 'done')
        self.assertEqual(reg.attendance_ids.status, 'excused')
        self.assertEqual(case.decision_uid.id, reviewer.id)

    def test_approval_rejection(self):
        from odoo.tests.common import new_test_user
        reviewer = new_test_user(self.env, login='reviewer-MK', name='Reviewer-MK', groups='mk_edu.group_manager',
                                 context={'no_reset_password': True})
        reg = self.admit()
        case = self.school['mk.edu.care'].create(dict(enrollment_id=reg.id, date=self.today,
            kind='leave', note='طلب-MK', response='تمت المراجعة', approval_min=2,
            reviewer_ids=[(6, 0, [reviewer.id, self.director.id])]))
        case.action_approve()
        with self.assertRaises(ValidationError):
            case.response = 'رد مختلف'
        case.with_user(reviewer).action_reject()
        self.assertEqual(case.state, 'rejected')
        self.assertFalse(reg.attendance_ids)
        with self.assertRaises(ValidationError):
            case.action_approve()

    def test_google_meet(self):
        from unittest.mock import patch
        from odoo import fields
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        first, second = self.lessons()
        url = 'https://meet.google.com/abc-defg-hij'
        for invalid in [url + '?next=other', url.replace('.com/', '.com.invalid/'), 'http://example.org']:
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                first.write(dict(live_provider='meet', meet_url=invalid))
        first.write(dict(live_provider='meet', meet_url=url))
        self.assertEqual(first.with_user(self.teacher).action_live()['url'], url)
        room = first.live_ids
        portal = self.env['mk.edu.delegation'].with_user(self.learner)
        self.assertEqual(portal._join_school(room.id, reg.id)['url'], url)
        with self.assertRaises(AccessError):
            portal.with_user(self.parent)._join_school(room.id, reg.id)
        first.action_end_live()
        with self.assertRaises(AccessError):
            portal._join_school(room.id, reg.id)
        second.write(dict(live_provider='meet', live_start=fields.Datetime.now()))
        teacher = second.with_user(self.teacher)
        with self.assertRaises(ValidationError):
            teacher.action_plan_meet()
        with self.assertRaises(AccessError):
            second.with_user(self.parent).action_plan_meet()
        with patch.object(type(teacher.env.user), 'is_google_calendar_synced', return_value=True):
            action = teacher.action_plan_meet()
            self.assertEqual(action['res_id'], teacher.action_plan_meet()['res_id'])
        event = teacher.meet_event_id
        self.assertEqual(event.partner_ids.ids, self.teacher.partner_id.ids)
        self.assertTrue(event._google_values()['conferenceData']['createRequest']['requestId'])
        with self.assertRaises(ValidationError):
            teacher.action_live()
        event.videocall_location = url
        self.assertEqual(teacher.action_live()['url'], url)
        teacher.action_end_live()

    def test_approval_template(self):
        template = self.school['mk.edu.approval.template'].create(dict(name='مرجع-MK', kind='activity',
            approved='مقبول', rejected='مرفوض', needs_reference=True, needs_document=True, needs_location=True,
            reviewer_ids=[(6, 0, [self.director.id])]))
        reg = self.admit()
        case = self.school['mk.edu.care']
        vals = dict(kind='activity', note='رحلة-MK', enrollment_id=reg.id, approval_template_id=template.id)
        request = case.create(dict(vals, approval_min=9, acceptance_text='x'))
        self.assertEqual(request.approval_min, 1)
        self.assertEqual(case.search(template.action_requests()['domain']), request)
        template.approved = 'تغيير'
        with self.assertRaises(ValidationError):
            request.action_approve()
        with self.assertRaises(ValidationError):
            request.approval_min = 2
        with self.assertRaises(ValidationError):
            request.approval_template_id = False
        with self.assertRaises(AccessError):
            template.with_user(self.teacher).action_requests()
        with self.assertRaises(AccessError):
            template.with_user(self.parent).read(['approved'])
        request.write(dict(policy_reference='MK-14', policy_location='المدرسة', policy_document=BinaryBytes(b'file', 'proof-MK.txt')))
        request.action_approve()
        self.assertEqual(request.response, 'مقبول')
        self.assertEqual(request.state, 'done')
        pending = case.create(dict(vals, approval_template_id=False))
        pending.approval_template_id = template
        pending.action_reject()
        self.assertEqual(pending.response, 'مرفوض')
        self.assertEqual(pending.state, 'rejected')
        with self.assertRaises(ValidationError):
            case.create(dict(vals, kind='leave'))
        template.active = False
        with self.assertRaises(ValidationError):
            case.create(vals)

    def test_intake_source(self):
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.request.write({'intake_origin': 'referral', 'intake_referrer': ' '})
        self.request.write(dict(intake_origin='referral', intake_referrer='نادي-MK',
                                intake_campaign='شتاء-MK', previous_program='خامس-MK'))
        self.assertIn(self.request, self.school['mk.edu.admission'].search([('intake_campaign', '=', 'شتاء-MK')]))
        with self.assertRaises(AccessError):
            self.request.with_user(self.parent).read(['intake_referrer'])
        self.admit()
        self.assertEqual(self.request.previous_program, 'خامس-MK')

    def test_approval_options(self):
        template = self.school['mk.edu.approval.template'].create(dict(name='خدمة-MK', kind='property',
            approved='مقبول', rejected='مرفوض', use_amount='required', use_quantity='optional',
            use_payment='required', use_end='optional', reviewer_ids=[(6, 0, [self.director.id])]))
        case = self.school['mk.edu.care'].create(dict(kind='property', note='خدمة-MK',
            enrollment_id=self.admit().id, approval_template_id=template.id))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            case.policy_end = self.today - timedelta(days=1)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            case.policy_amount = -1
        with self.assertRaises(ValidationError):
            case.action_approve()
        case.policy_amount = 100
        with self.assertRaises(ValidationError):
            case.action_approve()
        case.policy_payment = 'REF-MK'
        case.action_approve()
        self.assertEqual(case.state, 'done')

    def test_double_template(self):
        from odoo.tests.common import new_test_user
        reviewer = new_test_user(self.env, login='panel-MK', name='Panel-MK', groups='mk_edu.group_manager',
                                 context={'no_reset_password': True})
        template = self.school['mk.edu.approval.template'].create(dict(name='لجنة-MK', kind='activity',
            approved='موافقة', rejected='رفض', minimum=2, reviewer_ids=[(6, 0, [reviewer.id, self.director.id])]))
        case = self.school['mk.edu.care'].create(dict(kind='activity', note='رحلة-MK',
            enrollment_id=self.admit().id, approval_template_id=template.id))
        case.action_approve()
        self.assertEqual(case.state, 'draft')
        self.assertEqual(case.approve_left, 1)
        self.assertNotEqual(case.response, template.approved)
        with self.assertRaises(ValidationError):
            case.policy_reference = 'تعديل'
        case.with_user(reviewer).action_reject()
        self.assertEqual(case.response, template.rejected)
        self.assertEqual(case.state, 'rejected')

    def test_branch_links(self):
        reg = self.admit()
        self.lessons()
        teacher = self.school['mk.edu.teacher'].search([('user_id', '=', self.teacher.id)], limit=1)
        subject = self.school['mk.edu.subject.cost'].create(dict(name='Science', teacher_id=teacher.id))
        self.school['mk.edu.subject.cost'].create(dict(name='Other-MK', teacher_id=teacher.id))
        other = self.school['mk.edu.campus'].create(dict(name='Other-MK'))
        for key, expected in [('profiles', reg.student_id), ('subjects', subject)]:
            for campus in [self.campus, other]:
                action = campus.with_context(school_link=key).action_school_link()
                records = self.school[action['res_model']].search(action['domain'])
                self.assertEqual(records.ids, expected.ids if campus == self.campus else [])
                with self.assertRaises(AccessError):
                    campus.with_user(self.parent).with_context(school_link=key).action_school_link()

    def test_recurring_transport(self):
        reg = self.admit()
        family = self.link(reg.student_id, self.parent, 'guardian').with_user(self.parent)
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Cycle-MK'})
        model = self.env['fleet.vehicle.model'].create({'name': 'Bus-MK', 'brand_id': brand.id})
        bus = self.env['fleet.vehicle'].create({'model_id': model.id, 'seats': 14})
        contract = self.school['mk.edu.agreement'].create(dict(
            enrollment_id=reg.id, name='Bus-MK', vehicle_id=bus.id, start=self.today - timedelta(days=14),
            end=self.today, amount=150, bill_unit='weeks', bill_every=2))
        contract.action_accept()
        self.assertEqual(contract.invoice_id.state, 'draft')
        self.assertEqual(contract.next_cycle, self.today)
        self.assertEqual(contract.cycle_ids.end, self.today - timedelta(days=1))
        with self.assertRaises(AccessError):
            contract.with_user(self.teacher).action_bill_cycle()
        with self.assertRaises(ValidationError):
            contract.next_cycle = False
        contract.action_pause_cycles()
        self.env['mk.edu.agreement']._cron_bill_cycles()
        self.assertEqual(len(contract.cycle_ids), 1)
        contract.action_pause_cycles()
        self.env['mk.edu.agreement']._cron_bill_cycles()
        self.env['mk.edu.agreement']._cron_bill_cycles()
        self.assertEqual(len(contract.cycle_ids), 2)
        self.assertFalse(contract.next_cycle)
        self.assertEqual(contract.last_cycle, self.today)
        with self.assertRaises(ValidationError):
            contract.action_bill_cycle()
        self.assertFalse(family._portal_data('guardian')[0]['bus_bills'])
        moves = contract._all_bus_moves()
        self.assertEqual(len(moves), 2)
        self.assertTrue(all(m.state == 'draft' for m in moves))
        for item in [reg, reg.student_id, family.with_user(self.director), contract]:
            target, domain = item._school_target('bus_bills')
            self.assertEqual(set(target.search(domain).ids), set(moves.ids))
        moves.action_post()
        self.assertEqual(len(family._portal_data('guardian')[0]['bus_bills']), 2)
        self.assertEqual(reg.student_id.billed_total, sum(moves.mapped('amount_total_signed')))
        future = self.school['mk.edu.agreement'].create(dict(
            enrollment_id=reg.id, name='Next-MK', vehicle_id=bus.id, start=self.today + timedelta(days=1),
            end=self.today + timedelta(days=8), amount=120, bill_unit='months'))
        future.action_accept()
        self.assertFalse(future.invoice_id)
        with self.assertRaises(ValidationError):
            future.action_bill_existing()
        with self.assertRaises(ValidationError):
            future.action_bill_cycle()

    def test_transport_boundaries(self):
        from datetime import date
        preview = self.school['mk.edu.agreement'].new(dict(
            start=date(2028, 1, 31), end=date(2028, 4, 2), bill_unit='months', bill_every=1))
        self.assertEqual(preview._cycle_date(1), date(2028, 2, 29))
        self.assertEqual(preview._cycle_date(2), date(2028, 3, 31))
        self.assertFalse(preview._cycle_date(3))
        preview.update(dict(start=date(2028, 2, 29), end=date(2032, 3, 1), bill_unit='years'))
        self.assertEqual(preview._cycle_date(1), date(2029, 2, 28))
        self.assertEqual(preview._cycle_date(4), date(2032, 2, 29))

    def test_schedule(self):
        from datetime import datetime, time
        one, two = self.lessons()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            one.live_start = datetime.combine(self.today + timedelta(days=1), time(12))
        one.write({'live_subject': 'النقاش-MK', 'live_notes': 'دفتر النشاط', 'live_duration': 30})
        one.with_user(self.teacher).action_live()
        self.assertEqual(one.live_ids.expires - one.live_ids.started, timedelta(minutes=30))
        with self.assertRaises(ValidationError):
            one.live_duration = 20
        one.action_end_live()

    def test_marks_link(self):
        reg = self.admit()
        exam = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='Math',
            kind='exam', name='Assessment-MK', due=self.today, maximum=20, pass_score=10))
        exam.action_prepare_exam()
        self.assertEqual(exam.exam_rows.score_display, 'لم ترصد')
        self.school['mk.edu.grade'].create(dict(enrollment_id=reg.id, subject='Math', assessment=exam.name,
                                                maximum=20, score=0))
        self.assertEqual(exam.exam_rows.score_display, '0 / 20')
        self.assertEqual(exam.exam_rows.result, 'دون الحد')

    def test_future_exam(self):
        self.admit()
        task = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='Art',
            kind='exam', name='Next-MK', due=self.today + timedelta(days=1)))
        task.action_prepare_exam()
        with self.assertRaises(ValidationError):
            task.exam_rows.status = 'present'
        with self.assertRaises(AccessError):
            task.with_user(self.learner).action_prepare_exam()


@tagged('post_install', '-at_install')
class TestLiveWeb(PeriodScenario, HttpCase):
    def test_room(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        first, second = self.lessons()
        self.authenticate('educator', 'educator')
        home = '/my/teacher?section=%s&day=%s' % (self.section.id, self.today)
        page = self.url_open(home, timeout=90)
        url = '/my/teacher/live/%s' % first.id
        form = html.fromstring(page.content).xpath('//form[@action="%s"]' % url)[0]
        token = form.xpath('.//input[@name="csrf_token"]/@value')[0]
        opened = self.url_open(url, data=dict(csrf_token=token), timeout=90)
        self.assertEqual(opened.status_code, 200)
        self.assertIn('/discuss/channel/', opened.url)
        self.authenticate('learner', 'learner')
        page = self.url_open('/my/student?enrollment=%s' % reg.id, timeout=90)
        join = html.fromstring(page.content).xpath('//form[starts-with(@action,"/my/school/live/")]')[0]
        link = join.get('action')
        joined = self.url_open(link, data=dict(csrf_token=join.xpath('.//input[@name="csrf_token"]/@value')[0]), timeout=90)
        self.assertEqual(joined.status_code, 200)
        self.assertEqual(joined.url, opened.url)
        self.authenticate('family', 'family')
        page = self.url_open('/my/parent?enrollment=%s' % reg.id, timeout=90)
        self.assertNotIn('/my/school/live/', page.text)
        self.assertEqual(self.url_open(opened.url, timeout=90).status_code, 404)

    def test_meet_redirect(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        first, second = self.lessons()
        target = 'https://meet.google.com/abc-defg-hij'
        first.write(dict(live_provider='meet', meet_url=target))
        self.authenticate('educator', 'educator')
        home = '/my/teacher?section=%s&day=%s' % (self.section.id, self.today)
        page = self.url_open(home, timeout=90)
        url = '/my/teacher/live/%s' % first.id
        form = html.fromstring(page.content).xpath('//form[@action="%s"]' % url)[0]
        token = form.xpath('.//input[@name="csrf_token"]/@value')[0]
        opened = self.url_open(url, data=dict(csrf_token=token), timeout=90, allow_redirects=False)
        self.assertEqual(opened.headers['Location'], target)
        self.authenticate('learner', 'learner')
        page = self.url_open('/my/student?enrollment=%s' % reg.id, timeout=90)
        self.assertNotIn(target, page.text)
        join = html.fromstring(page.content).xpath('//form[starts-with(@action,"/my/school/live/")]')[0]
        link = join.get('action')
        joined = self.url_open(link, data=dict(csrf_token=join.xpath('.//input[@name="csrf_token"]/@value')[0]),
                               timeout=90, allow_redirects=False)
        self.assertEqual(joined.headers['Location'], target)
        self.authenticate('family', 'family')
        page = self.url_open('/my/parent?enrollment=%s' % reg.id, timeout=90)
        self.assertNotIn(target, page.text)
        token = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')[0]
        denied = self.url_open(link, data=dict(csrf_token=token), timeout=90, allow_redirects=False)
        self.assertEqual(denied.status_code, 404)

    def test_portal_exam(self):
        reg = self.admit()
        self.link(reg.student_id, self.learner, 'student')
        self.link(reg.student_id, self.parent, 'guardian')
        exam = self.school['mk.edu.task'].create(dict(section_id=self.section.id, subject='Art',
            kind='exam', name='Art-MK', due=self.today))
        self.authenticate('educator', 'educator')
        home = '/my/teacher?section=%s&day=%s' % (self.section.id, self.today)
        url = f'/my/teacher/exam/{exam.id}'
        page = self.url_open(home, timeout=90)
        form = html.fromstring(page.content).xpath('//form[@action="%s"]' % url)[0]
        token = form.xpath('.//input[@name="csrf_token"]/@value')[0]
        self.assertEqual(self.url_open(url, data=dict(csrf_token=token, prepare='1'), timeout=90).status_code, 200)
        row = exam.exam_rows
        row.ensure_one()
        vals = {'csrf_token': token, f'status_{row.id}': 'excused'}
        self.assertEqual(self.url_open(url, data=vals, timeout=90).status_code, 400)
        vals[f'note_{row.id}'] = 'Private-MK'
        self.assertEqual(self.url_open(url, data=vals, timeout=90).status_code, 200)
        self.assertEqual(row.status, 'excused')
        parent = self.env['mk.edu.delegation'].with_user(self.parent)
        self.assertFalse(parent._portal_data('guardian')[0]['exam_attendance'])
        exam.action_sign_exam()
        for login, route in [('learner', 'student'), ('family', 'parent')]:
            self.authenticate(login, login)
            result = self.url_open(f'/my/{route}?enrollment={reg.id}', timeout=90)
            self.assertIn('حضور الامتحانات المعتمد', result.text)
            self.assertNotIn('Private-MK', result.text)

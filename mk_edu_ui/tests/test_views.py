from odoo.tools.binary import BinaryBytes
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase

from odoo.addons.mk_edu_school.tests.test_operations import SchoolScenario

from ..dashboard import SECTIONS


class TestDepartments(SchoolScenario, TransactionCase):
    def test_action_views(self):
        for _, entries in SECTIONS:
            for xmlid, _, _ in entries:
                with self.subTest(menu=xmlid):
                    action = self.env.ref(xmlid).action
                    self.assertTrue(action.exists())
                    model = self.env[action.res_model]
                    data = model.get_views(action.views, {'action_id': action.id})
                    for _, mode in action.views:
                        self.assertTrue(data['views'][mode]['arch'])

    def test_role_cards(self):
        def cards(user):
            board = self.env['mk.edu.dashboard'].with_user(user).overview()
            return {card['key']: card for group in board['groups'] for card in group['cards']}

        staff = cards(self.teacher)
        self.assertIn('mk_edu_school.lesson_menu', staff)
        self.assertNotIn('mk_edu_school.admission_menu', staff)
        self.assertNotIn('mk_edu_ui.document_menu', staff)
        self.assertNotIn('mk_edu_ui.accounts_menu', staff)
        with self.assertRaises(AccessError):
            cards(self.learner)
        self.assertIn('mk_edu_ui.document_menu', cards(self.director))
        before = staff['mk_edu_ui.exam_menu']['count']
        self.school['mk.edu.task'].create({
            'name': 'Geometry-MK', 'section_id': self.section.id, 'subject': 'Math',
            'kind': 'exam', 'due': self.today, 'maximum': 10,
        })
        after = cards(self.teacher)
        self.assertEqual(after['mk_edu_ui.exam_menu']['count'], before + 1)
        self.assertEqual(after['mk_edu_ui.homework_menu']['count'], staff['mk_edu_ui.homework_menu']['count'])

    def test_new_records(self):
        self.request.tuition = 0
        record = self.admit()
        self.assertEqual(self.campus.learners, 1)
        project = self.school['mk.edu.project'].create({
            'name': 'Paper-MK', 'supervisor_id': self.teacher.id, 'due': self.today,
            'enrollment_id': record.id,
        })
        project.state = 'review'
        placement = self.school['mk.edu.placement'].create({
            'name': 'Summer-MK', 'partner_id': self.director.partner_id.id,
            'start': self.today, 'end': self.today, 'student_ids': [(6, 0, record.student_id.ids)],
        })
        self.assertEqual(placement.student_ids, record.student_id)
        task = self.school['mk.edu.task'].create({
            'name': 'Numbers-MK', 'section_id': self.section.id, 'subject': 'Math',
            'kind': 'quiz', 'due': self.today, 'maximum': 10,
        })
        sheet = self.school['mk.edu.sheet'].create({
            'name': 'A-MK', 'task_id': task.id, 'questions': 10,
        })
        doc = self.school['mk.edu.document'].create({
            'name': 'Entry-MK', 'admission_id': self.request.id, 'file': BinaryBytes(b'TEST', 'Entry-MK.txt'),
        })
        for item in (project, placement, sheet, doc):
            self.assertTrue(item.with_user(self.director).has_access('read'))
            self.assertFalse(item.with_user(self.teacher).has_access('read'))
            self.assertFalse(item.with_user(self.parent).has_access('read'))
        homework = task.copy({'name': 'Homework-MK', 'kind': 'homework'})
        with self.assertRaises(ValidationError):
            sheet.task_id = homework


    def test_week_navigation(self):
        board = self.env['mk.edu.dashboard'].with_user(self.teacher)
        week = board.timetable()
        self.assertEqual(len(week['days']), 7)
        self.assertEqual(week['start'].weekday(), 5)
        self.assertEqual(board.timetable(week['next'])['prev'], week['start'])
        self.assertIn(self.section.id, [s['id'] for s in week['sections']])
        with self.assertRaises(AccessError):
            board.with_user(self.parent).timetable()

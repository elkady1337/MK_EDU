"""Synthetic two-year scenario for isolated databases. The caller owns the transaction."""
from datetime import timedelta

from odoo import Command, fields


def _collect(record, code, today):
    school = record.env
    journal = school['account.journal'].create({'name': f'خزينة التدريب {code}-MK', 'code': code, 'type': 'cash'})
    method = journal.inbound_payment_method_line_ids[:1]
    method.payment_account_id = journal.default_account_id
    record.action_invoice()
    invoice = record.invoice_id
    invoice.action_post()
    balances = []
    for _ in range(2):
        school['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({
            'payment_date': today, 'journal_id': journal.id, 'payment_method_line_id': method.id,
            'amount': invoice.amount_total / 2,
        }).action_create_payments()
        balances.append(invoice.amount_residual)
    return balances


def _services(record, code, today):
    school = record.env
    campus = record.section_id.campus_id
    book = school['mk.edu.book'].create({'name': 'أطلس العالم-MK', 'barcode': code})
    loan = school['mk.edu.loan'].create({'enrollment_id': record.id, 'book_id': book.id, 'issued': today, 'due': today})
    room = school['mk.edu.room'].create({'name': 'سكن الطلاب-MK', 'kind': 'bed', 'campus_id': campus.id, 'capacity': 2})
    stay = school['mk.edu.stay'].create({'room_id': room.id, 'bed': 1, 'enrollment_id': record.id})
    product = school['product.product'].create({'name': 'وجبة الغداء-MK'})
    meal = school['mk.edu.meal'].create({'enrollment_id': record.id, 'product_id': product.id})
    brand = school['fleet.vehicle.model.brand'].create({'name': f'حافلات {code}-MK'})
    model = school['fleet.vehicle.model'].create({'name': 'حافلة مدرسية-MK', 'brand_id': brand.id})
    bus = school['fleet.vehicle'].create({'model_id': model.id, 'seats': 12, 'license_plate': code + '-MK'})
    driver = school['res.partner'].create({'name': 'سائق التدريب-MK'})
    trip = school['mk.edu.trip'].create({
        'name': 'خط العودة-MK', 'vehicle_id': bus.id, 'capacity': 10, 'departure': fields.Datetime.now(),
        'driver_id': driver.id, 'supervisor_id': school.uid,
    })
    rider = school['mk.edu.passenger'].create({
        'trip_id': trip.id, 'enrollment_id': record.id, 'seat': 1, 'stop': 'الميدان',
        'collector_id': record.student_id.guardian_id.id,
    })
    opened = record.service_count
    meal.action_serve()
    loan.action_return()
    stay.action_leave()
    rider.action_board()
    rider.action_deliver()
    return opened


def _roll(record, room, date, period):
    year = record.year_id
    term = record.env['mk.edu.term'].create({
        'name': 'الفصل الأخير-MK', 'year_id': year.id, 'start': year.date_start, 'end': year.date_end,
    })
    record.env['mk.edu.lesson'].create({
        'name': 'الرياضيات-MK', 'section_id': record.section_id.id, 'room_id': room.id,
        'date': date, 'period': period, 'term_id': term.id,
    }).action_roll()


def journey(school, code, teacher=None, *, period=1, student_name='نور التجريبية-MK'):
    today = fields.Date.context_today(school['mk.edu.meal'])
    campus = school['mk.edu.campus'].create({'name': f'مدرسة النيل التجريبية {code}-MK'})
    room = school['mk.edu.room'].create({'name': 'قاعة العلوم-MK', 'campus_id': campus.id, 'capacity': 30})
    sections = []
    for label, days, final in [('الثاني الثانوي', 365, False), ('الثالث الثانوي', 0, True)]:
        end = today - timedelta(days=days)
        year = school['mk.edu.year'].create({
            'name': f'دفعة {end.year} {code}-MK', 'date_start': end - timedelta(days=275), 'date_end': end,
        })
        sections.append(school['mk.edu.section'].create({
            'name': label + ' أ-MK', 'year_id': year.id, 'teacher_id': (teacher or school.user).id, 'campus_id': campus.id,
            'terminal': final, 'weighted': final, 'pass_mark': 50,
        }))
    guardian = school['res.partner'].create({'name': 'ولي أمر تجريبي-MK'})
    request = school['mk.edu.admission'].create({
        'name': student_name, 'number': code + '-MK', 'birth_date': '2009-01-03',
        'section_id': sections[0].id, 'guardian_id': guardian.id, 'tuition': 1000, 'discount': 100,
        'interview': fields.Datetime.now() - timedelta(days=650), 'decision': 'قبول بمنحة كاملة للسنة الأولى',
    })
    request.action_review()
    request.action_wait()
    request.action_accept()
    first = request.enrollment_id
    _roll(first, room, first.year_id.date_end, period)
    grade = school['mk.edu.grade'].create({
        'enrollment_id': first.id, 'subject': 'رياضيات', 'date': first.year_id.date_end,
        'assessment': 'اختبار نهاية السنة-MK', 'score': 47, 'maximum': 100,
    })
    first.action_complete()
    first.action_publish()
    school['mk.edu.review'].create({
        'grade_id': grade.id, 'kind': 'resit', 'reason': 'عدم اجتياز الدور الأول',
        'response': 'اجتياز الدور الثاني', 'new_score': 75,
    }).action_accept()
    first.next_section_id = sections[1]
    first.action_promote()
    record = first.successor_id
    terms = school['account.payment.term'].create({
        'name': f'قسطان {code}-MK', 'line_ids': [
            Command.create({'value': 'percent', 'value_amount': 50, 'nb_days': days}) for days in (0, 30)
        ],
    })
    record.write({'tuition': 1000, 'discount': 10, 'term_id': terms.id})
    record.action_enroll()
    balances = _collect(record, code, today)
    _roll(record, room, today, period)
    opened = _services(record, code, today)
    school['mk.edu.care'].create({
        'enrollment_id': record.id, 'date': today, 'kind': 'activity',
        'note': 'المشاركة في معرض العلوم', 'response': 'تم التكريم',
    }).action_approve()
    for name, kind, weight, maximum, score in [('واجب', 'homework', 30, 20, 16), ('نهائي', 'exam', 70, 100, 95)]:
        task = school['mk.edu.task'].create({
            'name': name + '-MK', 'subject': 'رياضيات', 'section_id': record.section_id.id,
            'due': today, 'kind': kind, 'weight': weight, 'maximum': maximum,
        })
        school['mk.edu.submission'].create({
            'task_id': task.id, 'enrollment_id': record.id, 'answer': 'حل التمارين', 'score': score,
        }).action_mark()
    record.action_complete()
    record.action_publish()
    record.action_graduate()
    return request, record, balances, opened

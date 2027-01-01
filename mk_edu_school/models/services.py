from odoo import api, fields, models
from odoo.exceptions import ValidationError


class Campus(models.Model):
    _name = 'mk.edu.campus'
    _inherit = 'mk.edu.record'
    _description = 'فرع المدرسة'

    name = fields.Char('الفرع', required=True)
    address = fields.Char('العنوان')
    _unique = models.Constraint('UNIQUE(company_id, name)', 'فرع مكرر.')


class Room(models.Model):
    _name = 'mk.edu.room'
    _inherit = 'mk.edu.record'
    _description = 'قاعة أو غرفة'
    _fixed_fields = {'company_id', 'campus_id', 'kind', 'capacity'}

    name = fields.Char('اسم الغرفة', required=True)
    campus_id = fields.Many2one('mk.edu.campus', 'الفرع', required=True, check_company=True)
    kind = fields.Selection([('class', 'قاعة دراسة'), ('bed', 'سكن')], required=True, default='class', string='النوع')
    capacity = fields.Integer('السعة', required=True)
    _positive = models.Constraint('CHECK(capacity > 0)', 'راجع السعة.')
    _unique = models.Constraint('UNIQUE(campus_id, name)', 'غرفة مكررة.')


class Ride(models.Model):
    _name = 'mk.edu.trip'
    _inherit = 'mk.edu.record'
    _description = 'رحلة مدرسية'
    _fixed_fields = {'company_id', 'vehicle_id', 'departure', 'capacity'}

    name = fields.Char('خط السير', required=True)
    vehicle_id = fields.Many2one('fleet.vehicle', 'الحافلة', required=True, check_company=True)
    driver_id = fields.Many2one('res.partner', 'السائق', required=True, check_company=True)
    supervisor_id = fields.Many2one('res.users', 'المشرف', required=True, check_company=True)
    departure = fields.Datetime('التحرك', required=True)
    capacity = fields.Integer('مقاعد الطلاب', required=True)
    _unique = models.Constraint('UNIQUE(vehicle_id, departure)', 'الحافلة محجوزة.')
    _positive = models.Constraint('CHECK(capacity > 0)', 'راجع عدد المقاعد.')

    @api.constrains('vehicle_id', 'capacity')
    def _check_capacity(self):
        for trip in self:
            if trip.capacity > trip.vehicle_id.seats:
                raise ValidationError(self.env._('السعة تتجاوز عدد مقاعد المركبة.'))


class Service(models.AbstractModel):
    _name = 'mk.edu.service'
    _inherit = 'mk.edu.workflow'
    _description = 'خدمة لطالب'
    _rec_name = 'enrollment_id'
    _fixed_fields = {'company_id', 'enrollment_id'}

    enrollment_id = fields.Many2one('mk.edu.enrollment', 'القيد', check_company=True, required=True,
                                    domain=[('state', '=', 'active')])

    def _active(self, date):
        self.enrollment_id.check_access('read')
        self.enrollment_id.lock_for_update(allow_referencing=True)
        year = self.enrollment_id.year_id
        if self.enrollment_id.state != 'active' or not year.date_start <= date <= year.date_end:
            raise ValidationError(self.env._('يلزم قيد نشط في تاريخ الخدمة.'))


class Passenger(models.Model):
    _name = 'mk.edu.passenger'
    _inherit = 'mk.edu.service'
    _description = 'راكب الحافلة'
    _fixed_fields = {'company_id', 'enrollment_id', 'trip_id', 'seat', 'stop'}

    trip_id = fields.Many2one('mk.edu.trip', 'الرحلة', required=True, check_company=True)
    seat = fields.Integer('المقعد', required=True)
    stop = fields.Char('المحطة', required=True)
    collector_id = fields.Many2one('res.partner', 'المستلم', check_company=True)
    state = fields.Selection([('draft', 'حجز'), ('aboard', 'على الحافلة'), ('done', 'تم التسليم')],
                             default='draft', required=True, readonly=True, string='الحالة')
    _seat = models.Constraint('UNIQUE(trip_id, seat)', 'المقعد محجوز.')
    _student = models.Constraint('UNIQUE(trip_id, enrollment_id)', 'الطالب مسجل في الرحلة.')

    @api.constrains('trip_id', 'seat', 'enrollment_id')
    def _check_trip(self):
        for passenger in self:
            passenger._active(fields.Datetime.context_timestamp(passenger, passenger.trip_id.departure).date())
            if not 1 <= passenger.seat <= passenger.trip_id.capacity:
                raise ValidationError(self.env._('رقم المقعد خارج سعة الحافلة.'))

    def action_board(self):
        self._require('draft')
        self._check_trip()
        self._transition(state='aboard')

    def action_deliver(self):
        self._require('aboard')
        student = self.enrollment_id.student_id
        if self.collector_id != student.guardian_id and not student._can_collect(self.collector_id):
            raise ValidationError(self.env._('يجب تسجيل مستلم مفوض.'))
        self._transition(state='done')


class Book(models.Model):
    _name = 'mk.edu.book'
    _inherit = 'mk.edu.record'
    _description = 'نسخة كتاب'
    _rec_names_search = ['name', 'barcode']

    name = fields.Char('العنوان', required=True)
    barcode = fields.Char('الباركود', required=True)
    author = fields.Char('المؤلف')
    shelf = fields.Char('الرف')
    _unique = models.Constraint('UNIQUE(company_id, barcode)', 'الباركود مسجل.')

    @api.depends('barcode', 'name')
    def _compute_display_name(self):
        for book in self:
            book.display_name = f'{book.barcode} · {book.name}'


class Loan(models.Model):
    _name = 'mk.edu.loan'
    _inherit = 'mk.edu.service'
    _description = 'إعارة كتاب'
    _controlled = {'state': 'draft', 'returned': False}
    _fixed_fields = {'company_id', 'enrollment_id', 'book_id', 'issued', 'due'}

    book_id = fields.Many2one('mk.edu.book', 'النسخة', required=True, check_company=True)
    issued = fields.Date('الإعارة', required=True, default=fields.Date.context_today)
    due = fields.Date('الاستحقاق', required=True)
    returned = fields.Date('الإرجاع', readonly=True)
    state = fields.Selection([('draft', 'معار'), ('done', 'تم الرد')], default='draft',
                             required=True, readonly=True, string='الحالة')
    _dates = models.Constraint('CHECK(due >= issued)', 'موعد الرد يسبق الإعارة.')
    _available = models.UniqueIndex("(book_id) WHERE state = 'draft'", 'النسخة معارة بالفعل.')

    @api.constrains('issued', 'enrollment_id')
    def _check_issued(self):
        for loan in self:
            loan._active(loan.issued)
            if loan.issued > fields.Date.context_today(loan):
                raise ValidationError(self.env._('الإعارة لا تبدأ في المستقبل.'))

    def action_return(self):
        self._require('draft')
        self._transition(state='done', returned=fields.Date.context_today(self))


class Resource(models.Model):
    _name = 'mk.edu.resource'
    _inherit = 'mk.edu.record'
    _description = 'مصدر رقمي'
    _fixed_fields = {'company_id', 'section_id'}

    name = fields.Char('العنوان', required=True)
    section_id = fields.Many2one('mk.edu.section', 'الشعبة', required=True, check_company=True)
    category = fields.Char('التصنيف', required=True)
    url = fields.Char('رابط المحتوى', required=True)
    published = fields.Boolean('متاح للأسرة')

    @api.constrains('url')
    def _check_url(self):
        for resource in self:
            if not resource.url.startswith('https://'):
                raise ValidationError(self.env._('أدخل رابط HTTPS.'))


class Meal(models.Model):
    _name = 'mk.edu.meal'
    _inherit = 'mk.edu.service'
    _description = 'وجبة طالب'
    _fixed_fields = {'company_id', 'enrollment_id', 'date', 'product_id', 'quantity'}

    date = fields.Date('تاريخ الوجبة', required=True, default=fields.Date.context_today)
    product_id = fields.Many2one('product.product', 'الوجبة', required=True, check_company=True)
    quantity = fields.Integer('الكمية', default=1, required=True)
    state = fields.Selection([('draft', 'مطلوب'), ('done', 'تم التسليم'), ('rejected', 'ملغي')],
                             required=True, readonly=True, default='draft', string='الحالة')
    _quantity = models.Constraint('CHECK(quantity > 0)', 'الكمية غير صحيحة.')

    @api.constrains('date', 'enrollment_id')
    def _check_meal(self):
        for meal in self:
            meal._active(meal.date)

    def action_serve(self):
        self._require('draft')
        self._active(self.date)
        if self.date != fields.Date.context_today(self):
            raise ValidationError(self.env._('التسليم في يوم الوجبة فقط.'))
        self._transition(state='done')

    def action_cancel(self):
        self._require('draft')
        self._transition(state='rejected')


class Stay(models.Model):
    _name = 'mk.edu.stay'
    _inherit = 'mk.edu.service'
    _description = 'إقامة طالب'
    _fixed_fields = {'company_id', 'enrollment_id', 'room_id', 'bed', 'arrival'}
    _controlled = {'state': 'draft', 'departure': False}

    room_id = fields.Many2one('mk.edu.room', 'الغرفة', required=True, check_company=True, domain=[('kind', '=', 'bed')])
    bed = fields.Integer('السرير', required=True)
    arrival = fields.Date('التسكين', required=True, default=fields.Date.context_today)
    departure = fields.Date('الإخلاء', readonly=True)
    state = fields.Selection([('draft', 'مقيم'), ('done', 'غادر')], default='draft',
                             required=True, readonly=True, string='الحالة')
    _bed = models.UniqueIndex("(room_id, bed) WHERE state = 'draft'", 'السرير مشغول.')
    _student = models.UniqueIndex("(enrollment_id) WHERE state = 'draft'", 'الطالب مقيم بالفعل.')

    @api.constrains('room_id', 'bed', 'arrival', 'enrollment_id')
    def _check_room(self):
        for stay in self:
            stay._active(stay.arrival)
            if (stay.room_id.kind != 'bed' or not 1 <= stay.bed <= stay.room_id.capacity
                    or stay.arrival > fields.Date.context_today(stay)):
                raise ValidationError(self.env._('راجع الغرفة والسعة وتاريخ الوصول.'))

    def action_leave(self):
        self._require('draft')
        self._transition(state='done', departure=fields.Date.context_today(self))

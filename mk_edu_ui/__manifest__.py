{
    'name': 'MK Schools | مساحة إدارة المدرسة',
    'version': '20.0.1.1.0',
    'license': 'LGPL-3',
    'author': 'M-Elkady',
    'depends': ['mk_edu_school', 'event', 'calendar'],
    'data': [
        'security/ir.access.csv',
        'views/records.xml',
        'views/departments.xml',
    ],
    'assets': {'web.assets_backend': ['mk_edu_ui/static/src/*']},
}

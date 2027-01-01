{
    'name': 'MK School Operations | إدارة المدرسة',
    'version': '20.0.1.4.0',
    'external_dependencies': {'python': ['vobject']},
    'author': 'M-Elkady',
    'license': 'LGPL-3',
    'depends': ['mk_edu', 'portal', 'account', 'hr', 'fleet', 'survey', 'website_slides'],
    'data': [
        'security/groups.xml',
        'security/ir.access.csv',
        'views/operations.xml',
        'views/enrollment.xml',
        'views/lifecycle.xml',
        'views/portal.xml',
        'views/teacher.xml',
    ],
}

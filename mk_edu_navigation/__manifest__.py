{
    'name': 'MK Schools | ملفات المدرسة والأزرار الذكية',
    'version': '20.0.6.1.0',
    'depends': ['mk_edu_omr', 'google_calendar'],
    'author': 'M-Elkady',
    'license': 'LGPL-3',
    'data': ['security/ir.access.csv', 'views/profiles.xml', 'views/links.xml', 'views/periods.xml', 'views/features.xml', 'views/community.xml', 'views/depth.xml', 'views/operations.xml', 'views/classroom.xml', 'views/approvals.xml'],
    'post_init_hook': 'prepare_profiles',
    'assets': {'web.assets_backend': ['mk_edu_navigation/static/src/*']},
}

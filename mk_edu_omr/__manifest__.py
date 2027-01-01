{
    'name': 'MK Schools | التصحيح الضوئي',
    'version': '20.0.1.2.0',
    'author': 'M-Elkady',
    'license': 'LGPL-3',
    'depends': ['mk_edu_ui'],
    'external_dependencies': {'python': ['numpy', 'opencv-python-headless', 'pypdfium2', 'qrcode', 'arabic-reshaper', 'python-bidi']},
    'data': ['security/ir.access.csv', 'views/omr.xml'],
}

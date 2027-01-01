from . import profiles
from . import links
from . import dashboard
from . import notices
from . import periods
from . import features
from . import papers
from . import community
from . import depth
from . import operations
from . import gradebook


def prepare_profiles(env):
    env['mk.edu.section'].with_context(active_test=False).search([])._prepare_profiles()

from . import classroom
from . import approvals

from . import billing

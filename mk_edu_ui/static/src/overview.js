import { Component, onWillStart, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class SchoolOverview extends Component {
    static template = "mk_edu_ui.Overview";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.actions = useService("action");
        const orm = useService("orm");
        onWillStart(async () => {
            this.board = await orm.call("mk.edu.dashboard", "overview", []);
        });
    }
}

registry.category("actions").add("mk_edu_ui.overview", SchoolOverview);

import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class SchoolWeek extends Component {
    static template = "mk_edu_ui.Week";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.actions = useService("action");
        this.orm = useService("orm");
        this.state = proxy({ week: null, section: false });
        this.request = 0;
        onWillStart(() => this.load(false));
    }

    async load(date, section = this.state.section) {
        const version = ++this.request;
        const week = await this.orm.call("mk.edu.dashboard", "timetable", [date, section]);
        if (version === this.request) {
            this.state.week = week;
            this.state.section = section;
        }
    }

    open(id) {
        return this.actions.doAction({
            type: "ir.actions.act_window",
            res_model: "mk.edu.lesson",
            res_id: id,
            views: [[false, "form"]],
            target: "new",
        }, { onClose: () => this.load(this.state.week.start) });
    }
}
registry.category("actions").add("mk_edu_ui.week", SchoolWeek);

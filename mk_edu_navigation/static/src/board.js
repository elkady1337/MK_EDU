import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

class SchoolMetrics extends Component {
    static template = "mk_edu_navigation.Board";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.orm = useService("orm");
        this.actions = useService("action");
        this.library = this.props.action.tag === "mk_edu_navigation.library";
        this.intake = this.props.action.tag === "mk_edu_navigation.admissions";
        this.state = proxy({ data: null, filter: this.intake ? false : "month" });
        this.version = 0;
        onWillStart(() => this.load(this.state.filter));
    }

    async load(value) {
        const version = ++this.version;
        if (this.intake && value) {
            value = Number(value);
        }
        if (this.library) {
            this.state.data = await this.orm.call("mk.edu.dashboard", "media_overview", []);
            return;
        }
        const method = this.intake ? "admissions_summary" : "indicators_period";
        const data = await this.orm.call("mk.edu.dashboard", method, [value]);
        if (version === this.version) {
            this.state.filter = this.intake ? data.selected : value;
            this.state.data = data;
        }
    }

    addBook(media) {
        return this.actions.doAction({
            type: "ir.actions.act_window",
            res_model: "mk.edu.book",
            views: [[false, "form"]],
            context: { default_media: media },
        });
    }

    openMetric(row) {
        return this.actions.doAction({
            name: row.name,
            type: "ir.actions.act_window",
            res_model: row.model,
            domain: row.domain,
            views: [[false, "list"], [false, "form"]],
            context: { create: false },
        });
    }

    async openStage(id, key) {
        const action = await this.orm.call("mk.edu.section", "action_school_link", [[id]], {
            context: { school_link: key === "done" ? "accepted" : key === "rejected" ? "refused" : key },
        });
        return this.actions.doAction(action);
    }
}

registry.category("actions").add("mk_edu_navigation.admissions", SchoolMetrics);
registry.category("actions").add("mk_edu_navigation.analysis", SchoolMetrics);
registry.category("actions").add("mk_edu_navigation.library", SchoolMetrics);

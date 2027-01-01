(() => {
    const filters = document.querySelector(".filters");
    const tasks = [...document.querySelectorAll("#work .task")];
    function focusSection() {
        const id = location.hash.slice(1);
        const section = document.getElementById(id);
        if (section?.classList.contains("task")) {
            if (section.hidden) {
                filters?.querySelector('[data-filter="all"]')?.click();
            }
            section.open = true;
            section.scrollIntoView({block: "nearest"});
        }
        for (const link of document.querySelectorAll(".links a")) {
            link.classList.toggle("selected", link.hash === (location.hash || "#work"));
        }
    }
    window.addEventListener("hashchange", focusSection);
    focusSection();
    if (!filters) return;
    filters.hidden = false;
    for (const button of filters.querySelectorAll("button")) {
        button.addEventListener("click", () => {
            const filter = button.dataset.filter;
            for (const option of filters.querySelectorAll("button")) {
                option.setAttribute("aria-pressed", String(button === option));
            }
            for (const task of tasks) {
                const state = task.dataset.state;
                task.hidden = filter !== "all" && state !== filter && !(filter === "sent" && state === "marked");
            }
            document.getElementById("no-match").hidden = tasks.some(task => !task.hidden);
        });
    }
})();

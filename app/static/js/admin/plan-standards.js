// Профстандарты в разрезе учебного плана: ОТФ и ТФ, связанные с его компетенциями.

import { api, h } from "../core.js";

export async function planStandardsView(direction) {
  const standards = await api(`/directions/${direction.id}/standards`);
  if (!standards.length) {
    return h("p", { class: "muted" }, "У плана пока нет связей ТФ ⇒ компетенции – профстандарты появятся, когда они будут заданы.");
  }
  return standards.map((s) => h("div", { class: "card" },
    h("h2", {}, `${s.code} ${s.name}`),
    s.general_functions.map((g) => [
      h("h3", {}, `ОТФ ${g.code}. ${g.name} `, h("span", { class: "muted small" }, `(уровень ${g.qualification_level})`)),
      h("div", { class: "table-wrap" },
        h("table", {},
          h("tr", {}, h("th", {}, "ТФ"), h("th", {}, "Название"), h("th", {}, "Компетенции плана")),
          g.functions.map((f) => h("tr", {},
            h("td", {}, f.code),
            h("td", { class: "wrap main" }, f.name),
            h("td", {}, f.competency_codes.join(", ")))))),
    ])));
}

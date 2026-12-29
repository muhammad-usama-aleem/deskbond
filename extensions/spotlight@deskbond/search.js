// What Spotlight does with search results, apart from GNOME (so it can be tested on its own: spotlight_test.js).

// As GNOME's own search splits what you type.
export function termsOf(text) {
    text = text.trim();
    return text ? text.split(/\s+/) : [];
}

// Apps by how well their name matches what was typed (GNOME's own order otherwise: a stable sort).
export function rankApps(rows, terms) {
    const query = terms.join(' ').toLowerCase();
    const rank = name => {
        name = name.toLowerCase();
        return name === query ? 0 : name.startsWith(query) ? 1 : name.split(/\s+/).some(w => w.startsWith(query)) ? 2 : 3;
    };
    return [...rows].sort((a, b) => rank(a.name) - rank(b.name));
}

// The first result shown big at the top: a calculation's answer if there is one (you asked a sum), else
// the best app, else the first result of all. groups: [{kind, rows}] in display order.
export function topHit(groups) {
    const first = kind => groups.find(g => g.kind === kind && g.rows.length);
    const group = first('calculator') ?? first('apps') ?? groups.find(g => g.rows.length);
    return group ? {group, row: group.rows[0]} : null;
}

// The calculator answers "12*7" with " = 84" (and a separate Copy item): shown as the Mac does, the answer big with
// the sum under it; Enter copies the answer. Returns the rows to show for one of its results.
export function tidyCalculation(meta) {
    if (meta.id.startsWith('copy-to-clipboard-'))
        return [];
    const m = /^\s*=\s*(.+)$/.exec(meta.description ?? '');
    return m ? [{...meta, name: m[1], description: meta.name, answer: m[1]}] : [meta];
}

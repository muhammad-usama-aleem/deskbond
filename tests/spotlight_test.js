// Spotlight's result rules (search.js), without GNOME: what you type, which app comes first, the top hit, and the
// calculator's answers. Run: gjs -m spotlight_test.js
import GLib from 'gi://GLib';
const here = GLib.path_get_dirname(GLib.filename_from_uri(import.meta.url)[0]);
const stage = `${here}/../extensions/spotlight@deskbond/search.js`;
const {termsOf, rankApps, topHit, tidyCalculation} = await import(GLib.file_test(stage, GLib.FileTest.EXISTS)
    ? `file://${stage}` : `file://${GLib.get_home_dir()}/.local/share/gnome-shell/extensions/spotlight@deskbond/search.js`);
let passed = 0, all = 0;
const check = (name, good, detail = '') => {
    all++; if (good) passed++;
    print(`${good ? 'pass' : 'FAIL'}  spotlight: ${name}${good ? '' : `   [${JSON.stringify(detail)}]`}`);
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

check('typing is split as GNOME splits it', same(termsOf('  5 km  in\tmiles '), ['5', 'km', 'in', 'miles']));
check('nothing typed, or only spaces: no search', same(termsOf(''), []) && same(termsOf('   '), []));
const apps = ['NVIDIA X Server Settings', 'Settings', 'Firmware Settings', 'Settings Manager', 'Text Editor'].map(name => ({name, id: name}));
const ranked = rankApps(apps, ['settings']).map(r => r.name);
check('"settings": Settings first, then names starting so, then a word starting so, then the rest in GNOME\'s order',
    same(ranked, ['Settings', 'Settings Manager', 'NVIDIA X Server Settings', 'Firmware Settings', 'Text Editor']), ranked);
check('case does not matter', rankApps(apps, ['SETTINGS'])[0].name === 'Settings');
check('two words: the whole phrase counts', rankApps([{name: 'Text Editor'}, {name: 'Editor Text'}], ['editor', 'text'])[0].name === 'Editor Text');
check('no match at all: GNOME\'s order kept', same(rankApps(apps, ['zzz']).map(r => r.name), apps.map(r => r.name)));
check('the list given is not changed', apps[0].name === 'NVIDIA X Server Settings');
const g = (kind, ...names) => ({kind, rows: names.map(name => ({name}))});
check('a sum beats an app for the top hit', topHit([g('apps', 'Calculator'), g('calculator', '84')]).row.name === '84');
check('else the best app', topHit([g('apps', 'Settings'), g('settings', 'Wi-Fi'), g('calculator')]).row.name === 'Settings');
check('else the first result of all', topHit([g('apps'), g('calculator'), g('files', 'notes.txt')]).row.name === 'notes.txt');
check('nothing anywhere: no top hit', topHit([g('apps'), g('files')]) === null && topHit([]) === null);
const sum = tidyCalculation({id: '12*7', name: '12*7', description: ' = 84'});
check('the calculator: the answer big, the sum under it, kept for Enter to copy',
    sum.length === 1 && sum[0].name === '84' && sum[0].description === '12*7' && sum[0].answer === '84', sum);
check('its separate Copy item is left out', same(tidyCalculation({id: 'copy-to-clipboard-12*7', name: 'Copy', clipboardText: '84'}), []));
check('units too', tidyCalculation({id: '5 km in miles', name: '5 km in miles', description: ' = 3.106855961'})[0].name === '3.106855961');
const odd = tidyCalculation({id: 'x', name: 'x', description: 'no answer'});
check('anything else from it: shown as it came, nothing to copy', odd.length === 1 && odd[0].name === 'x' && !odd[0].answer);
check('a missing description: no crash', tidyCalculation({id: 'y', name: 'y'})[0].name === 'y');
print(`spotlight: ${passed} of ${all} passed`);
if (passed !== all)
    imports.system.exit(1);

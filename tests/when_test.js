// gjs -m when_test.js
import {parse} from '../extensions/island@deskbond/when.js';
import System from 'system';
const now = new Date(2026, 11, 17, 12, 41);  // a Thursday
const f = d => d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` : '-';
const T = [
    ['call mum 6pm', 'Call mum|2026-12-17 18:00'], ['call mum 6 pm', 'Call mum|2026-12-17 18:00'],
    ['call mum at 6', 'Call mum|2026-12-17 18:00'], ['call mum at 11', 'Call mum|2026-12-17 23:00'],
    ['call mum 9am', 'Call mum|2026-12-18 09:00'], ['tomorrow 9am dentist', 'Dentist|2026-12-18 09:00'],
    ['dentist tomorrow at 9', 'Dentist|2026-12-18 09:00'], ['dentist tomorrow at 3', 'Dentist|2026-12-18 15:00'],
    ['in 20 min tea', 'Tea|2026-12-17 13:01'], ['tea in 20 minutes', 'Tea|2026-12-17 13:01'], ['tea in 5m', 'Tea|2026-12-17 12:46'],
    ['tea in an hour', 'Tea|2026-12-17 13:41'], ['tea in half an hour', 'Tea|2026-12-17 13:11'], ['tea in 1h30', 'Tea|2026-12-17 14:11'],
    ['tea in 1 hour 30 min', 'Tea|2026-12-17 14:11'], ['tea in 1.5 hours', 'Tea|2026-12-17 14:11'], ['in 12 hours check', 'Check|2026-12-18 00:41'],
    ['pay rent in 3 days', 'Pay rent|2026-12-20 allday'], ['review in 2 weeks 10:00', 'Review|2026-12-31 10:00'],
    ['friday 14:30 standup', 'Standup|2026-12-18 14:30'], ['next friday 14:30 standup', 'Standup|2026-12-25 14:30'],
    ['thursday 6pm gym', 'Gym|2026-12-17 18:00'], ['thursday 9am gym', 'Gym|2026-12-24 09:00'], ['monday morning call bank', 'Call bank|2026-12-21 09:00'],
    ['next monday 10am', 'Reminder|2026-12-21 10:00'], ['next sunday', 'Reminder|2026-12-27 allday'],
    ['mon 9am call', 'Call|2026-12-21 09:00'], ['meeting on sat', 'Meeting|2026-12-19 allday'], ['trip sat', 'Trip|2026-12-19 allday'],
    ['buy sun cream 6pm', 'Buy sun cream|2026-12-17 18:00'], ['wed the couple', 'why:Add a time, like 6pm, or a day'],
    ['dinner tonight', 'Dinner|2026-12-17 20:00'], ['dinner tonight at 9', 'Dinner|2026-12-17 21:00'], ['dinner tomorrow evening', 'Dinner|2026-12-18 19:00'],
    ['lunch noon', 'Lunch|2026-12-18 12:00'], ['lunch tomorrow noon', 'Lunch|2026-12-18 12:00'], ['new year midnight', 'New year|2026-12-18 00:00'],
    ['dec 31 midnight', 'Reminder|2027-01-01 00:00'], ['backup 12am', 'Backup|2026-12-18 00:00'], ['lunch 12pm', 'Lunch|2026-12-18 12:00'], ['lunch 12:50 pm', 'Lunch|2026-12-17 12:50'],
    ['mum birthday 14 jan', 'Mum birthday|2027-01-14 allday'], ['birthday 14th january 5pm', 'Birthday|2027-01-14 17:00'],
    ['party dec 25', 'Party|2026-12-25 allday'], ['party dec 25 8pm', 'Party|2026-12-25 20:00'], ['exam 3 march 2027 9am', 'Exam|2027-03-03 09:00'],
    ['exam 20/12', 'Exam|2026-12-20 allday'], ['exam 5/1 10:15', 'Exam|2027-01-05 10:15'], ['exam 2026-12-20 10:15', 'Exam|2026-12-20 10:15'],
    ['leap 29 feb', 'why:That day doesn’t exist'], ['x 31 feb 2027', 'why:That day doesn’t exist'], ['x 31/13', 'why:That day doesn’t exist'],
    ['x 2026-12-01', 'why:That day has passed'], ['x 25:00', 'why:That time doesn’t exist'], ['x 14:75', 'why:That time doesn’t exist'], ['x 0pm', 'why:That time doesn’t exist'],
    ['x today 9am', 'why:That time has passed'], ['standup at 14:30', 'Standup|2026-12-17 14:30'], ['standup 9.15am', 'Standup|2026-12-18 09:15'],
    ['buy 2 apples', 'why:Add a time, like 6pm, or a day'], ['buy 2 apples 5pm', 'Buy 2 apples|2026-12-17 17:00'], ['buy milk', 'why:Add a time, like 6pm, or a day'],
    ['', 'why:'], ['   ', 'why:'], ['6pm', 'Reminder|2026-12-17 18:00'], ['remind me to call Ali at 5 tomorrow', 'Call Ali|2026-12-18 17:00'],
    ['Remind me about the bill on friday', 'The bill|2026-12-18 allday'], ['امی کو فون 6pm', 'امی کو فون|2026-12-17 18:00'], ['🎂 cake tomorrow', '🎂 cake|2026-12-18 allday'],
    ['5 o\'clock tea', 'Tea|2026-12-17 17:00'], ['read chapter 6 tomorrow', 'Read chapter 6|2026-12-18 allday'], ['may 5 visit', 'Visit|2027-05-05 allday'], ['may call Ali 6pm', 'May call Ali|2026-12-17 18:00'],
    ['call at 7 in the morning', 'Call|2026-12-18 07:00'], ['day after tomorrow 8am run', 'Run|2026-12-19 08:00'], ['pay; rent\\now, 6pm', 'Pay; rent\\now|2026-12-17 18:00'],
    ['meet Dec 18 at 11', 'Meet|2026-12-18 11:00'], ['2pm - 3pm meeting', '3pm meeting|2026-12-17 14:00'],
];
const P = [  // with another day selected in the calendar
    [new Date(2026, 11, 22), 'call 6pm', 'Call|2026-12-22 18:00'], [new Date(2026, 11, 22), 'holiday', 'Holiday|2026-12-22 allday'],
    [new Date(2026, 11, 22), 'call tomorrow 6pm', 'Call|2026-12-18 18:00'], [new Date(2026, 11, 1), 'call 6pm', 'why:That day has passed'],
    [new Date(2026, 11, 1), 'call', 'why:That day has passed'], [new Date(2026, 11, 17), 'call 9am', 'Call|2026-12-18 09:00'],
    [new Date(2026, 11, 22), 'call at 3', 'Call|2026-12-22 15:00'],
];
let bad = 0;
const check = (text, want, picked) => {
    const r = parse(text, now, picked);
    const got = r.ok ? `${r.title}|${r.allDay ? f(r.start).replace(/ .*/, ' allday') : f(r.start)}` : `why:${r.why}`;
    if (got !== want) { bad++; print(`FAIL "${text}" -> ${got}   wanted ${want}`); }
};
T.forEach(([t, w]) => check(t, w, null));
P.forEach(([d, t, w]) => check(t, w, d));
// Never throws, whatever is typed.
const bits = ['at', '6', 'pm', 'next', 'friday', '31', 'feb', ':', '/', '12', 'in', 'an', 'hour', '99', 'noon', '(', '*', '\\'];
for (let i = 0; i < 20000; i++)
    parse(Array.from({length: 5}, () => bits[Math.floor(Math.random() * bits.length)]).join(i % 2 ? ' ' : ''), now, null);
print(`${T.length + P.length - bad} of ${T.length + P.length} phrases right`);
System.exit(bad ? 1 : 0);

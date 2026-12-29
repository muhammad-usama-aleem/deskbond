// Reminder words -> a date. "call mum 6pm" -> {title: "Call mum", start: today 18:00}.
// No GNOME imports, so tests can run it alone (tests/when_test.js).

const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const MONTH = '(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|' +
    'oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)';
const PERIODS = {morning: 9, noon: 12, midday: 12, afternoon: 15, evening: 19, tonight: 20, night: 20};
const MINUTE = 60000;

function addDays(date, n) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate() + n);
}

// A real calendar day, or null: new Date(2026, 1, 31) would quietly become 3 March.
function dayOf(year, month, day) {
    const d = new Date(year, month, day);
    return d.getMonth() === month && d.getDate() === day ? d : null;
}

function numberOf(word) {
    return /^an?$/.test(word) ? 1 : word === 'half an' ? 0.5 : parseFloat(word);
}

/**
 * @param {string} text what was typed
 * @param {Date} now
 * @param {Date?} picked the day selected in the calendar, used when the words name no day
 * @returns {{ok: boolean, title: string, start: Date?, allDay: boolean, why: string}}
 */
export function parse(text, now, picked = null) {
    let rest = ` ${text.replace(/\s+/g, ' ').trim()} `;
    const no = why => ({ok: false, title: '', start: null, allDay: false, why});
    if (!rest.trim())
        return no('');

    // Finds one pattern between word edges and cuts it out of the text.
    const take = pattern => {
        const m = rest.match(new RegExp(`(?<=[\\s,])(?:${pattern})(?=[\\s,.!?]|$)`, 'i'));
        if (m)
            rest = `${rest.slice(0, m.index)} ${rest.slice(m.index + m[0].length)}`;
        return m;
    };
    const titled = () => {
        const t = rest.replace(/\s+/g, ' ').trim()
            .replace(/^(please )?remind me( to| about| that)?\b/i, '')
            .replace(/(\s+(at|on|in|by|this|next))+$/i, '')
            .replace(/^(at|on|in|by)\s+/i, '')
            .replace(/^[\s,.;:-]+|[\s,;:-]+$/g, '');
        return t ? t[0].toUpperCase() + t.slice(1) : 'Reminder';
    };
    const done = (start, allDay) => ({ok: true, title: titled(), start, allDay, why: ''});

    const today = addDays(now, 0);

    // in 20 min, in an hour, in 1h30, in 1 hour 30 min, in 3 days
    const N = '(\\d+(?:\\.\\d+)?|half an|an?)';
    let m = take(`in ${N} ?(?:hours?|hrs?|h)(?: ?(?:and )?(\\d{1,2}) ?(?:minutes?|mins?|m)?)?`);
    if (m)
        return done(new Date(now.getTime() + Math.round(numberOf(m[1].toLowerCase()) * 60 + Number(m[2] ?? 0)) * MINUTE), false);
    m = take(`in ${N} ?(?:minutes?|mins?|m)`);
    if (m)
        return done(new Date(now.getTime() + Math.round(numberOf(m[1].toLowerCase()) * MINUTE)), false);

    // ---- the day ----
    let day = null, named = false, weekly = false, year = null;
    m = take('in (\\d+|an?) (days?|weeks?)');
    if (m) {
        day = addDays(today, numberOf(m[1].toLowerCase()) * (/^w/i.test(m[2]) ? 7 : 1));
        named = true;
    }
    if (!day && take('(?:the )?day after tomorrow'))
        day = addDays(today, 2);
    if (!day && take('tomorrow|tmrw|tmr'))
        day = addDays(today, 1);
    if (!day && take('today')) {
        day = today;
        named = true;
    }
    if (!day && take('next week'))
        day = addDays(today, 7);
    if (!day) {
        m = take('(\\d{4})-(\\d{1,2})-(\\d{1,2})');
        if (m) {
            day = dayOf(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
            if (!day)
                return no('That day doesn’t exist');
        }
    }
    if (!day) {
        let d, mon;
        if ((m = take(`(?:on )?(?:the )?(\\d{1,2})(?:st|nd|rd|th)?(?: of)? ${MONTH}(?:,? (\\d{4}))?`)))
            [d, mon, year] = [m[1], MONTHS.indexOf(m[2].slice(0, 3).toLowerCase()), m[3]];
        else if ((m = take(`(?:on )?${MONTH} (\\d{1,2})(?:st|nd|rd|th)?(?!\\d|[:.]\\d| ?[ap]m)(?:,? (\\d{4}))?`)))
            [mon, d, year] = [MONTHS.indexOf(m[1].slice(0, 3).toLowerCase()), m[2], m[3]];
        else if ((m = take('(?:on )?(\\d{1,2})/(\\d{1,2})(?:/(\\d{4}))?')))  // day first
            [d, mon, year] = [m[1], Number(m[2]) - 1, m[3]];
        if (m) {
            day = mon < 12 ? dayOf(Number(year ?? now.getFullYear()), mon, Number(d)) : null;
            if (day && !year && day < today)
                day = dayOf(now.getFullYear() + 1, mon, Number(d));
            if (!day)
                return no('That day doesn’t exist');
        }
    }
    if (!day) {
        // Short names only where they can't be a word: "on sun", "sat 9am", or at the end.
        m = take('(?:(on|next|this|coming) )?(sunday|monday|tuesday|wednesday|thursday|friday|saturday)') ??
            take('(on|next|this|coming) (sun|mon|tues?|wed|thur?s?|fri|sat)') ??
            take('()(sun|mon|tues?|wed|thur?s?|fri|sat)(?=\\s+(?:at )?\\d|\\s*$)');
        if (m) {
            const index = DAYS.findIndex(name => name.startsWith(m[2].slice(0, 3).toLowerCase()));
            let ahead = (index - now.getDay() + 7) % 7;
            if (m[1]?.toLowerCase() === 'next')  // the one in next week, weeks starting on Monday
                ahead = (7 - (now.getDay() + 6) % 7) + (index + 6) % 7;
            else
                weekly = ahead === 0;
            day = addDays(today, ahead);
        }
    }

    // ---- the time ----
    let hour = null, minute = 0, loose = false;
    m = take('(?:at |by )?(\\d{1,2})[:.](\\d{2}) ?([ap])\\.?m\\.?|(?:at |by )?(\\d{1,2}) ?([ap])\\.?m\\.?');
    if (m) {
        hour = Number(m[1] ?? m[4]);
        minute = Number(m[2] ?? 0);
        const pm = (m[3] ?? m[5]).toLowerCase() === 'p';
        if (hour > 23 || hour === 0 && pm || minute > 59)
            return no('That time doesn’t exist');
        if (hour <= 12)
            hour = hour % 12 + (pm ? 12 : 0);
    } else if ((m = take('(?:at |by )?(\\d{1,2}):(\\d{2})'))) {
        [hour, minute] = [Number(m[1]), Number(m[2])];
        if (hour > 23 || minute > 59)
            return no('That time doesn’t exist');
    } else if ((m = take('(?:at|by) (\\d{1,2})(?: ?o.?clock)?|(\\d{1,2}) ?o.?clock'))) {
        hour = Number(m[1] ?? m[2]);
        if (hour > 23)
            return no('That time doesn’t exist');
        loose = hour >= 1 && hour <= 12;  // "at 6": morning or evening, worked out below
    } else if (take('(?:at )?midnight')) {
        // The coming midnight belongs to the next day.
        day = addDays(day ?? (picked ? addDays(picked, 0) : today), 1);
        return done(day, false);
    }
    const period = take('(?:in the |this |at )?(morning|noon|midday|afternoon|evening|tonight|night)');
    if (period) {
        const word = period[1].toLowerCase();
        if (word === 'tonight' && !day)
            [day, named] = [today, true];
        if (hour === null) {
            hour = PERIODS[word];
        } else if (loose) {
            if (word === 'morning')
                hour %= 12;
            else if (hour < 12)
                hour += 12;
            loose = false;
        }
    }

    const own = day !== null;
    if (!day)
        day = picked ? addDays(picked, 0) : today;
    const at = (d, h) => new Date(d.getFullYear(), d.getMonth(), d.getDate(), h, minute);

    if (hour === null) {
        if (!own && day.getTime() === today.getTime())
            return no('Add a time, like 6pm, or a day');
        if (day < today)
            return no('That day has passed');
        return done(day, true);
    }
    if (loose) {
        const isToday = day.getTime() === today.getTime();
        if (isToday && hour < 12 && at(day, hour) <= now && at(day, hour + 12) > now)
            hour += 12;  // the next 6 o'clock
        else if (hour < 7 && !isToday)
            hour += 12;  // nobody plans things at 3 in the morning
        else if (isToday && hour === 12 && at(day, 12) <= now)
            return done(addDays(day, 1), false);
    }
    let start = at(day, hour);
    if (start <= now) {
        if (weekly)
            start = at(addDays(day, 7), hour);
        else if (!own && day.getTime() === today.getTime())
            start = at(addDays(day, 1), hour);
        else
            return no(named || own ? 'That time has passed' : 'That day has passed');
    }
    return done(start, false);
}

// A timer's length in seconds: "12" and "12 min" are minutes, "90s", "1:30" is 1 min 30 s, "1h 20m". 0 if it isn't one.
export function length(text) {
    const t = text.trim().toLowerCase();
    let m = t.match(/^(\d{1,4})(?:\.(\d))? ?(?:m|mins?|minutes?)?$/);
    if (m)
        return Number(m[1]) * 60 + Number(m[2] ?? 0) * 6;
    m = t.match(/^(\d{1,3}):([0-5]\d)(?::([0-5]\d))?$/);
    if (m)
        return m[3] ? Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]) : Number(m[1]) * 60 + Number(m[2]);
    m = t.match(/^(?:(\d{1,2}) ?(?:h|hrs?|hours?))? ?(?:(\d{1,4}) ?(?:m|mins?|minutes?))? ?(?:(\d{1,5}) ?(?:s|secs?|seconds?))?$/);
    return m ? Number(m[1] ?? 0) * 3600 + Number(m[2] ?? 0) * 60 + Number(m[3] ?? 0) : 0;
}

// The month, the chosen day's events, and reminders typed in plain words. Reminders go into GNOME's
// own calendar, so GNOME does the reminding and they show in its Calendar app too.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as Calendar from 'resource:///org/gnome/shell/ui/calendar.js';

import {Timers, box, column, icon, label} from '../ui.js';
import {parse} from '../when.js';

const FACTORY = ['org.gnome.evolution.dataserver.Calendar8', '/org/gnome/evolution/dataserver/CalendarFactory',
    'org.gnome.evolution.dataserver.CalendarFactory'];
const OURS = 'island-';  // how our reminders' ids start; only those can be deleted here
const MINUTES = 15;  // how long a reminder lasts in the calendar

const pad = n => String(n).padStart(2, '0');
const day = d => `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`;
const utc = d => `${d.toISOString().replace(/[-:]/g, '').slice(0, 15)}Z`;
const sameDay = (a, b) => day(a) === day(b);
const format = (date, pattern) => GLib.DateTime.new_from_unix_local(Math.floor(date.getTime() / 1000)).format(pattern);

function call(name, path, iface, method, params, reply, callback) {
    Gio.DBus.session.call(name, path, iface, method, params, reply && new GLib.VariantType(reply), Gio.DBusCallFlags.NONE, 15000, null,
        (bus, result) => {
            try {
                callback(null, bus.call_finish(result)?.deepUnpack());
            } catch (e) {
                callback(e);
            }
        });
}

// Opens the user's own ("Personal") calendar, then calls one of its methods.
function onCalendar(method, params, reply, callback) {
    call(...FACTORY, 'OpenCalendar', new GLib.Variant('(s)', ['system-calendar']), '(ss)', (error, opened) => {
        if (error) {
            callback(error);
            return;
        }
        const target = [opened[1], opened[0], 'org.gnome.evolution.dataserver.Calendar'];
        call(...target, 'Open', null, null, openError => {
            if (openError)
                callback(openError);
            else
                call(...target, method, params, reply, callback);
        });
    });
}

export function reminder({title, start, allDay}, uid, now = new Date()) {
    const text = title.replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');
    const end = allDay ? new Date(start.getFullYear(), start.getMonth(), start.getDate() + 1) : new Date(start.getTime() + MINUTES * 60000);
    return ['BEGIN:VEVENT', `UID:${uid}`, `DTSTAMP:${utc(now)}`,
        allDay ? `DTSTART;VALUE=DATE:${day(start)}` : `DTSTART:${utc(start)}`,
        allDay ? `DTEND;VALUE=DATE:${day(end)}` : `DTEND:${utc(end)}`,
        `SUMMARY:${text}`, 'BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${text}`,
        `TRIGGER;RELATED=START:${allDay ? 'PT9H' : 'PT0S'}`, 'END:VALARM', 'END:VEVENT'].join('\r\n');
}

export class CalendarTab {
    constructor(panel) {
        this._panel = panel;
        this._timers = new Timers();
        this._source = new Calendar.DBusEventSource();
        this._source.connect('changed', () => this._timers.after('list', 50, () => this._list()));

        this._number = label('island-day-number');
        this._weekday = label('island-day-name', '', {style: `color: ${panel.accent};`});
        this._month = label('island-dim');
        this._events = column('island-events');
        const scroll = new St.ScrollView({style_class: 'island-scroll', child: this._events, x_expand: true, y_expand: true,
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true});
        this._hint = label('island-dim island-reminder-hint');
        this._hint.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._entry = new St.Entry({style_class: 'island-entry', hint_text: 'Remind me… “call mum 6pm”', can_focus: true, x_expand: true,
            primary_icon: icon('list-add-symbolic', 14)});
        panel.typesIn(this._entry);
        this._entry.clutter_text.connect('text-changed', () => this._preview());
        this._entry.clutter_text.connect('activate', () => this._add());

        this._calendar = new Calendar.Calendar();
        this._calendar.setEventSource(this._source);
        this._calendar.connect('selected-date-changed', () => {
            this._list();
            this._preview();
        });
        this._calendar.add_style_class_name('island-calendar');
        // So do its days, and a day that has it is then destroyed with the month.
        Object.defineProperty(this._calendar, '_shouldDateGrabFocus', {get: () => false, set: () => {}});
        for (const arrow of [this._calendar._backButton, this._calendar._forwardButton])
            arrow.grab_key_focus = () => {};  // GNOME's arrows ask for the keyboard; here it stays with your window

        this.actor = box('island-tab-body', [
            column('island-day', [
                box('island-day-head', [this._number, column('', [this._weekday, this._month], {y_align: Clutter.ActorAlign.CENTER})]),
                scroll, this._hint, this._entry], {width: 320, y_expand: true}),
            column('', [this._calendar], {x_expand: true, x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.START}),
        ]);
    }

    recolor(accent) {
        this._weekday.style = `color: ${accent};`;
        this._list();  // the events' times
    }

    get idle() {
        return !this._entry.text;
    }

    get _day() {
        return this._calendar._selectedDate;
    }

    shown() {
        this._calendar.setDate(new Date());
        this._calendar.updateTimeZone();  // redraws "today" if the panel was last open yesterday
        this._list();
        this._preview();
    }

    hidden() {
        // GNOME's calendar helper watches one range of days for the whole desktop: hand this month back.
        this._calendar.setDate(new Date());
        this._entry.text = '';
    }

    _list() {
        if (!this._panel.open)
            return;
        const date = this._day, now = new Date();
        this._number.text = String(date.getDate());
        this._weekday.text = format(date, '%A');
        this._month.text = format(date, date.getFullYear() === now.getFullYear() ? '%B' : '%B %Y');
        this._events.destroy_all_children();
        const begin = new Date(date.getFullYear(), date.getMonth(), date.getDate());
        const end = new Date(begin.getFullYear(), begin.getMonth(), begin.getDate() + 1);
        const events = this._source.getEvents(begin, end);
        if (!events.length)
            this._events.add_child(label('island-dim', sameDay(date, now) ? 'Nothing planned today' : 'Nothing planned'));
        events.forEach(event => this._events.add_child(this._row(event, begin, end)));
    }

    _row(event, begin, end) {
        const whole = event.date <= begin && event.end >= end;
        const hours = St.Settings.get() && this._hours12() ? '%-l:%M %p' : '%H:%M';
        const time = label('island-event-time', whole ? 'All day' : event.date < begin ? '…' : format(event.date, hours),
            {style: `color: ${this._panel.accent};`});
        const text = label('', event.summary, {x_expand: true});
        text.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        const row = box('island-event', [time, text]);
        const uid = event.id.split('\n')[1] ?? '';
        if (uid.startsWith(OURS)) {
            const remove = new St.Button({style_class: 'island-mini', can_focus: true, accessible_name: 'Delete this reminder',
                child: icon('user-trash-symbolic', 13)});
            remove.connect('clicked', () => {
                if (!remove.asked) {  // a second, separate click, so neither a slip nor a double click deletes
                    remove.asked = Date.now();
                    remove.child = label('', 'Delete?');
                    return;
                }
                if (Date.now() - remove.asked < 500)
                    return;
                remove.reactive = false;
                onCalendar('RemoveObjects', new GLib.Variant('(a(ss)su)', [[[uid, '']], 'all', 0]), null, error => {
                    if (error)
                        this._say(`Couldn’t delete it: ${error.message}`, true);
                });
            });
            row.add_child(remove);
        }
        return row;
    }

    _hours12() {
        this._clockSettings ??= new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        return this._clockSettings.get_string('clock-format') === '12h';
    }

    _say(text, problem = false) {
        this._hint.text = text;
        this._hint.style = problem ? 'color: rgb(255, 184, 77);' : '';
    }

    _preview() {
        const typed = this._entry.text, now = new Date();
        const parsed = parse(typed, now, this._day);
        this._parsed = parsed.ok ? parsed : null;
        if (parsed.ok) {
            const d = parsed.start;
            const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
            const when = sameDay(d, now) ? 'Today' : sameDay(d, tomorrow) ? 'Tomorrow'
                : format(d, d.getFullYear() === now.getFullYear() ? '%A %-d %B' : '%A %-d %B %Y');
            this._say(`↵ ${parsed.title} · ${when}, ${parsed.allDay ? 'reminds you at 9:00' : format(d, this._hours12() ? '%-l:%M %p' : '%H:%M')}`);
        } else if (typed || !this._timers.has('said')) {
            this._say(parsed.why);
        }
    }

    _add() {
        this._preview();
        const parsed = this._parsed, typed = this._entry.text;
        if (!parsed || this._saving)
            return;
        this._saving = true;
        const uid = `${OURS}${GLib.uuid_string_random()}`;
        onCalendar('CreateObjects', new GLib.Variant('(asu)', [[reminder(parsed, uid)], 0]), '(as)', error => {
            this._saving = false;
            if (this._gone)
                return;
            if (error) {
                this._say(`Couldn’t save it: ${error.message}`, true);
                return;
            }
            this._timers.after('said', 4000, () => this._entry.text || this._say(''));
            if (this._entry.text === typed)
                this._entry.text = '';
            this._say(`✓ Saved: ${parsed.title}`);
        });
    }

    destroy() {
        this._gone = true;
        this._timers.clear();
        this.actor.destroy();
        this._source.destroy();
    }
}

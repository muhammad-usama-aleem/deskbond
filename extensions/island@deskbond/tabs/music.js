// What is playing, large: cover, buttons, and a bar to jump within the song.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';

import {Timers, box, clock, column, icon, label, picture} from '../ui.js';

export class MusicTab {
    constructor(panel) {
        this._panel = panel;
        this._timers = new Timers();
        this._cover = new St.Widget({style_class: 'island-cover', width: 220, height: 220, y_align: Clutter.ActorAlign.CENTER});
        this._note = icon('emblem-music-symbolic', 72, {style_class: 'island-cover-note', width: 220, height: 220});
        const cut = text => {
            text.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            return text;
        };
        this._title = cut(label('island-song', '', {x_align: Clutter.ActorAlign.START}));
        this._artist = cut(label('island-artist', '', {x_align: Clutter.ActorAlign.START}));
        this._slider = new Slider(0);
        this._slider.connect('drag-begin', () => (this._dragging = true));
        this._slider.connect('drag-end', () => {
            this._dragging = false;
            this._seek();
        });
        this._slider.connect('notify::value', () => {
            if (this._setting)
                return;
            this._at.text = clock(this._slider.value * this._length);
            if (!this._dragging)
                this._timers.after('seek', 150, () => this._seek());  // scrolled or moved with the keys
        });
        this._at = label('island-dim');
        this._total = label('island-dim');
        this._times = box('', [this._at, new St.Widget({x_expand: true}), this._total], {x_expand: true});
        const control = (name, size, text, act) => {
            const b = new St.Button({style_class: 'island-round', can_focus: true, accessible_name: text, child: icon(name, size)});
            b.connect('clicked', () => this._player && act(this._player));
            return b;
        };
        this._previous = control('media-skip-backward-symbolic', 20, 'Previous', p => p.previous());
        this._play = control('media-playback-start-symbolic', 28, 'Play or pause', p => p.playPause());
        this._play.add_style_class_name('island-round-big');
        this._next = control('media-skip-forward-symbolic', 20, 'Next', p => p.next());
        this._chips = box('island-chips', [], {x_align: Clutter.ActorAlign.CENTER});
        this._some = box('island-music', [
            new St.Widget({layout_manager: new Clutter.BinLayout(), y_align: Clutter.ActorAlign.CENTER}),
            column('island-music-side', [this._title, this._artist, this._slider, this._times,
                box('island-controls', [this._previous, this._play, this._next], {x_align: Clutter.ActorAlign.CENTER}), this._chips],
            {x_expand: true, y_align: Clutter.ActorAlign.CENTER}),
        ], {x_expand: true, y_expand: true});
        this._some.get_first_child().add_child(this._note);
        this._some.get_first_child().add_child(this._cover);
        this._none = column('island-empty', [icon('emblem-music-symbolic', 48, {x_align: Clutter.ActorAlign.CENTER}),
            label('', 'Nothing is playing', {x_align: Clutter.ActorAlign.CENTER})],
        {x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this.actor = box('island-tab-body', [this._some, this._none]);
        this._length = 0;
    }

    get _players() {
        return this._panel.island.players;
    }

    shown() {
        this.onMusic();
        this._timers.every('position', 1000, () => this._follow());
    }

    hidden() {
        this._timers.clear();
    }

    onMusic() {
        if (!this._panel.open || this._panel.tab !== 'music')
            return;
        const players = this._players, player = this._player = players?.current ?? null;
        this._some.visible = !!player;
        this._none.visible = !player;
        if (!player)
            return;
        this._title.text = player.trackTitle || 'Unknown title';
        this._artist.text = [player.trackArtists.join(', '), player.source.title].filter(t => t && t !== 'Unknown artist').join(' · ');
        this._play.child.icon_name = player.status === 'Playing' ? 'media-playback-pause-symbolic' : 'media-playback-start-symbolic';
        for (const [b, can] of [[this._previous, player.canGoPrevious], [this._next, player.canGoNext]]) {
            b.reactive = can;
            b.opacity = can ? 255 : 80;
        }
        if (players.cover !== this._shownCover) {
            this._shownCover = players.cover;
            this._cover.content = players.cover ? picture(players.cover) : null;
            this._cover.visible = !!players.cover;
        }
        this._length = players.length(player);
        this._slider.visible = this._times.visible = this._length > 0;
        this._slider.style = `-barlevel-active-background-color: ${players.color}; -slider-handle-radius: 7px;`;
        this._total.text = clock(this._length);

        this._chips.destroy_all_children();
        const all = players.all;
        this._chips.visible = all.length > 1;
        if (all.length > 1) {
            for (const p of all) {
                const b = new St.Button({style_class: 'island-chip', label: p.source.title || 'Player', can_focus: true});
                if (p === player)
                    b.add_style_pseudo_class('checked');
                b.connect('clicked', () => players.pick(p));
                this._chips.add_child(b);
            }
        }
        this._follow();
    }

    _follow() {
        const player = this._player;
        if (!player || !this._length || this._dragging || this._timers.has('seek'))
            return;
        this._players?.position(player, seconds => {
            if (player !== this._player || this._dragging || this._timers.has('seek') || !this._length)
                return;
            this._setting = true;
            this._slider.value = Math.min(1, seconds / this._length);
            this._setting = false;
            this._at.text = clock(Math.min(seconds, this._length));
        });
    }

    _seek() {
        if (this._player && this._length)
            this._players?.seek(this._player, this._slider.value * this._length);
    }

    destroy() {
        this._timers.clear();
        this._player = null;
        this.actor.destroy();
    }
}

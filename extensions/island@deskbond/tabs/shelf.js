// Only a place: the shelf itself is a window of the service, which sits exactly here (see island.py).
import Clutter from 'gi://Clutter';

import {column, icon, label} from '../ui.js';

export class ShelfTab {
    constructor(panel) {
        this._panel = panel;
        this._missing = column('island-empty', [icon('folder-download-symbolic', 48, {x_align: Clutter.ActorAlign.CENTER}),
            label('', 'The Deskbond service isn’t running, so the shelf can’t open', {x_align: Clutter.ActorAlign.CENTER})],
        {x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this.actor = column('island-tab-body', [this._missing]);
    }

    shown() {
        this._missing.visible = !this._panel.island.hub.connected;
    }

    lost() {
        this._missing.show();
    }

    hidden() {
    }

    destroy() {
        this.actor.destroy();
    }
}

# The switches

Made by `docs/make_switches.py`. The first column has the names used in `extras.json`.
(Here the two laptops are called Desktop and Laptop.) `true` or `false`, one of the choices, or for `captions` one per laptop: `{"here": true, "peer": false}`.

## Between the laptops

| Name | Switch | At first | What it does |
|---|---|---|---|
| `clipboard` | Clipboard sync | on | Copy text or an image on one laptop and paste it on the other. |
| `files` | Copy files and folders | on | Files and folders copied in Files can be pasted on the other laptop. |
| `files_send` | Send copied files | `paste` | When I paste: Ctrl+C only copies. Ctrl+V on the other laptop brings the files over and pastes them once they have arrived. Choices: `paste`, `copy`. |
| `drag` | Drag files across | on | Drag files over the edge of the screen and drop them on the other laptop. |
| `progress_panel` | Copy progress panel | on | Shows how a copy is going, in the bottom-right corner of both screens. |
| `auto_unstick` | Unstick Laptop keys by itself | on | Each time the cursor comes back to Desktop, release any keys left held down on Laptop. A stuck Alt or Shift there turns clicks into moving windows. |
| `deskflow_watchdog` | Restart mouse sharing if it gets stuck | on | If Laptop knocks for 30 seconds and isn't let in, restart mouse sharing. |

## Screens

| Name | Switch | At first | What it does |
|---|---|---|---|
| `peer_screen` | Laptop Screen | on | Show Laptop's screen in a window on Desktop (app menu: Laptop Screen). |
| `extend` | Extend to Laptop | locked | Use Laptop as a second monitor for Desktop. Off for safety: the virtual display it uses froze the screen in testing. |
| `show` | Desktop Screen on Laptop | locked | Show Desktop's screen on Laptop and use it from there. Off: Laptop's mouse and keyboard could loop back through mouse sharing. |

## Live captions

| Name | Switch | At first | What it does |
|---|---|---|---|
| `captions` | Live captions | off | Subtitles at the bottom of the screen for whatever that laptop plays: Teams calls, YouTube, videos. Ctrl+Alt+C switches them on that laptop. The speech is recognised on Desktop's graphics card; audio is never saved. |
| `captions_language` | Caption language | `english` | Always English translates Urdu and other languages as they are spoken. Choices: `english`, `as_spoken`. |

## Screen and look

| Name | Switch | At first | What it does |
|---|---|---|---|
| `smooth_screen` | Smooth screen | off | The screen's fastest rate on the charger, for smoother scrolling and animations; 60 Hz on battery, to save power. The screen blinks for a moment when it switches. |
| `fonts` | Modern fonts | off | Inter for menus and windows, JetBrains Mono for terminals. Your sizes are kept, and switching off puts your earlier fonts back. |
| `rounded_corners` | Rounded window corners | off | Rounds the corners of every window, using the GNOME add-on Rounded Window Corners Reborn (install it once with the button at the bottom). |
| `startup_desktop` | Start on the desktop after login | off | After you log in, GNOME shows your desktop, not the overview, as Ubuntu's dock asks. Without this, the add-ons that start before the dock can make it miss its moment. Follows the dock's own “Show overview on startup” setting. |
| `day_night_wallpaper` | Day-and-night wallpaper | off | Fades from the night picture to the day picture around sunrise, and back around sunset where you are. Switching off puts your earlier wallpaper back. |

## Clipboard history

| Name | Switch | At first | What it does |
|---|---|---|---|
| `clipboard_history` | Clipboard history (Super+V) | off | Super+V lists what you copied recently, text and pictures, and you pick one. Kept in memory only, never saved; password-manager copies are skipped. While it's on, Super+M opens the notifications. |
| `clipboard_pick` | Picking an item | `paste` | In VS Code's terminal, paste with Ctrl+Shift+V yourself. Choices: `paste`, `copy`. |

## Keyboard lights

| Name | Switch | At first | What it does |
|---|---|---|---|
| `lights` | Keyboard lights (everything) | off | Colours and effects for your keyboard; you pick them in the Keyboard Lights window or the Island's Lights tab. Off: the keyboard gets back the colours it had before. |
| `lights_music` | Take the song's colour | on | While music plays, the keyboard takes the colour of the song's cover. Needs the Island on. |
| `lights_timer` | Flash when a timer ends | on | A few white flashes when the Island's timer is done. |
| `lights_memory` | Amber when memory is nearly full | on | The keyboard breathes amber until there is room again. Needs the Island on. |
| `lights_apps` | Per-app looks | on | While an app is in front, the keyboard wears the look you saved for it in the Keyboard Lights window (button below). |

## Island

| Name | Switch | At first | What it does |
|---|---|---|---|
| `island` | Island (everything) | off | The live pill in the top bar that opens into a panel when you point at it. Off: GNOME's own clock and popups come back. Your choices below are kept. |
| `island_music` | Pill: music | on | The cover, moving bars and a new song's title while something plays. |
| `island_volume` | Pill: volume | on | A small level bar in the pill instead of GNOME's box in the middle of the screen. |
| `island_brightness` | Pill: brightness | on | The same, for the screen's brightness. |
| `island_charger` | Pill: charger | on | Says “Charging” or “On battery”, with the percentage, when you plug in or unplug. |
| `island_countdown` | Pill: timer countdown | on | The time left on a running timer, next to the clock. |
| `island_memory` | Pill: memory warning | on | Warns before the memory is full, and names the app that holds the most. It never closes anything. |
| `island_tab_calendar` | Tab: Calendar | on | The month, the day's events, and reminders in your own words, like “call mum 6pm”. |
| `island_tab_music` | Tab: Music | on | The big cover, play, pause, next, and a bar to jump within the song. |
| `island_tab_laptops` | Tab: Laptops | on | Is Laptop connected, what is being copied, and buttons for its screen, captions and stuck keys. |
| `island_tab_shelf` | Tab: File shelf | on | Drop files on the island to park them, and drag them out later. It only remembers where they are. |
| `island_tab_timer` | Tab: Timer | on | A countdown and a stopwatch. Switching this off stops a running timer. |
| `island_tab_health` | Tab: Laptop health | on | Memory, processor, graphics card, temperature, battery, and the apps that use the most memory. |
| `island_tab_clipboard` | Tab: Clipboard | on | Your last 20 copies; a click pastes one. Needs the clipboard history above. |
| `island_tab_notes` | Tab: Notes | on | A scratch pad that saves itself. Your notes are kept while this is off. |
| `island_tab_lights` | Tab: Lights | on | Colours, effects, brightness and speed of the keyboard lights. |
| `island_tab_phone` | Tab: Phone | on | Your phone (paired in GSConnect): its battery, ring it, send it the clipboard, open the phone mirror, and send files: drag them onto the Island, hold them over Phone, drop. Nothing on the phone is changed. |

## Desktop colours

| Name | Switch | At first | What it does |
|---|---|---|---|
| `look` | Desktop colours (everything) | off | Mac-style colours for the top bar, menus, the Island and this window: Dark, Light or Auto, an accent colour, frosted glass and a tint of your wallpaper. Only colours change: sizes, corners and the dock stay as they are. Off: back to before. |
| `look_style` | Appearance | `dark` | Auto is Light from sunrise to sunset and Dark at night. Choices: `dark`, `light`, `auto`. |
| `look_colour` | Accent | `blue` | For the item under the pointer, switches, selections and today's date (the Mac's own colours). The keyboard's colour follows the Lights tab. Choices: `blue`, `purple`, `pink`, `red`, `orange`, `yellow`, `green`, `graphite`, `keyboard`. |
| `look_bar` | Top bar | `frosted` | Frosted blurs what's behind it. Clear has no background: its text turns white or black to suit the wallpaper, and it stays frosted if the wallpaper is too busy for that. Choices: `frosted`, `clear`, `solid`. |
| `look_glass` | Menus | `frosted` | Menus, quick settings, the calendar, notifications and the Island. Frosted blurs what's behind them; text always stays readable. Choices: `frosted`, `solid`. |
| `look_tint` | Wallpaper tint | on | Bars, menus and this window take a little of the wallpaper's colour, as on a Mac. |
| `look_shell` | Top bar and menus | on | The top bar, quick settings, the calendar, notifications and every tray menu. |
| `look_island` | Island | on | The Island's pill and panel. |
| `look_extras` | Deskbond's window | on | This window (colours only). |
| `look_apps` | App windows | off | Files, Settings and other apps go light or dark with the Appearance above (Auto too), in Ubuntu's colour nearest your accent. Off: your own theme comes back. |

## Spotlight

| Name | Switch | At first | What it does |
|---|---|---|---|
| `spotlight` | Spotlight (everything) | off | Super+Space opens a search bar in the middle of the screen, as on a Mac: type, then Enter opens the top hit. Esc clears, then closes. Super+Space stops switching keyboard layouts meanwhile (you have one). |
| `spotlight_apps` | Apps | on | Your apps, and actions like Lock or Power off. |
| `spotlight_calculator` | Maths and units | on | Sums and conversions, like 12*7 or 5 km in miles (GNOME's Calculator). Enter copies the answer. |
| `spotlight_settings` | Settings | on | Pages of GNOME's Settings, like Wi-Fi or Sound. |
| `spotlight_files` | Files and folders | on | From Files (GNOME's file search). |
| `spotlight_calendar` | Calendar events | on | From GNOME's Calendar. |
| `spotlight_more` | Characters, clocks, terminal | on | Emoji and symbols, world clocks and open terminal tabs. |

## Desktop widgets

| Name | Switch | At first | What it does |
|---|---|---|---|
| `widgets` | Desktop widgets (everything) | off | A clock, the calendar, the weather and the batteries on the desktop, over your wallpaper and under your windows, as on a Mac. Clicks go through them to your desktop icons. |
| `widgets_clock` | Clock | on | The time, the day and the date. |
| `widgets_calendar` | Calendar | on | This month, and what's next in your calendar today and tomorrow. |
| `widgets_weather` | Weather | on | Your city's weather from Open-Meteo, every 30 minutes (only the city's position is sent). |
| `widgets_battery` | Batteries | on | This laptop's battery, and your phone's when GSConnect has it connected. |
| `widgets_corner` | Where | `top-left` | Picking a corner puts them back there after you've dragged them. Choices: `top-left`, `top-right`, `bottom-left`, `bottom-right`. |
| `widgets_move` | Move them by dragging | off | While this is on, drag the widgets anywhere on the desktop; they stay where you leave them. Switch it off again so clicks go through to your desktop icons. |

## Mac touches

| Name | Switch | At first | What it does |
|---|---|---|---|
| `quicklook` | Quick Look (Space in Files) | on | In Files, press Space to preview the file you picked; Space again closes it. |
| `gestures` | Touchpad gestures | off | Swipe up for the overview, down to go back, left and right to change desktops. Needs Touchégg and the X11 Gestures add-on; Touchégg's own gestures rest while this is on. |
| `gestures_fingers` | Fingers for swiping | `3` | How many fingers a swipe takes. Choices: `3`, `4`. |

## Window effects

| Name | Switch | At first | What it does |
|---|---|---|---|
| `effects` | Window effects (everything) | off | Mac-style motion for your windows. Needs GNOME's animations on (Settings → Accessibility: Reduce Animation off). |
| `effects_genie` | Genie minimize | on | Minimising pours the window into its dock icon, and it pours back out when you open it again. |
| `effects_wobbly` | Wobbly windows | on | Windows wobble like jelly while you drag them, and settle when you let go. |

# Change the app's look

The Orchestra app is built on Ink, the house design system, whose colors, spaces, sizes, radii and fonts are CSS custom properties named `--ink-*`. The app's page server links one more stylesheet after its own, if it exists: `<data>/ui/custom.css`, where `<data>` is `<data>`. A plugin update replaces the plugin's files but never that one.

**Rules**

- Write only `<data>/ui/custom.css` (create the `ui` folder if it is missing). Never write in the plugin folder.
- Change the look by overriding `--ink-*` custom properties, for example `:root { --ink-accent: ...; }`. Read the names that exist from the built stylesheet in `<root>/app/dist/assets/*.css` (search for `--ink-`) before using one; do not invent names. Keep both themes in mind: the dark theme's values are set under its own selector in that stylesheet, so override there too when the change is for both.
- Read `custom.css` first if it exists and edit it, keeping what the user already changed.
- Tell the user to reload the page in the app to see it.

**Reset the look** ("reset the look", "undo my changes to the look"): delete `<data>/ui/custom.css`, and say so in one line.

**A change CSS cannot make** (a new page, a moved control, new data on a page) is a change to the plugin, not to the look. Say so in one line, and offer with the question tool to make it in a clone of the repository: change `Plugins/orchestra/app/src/`, rebuild the app, and install the plugin from that clone. Do nothing more until they answer.

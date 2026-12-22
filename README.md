Warning: written mostly by Claude Code, and not tested thoroughly. Pull requests and feedback are welcome.

# helpbook

Write your Mac app's help in one Markdown file. `helpbook.py` turns it into an Apple help book, the
bundle that Help > *Your App* Help opens, and the same pages as a small website.

Every page gets a contents sidebar, a breadcrumb trail, and previous and next links, in light and dark
appearance. The bundle gets the search indexes that Tips uses.

It's one Python file that needs only the standard library, so it runs on the Python that comes with
macOS. Building the bundle's search indexes needs macOS, for Apple's `hiutil`; the web pages build
anywhere.

## Why

Apple barely documents help books any more, and the tools for making them are old. On current macOS,
help opens in the Tips app, which saves its own copy of each app's help and keeps showing it after you
rebuild. helpbook makes the bundle, and can clear that copy.

## Quick start

    cd sample
    python3 ../helpbook.py help.json

That builds `sample/build/Sample.help` and `sample/build/Sample Help Web`. Open
`build/Sample Help Web/index.html` in a browser to look at the pages.

## Settings

Each project has a settings file, usually `help.json`. Paths in it are relative to the settings file.

```json
{
  "source": "My App Help.md",
  "title": "My App Help",
  "bundle": "MyApp.help",
  "bundle_id": "com.example.MyApp.help",
  "app_bundle_id": "com.example.MyApp",
  "web": "My App Help Web",
  "images": "help-images",
  "locale": "en"
}
```

| Setting | What it is |
|---|---|
| `source` | The Markdown draft. Required. |
| `title` | The book's title. Required. |
| `bundle` | The help bundle to write. Leave it out to build only the web pages. |
| `bundle_id` | The bundle's identifier. Required with `bundle`. It must match the app's `CFBundleHelpBookName`. |
| `app_bundle_id` | The app's identifier, for `--clear-tips-cache`. |
| `web` | The folder for the web pages. Leave it out for no web copy. |
| `images` | A folder of pictures, copied into both outputs as `images/`. Hidden files, such as `.gitkeep`, aren't copied. |
| `locale` | The bundle's `.lproj` folder and the pages' language. Defaults to `en`. |
| `css` | A style sheet to use in place of the built-in one. |

Each run deletes `bundle` and `web` and writes them again, so don't edit anything in them. helpbook
won't replace a folder that holds the draft, its settings, or its pictures.

## Writing the draft

- Each `# ` heading starts a page. `## ` and `### ` headings are sections in it.
- A "Page tree:" list in the draft's first HTML comment sets the order and nesting of the pages: one
  title per line, indented two spaces, and two more for each level down. The first page is the book's
  front page, `index.html`, which also lists the contents. Without a page tree, the pages are in draft
  order, all at one level. A title may end in `(folder)`, which is ignored.
- A page title in double quotes, such as "Getting started", becomes a link to that page.
- HTML comments are left out. So are block quotes that start with 📷, for notes about screenshots
  still to take. Other block quotes appear as notes.
- Pictures: `![Description](images/name.png)` shows `name.png` from the `images` folder.
- Supported Markdown: paragraphs, `- ` and `1. ` lists (with one level of nesting, indented 2 to 4
  spaces), `**bold**`, `*italic*`, `` `code` ``, `[links](url)`, and `![pictures](path)`. Nothing else:
  no tables, code blocks, or deeper lists.

`sample/Sample Help.md` shows all of these.

## Adding the help to your app

1. Build the bundle, then add it to the Mac app's target in Xcode as a **folder reference** (the blue
   folder icon), so Xcode copies it into the app's Resources as is.
2. In the app's Info.plist, set `CFBundleHelpBookFolder` to the bundle's folder name (`MyApp.help`) and
   `CFBundleHelpBookName` to its `bundle_id`.
3. Help > *Your App* Help calls `showHelp:`, which opens the book. Nothing else to write.

To rebuild the help whenever the draft changes, add a Run Script build phase before Copy Bundle
Resources:

```sh
/usr/bin/python3 -I "$SRCROOT/Tools/helpbook/helpbook.py" "$SRCROOT/Support/help.json" --clear-tips-cache
```

List the draft and `helpbook.py` as the phase's input files, and the bundle's `index.html` as its
output file, so Xcode runs it only when one of them changes. The phase writes outside the build folder
and into `~/Library`, so turn off **User Script Sandboxing** (`ENABLE_USER_SCRIPT_SANDBOXING`) for the
target. Xcode doesn't notice a change to a picture alone; run the script by hand.

## Seeing your changes

Tips saves its own copy of each app's help book, keyed on the **app's** version, not the bundle's.
After you rebuild the app under the same version, Tips keeps showing the old pages until that copy is
cleared. `--clear-tips-cache` does it: it quits Tips, stops `helpd`, and deletes the copies for
`app_bundle_id`. By hand:

```sh
killall Tips helpd
find ~/Library/Group\ Containers/group.com.apple.helpviewer.content/Library/Caches \
     ~/Library/Caches/com.apple.helpd/Generated \
     -maxdepth 1 -name 'com.example.MyApp*' -exec rm -rf {} + 2>/dev/null
```

People who install a new version of your app see the new help without this.

## Version control

Rebuilding with no page changes keeps the old search indexes, since `hiutil` writes different bytes
each time. So a rebuild that changes nothing shows no changes. Commit the bundle if your app builds
from it, so a build doesn't need the script.

## Publishing the web pages

Upload the contents of the `web` folder to its own folder on your site, such as
`example.com/myapp/help/`. The pages link to each other with relative links, so any folder works. Don't
upload them where an `index.html` already is: the help's front page is `index.html` too.

## License

MIT. See [LICENSE](LICENSE).

# Luna, a desktop cat that tidies up

![Luna walking, sitting down, waving and lying down](luna.gif)

Luna is a small black British Shorthair who lives on your Windows desktop. She walks along the taskbar, naps, washes herself, watches your mouse, and puts loose files on your desktop into folders.

## Start her

You need Windows 10 or 11 and [Python 3.12](https://www.python.org/downloads/) or newer. Nothing else has to be installed.

1. Download this repository and put the folder where it can stay.
2. Double-click `cat.pyw`.

To get a launcher, make a shortcut to `cat.pyw` on your desktop and choose `luna_face.ico` as its icon.

## Live with her

| Do this | And she |
|---|---|
| Click | purrs |
| Click three times | rolls over for a belly rub |
| Double-click | tidies the desktop |
| Drag | lets you carry her |
| Right-click | shows her menu: tidy, undo, line up icons, start with Windows, close |

## How she tidies

- Everything goes into one folder on the desktop, `Luna_files`, sorted by kind of file.
- She only moves files. She never deletes or overwrites anything, and **Undo last tidy** puts everything back.
- She leaves shortcuts, folders, open files and unfinished downloads alone.
- With **Tidy by itself** on, she waits a minute for new files, and an hour for kinds you may still be working on.

Choose **Edit sorting rules** in her menu to change where things go. The rules are in `rules.json`.

## She stays light

She runs at the lowest priority, redraws only when something changes, and hides while a game is in front. On the laptop she was made on (Intel i7-11800H) she uses about 43 MB of memory and 0.01% of the processor while sitting.

Her settings and undo history are kept in `.desktop-cat` in your user folder.

## Change her look

The pictures in `art` were made with Gemini and Leonardo.Ai. `python draw_cat.py` cuts them out, turns them into pixel art and writes `sprites.bin`. Her walk is made in code from one standing picture. `python draw_icon.py` makes the icon.

## License

Luna is open source. Everything here, the code and the pictures, is under the [MIT License](LICENSE): download her, use her, change her and share her, as long as you keep the license text with your copy.

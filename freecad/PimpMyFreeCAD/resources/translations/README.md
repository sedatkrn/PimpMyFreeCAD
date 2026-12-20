# Translations

Pimp My FreeCAD follows FreeCAD's language (*Preferences → General → Language*). The texts are translated with
Qt: `PimpMyFreeCAD_<language>.ts` is the source a translator edits, `PimpMyFreeCAD_<language>.qm` the compiled file
FreeCAD loads (`init_gui.py` registers this folder with `Gui.addLanguagePath`).

| File | Language |
|---|---|
| `PimpMyFreeCAD_tr` | Turkish |
| `PimpMyFreeCAD_de` | German |
| `PimpMyFreeCAD_fr` | French |
| `PimpMyFreeCAD_es-ES` | Spanish |
| `PimpMyFreeCAD_ru` | Russian |
| `PimpMyFreeCAD_sr-CS` | Serbian (Latin) |
| `PimpMyFreeCAD_ja` | Japanese |
| `PimpMyFreeCAD.ts` | template for a new language |

The file names use FreeCAD's language codes (`FreeCADGui.supportedLocales()`), for example `es-ES`, `pt-BR` or
`zh-CN`.

## Adding or improving a language

1. Copy `PimpMyFreeCAD.ts` to `PimpMyFreeCAD_<code>.ts` (or open the existing file).
2. Translate it in Qt Linguist (or any `.ts` editor). Keep placeholders such as `%s`, `%d` and `%.3f` in the same
   order, and keep a trailing line break where the English text has one.
3. Run `update_translations.sh` to compile the `.qm` file, restart FreeCAD and check the result.

## In the code

Texts shown to the user are written in English and marked with `translate("PimpMyFreeCAD", "...")`; texts defined
in one place and shown later (error messages a function returns, mode names) with
`QT_TRANSLATE_NOOP("PimpMyFreeCAD", "...")`. Command menu texts and tooltips use the command's name as context, as in
FreeCAD's own workbenches: `QT_TRANSLATE_NOOP("PimpMyFreeCAD_RailPipe", "Rail Pipe")`. After changing texts, run
`update_translations.sh`: new texts appear unfinished in every `.ts` file until they are translated.

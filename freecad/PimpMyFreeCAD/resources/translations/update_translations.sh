#!/bin/sh
# Pimp My FreeCAD translations: refresh the .ts files from the Python sources and compile them to .qm.
# Needs Qt 6 lupdate / lrelease (e.g. "pyside6-lupdate" and "pyside6-lrelease" from pip install pyside6, or lupdate6 /
# lrelease6 from a Qt or FreeCAD conda environment). Run it from anywhere:  sh update_translations.sh
set -e
cd "$(dirname "$0")"
LUPDATE=${LUPDATE:-pyside6-lupdate}
LRELEASE=${LRELEASE:-pyside6-lrelease}
SOURCES=$(ls ../../*.py)
# template for new languages, then every language file (new strings appear unfinished, removed ones are dropped)
$LUPDATE $SOURCES -ts PimpMyFreeCAD.ts -no-obsolete
for ts in PimpMyFreeCAD_*.ts; do
    $LUPDATE $SOURCES -ts "$ts" -no-obsolete
    $LRELEASE "$ts" -qm "${ts%.ts}.qm"
done

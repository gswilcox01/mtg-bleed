# Run from repo root (where in/, out/, in2/, out2/ live).
# First target is the default when you run `make` with no arguments.
PYTHON ?= python

.PHONY: add-black-border fix-corner-bleed

add-black-border:
	$(PYTHON) add-black-border.py

fix-corner-bleed:
	$(PYTHON) fix_corner_bleed.py

# Umbral calibrado en notebooks/04_calibration.ipynb. Otro valor: make refresh UMBRAL=0.87
UMBRAL ?= 0.8699
PYTHON ?= python

.PHONY: refresh
refresh:
	$(PYTHON) -m src.refresco --umbral $(UMBRAL)

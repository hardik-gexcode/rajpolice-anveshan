PYTHON ?= python
DATA ?= data/PS05_demo_data
OUT ?= artifacts
MODEL ?= models/synthetic.json

.PHONY: setup test train predict analyze verify serve demo docker
setup:
	$(PYTHON) -m pip install -e .

test:
	$(PYTHON) -m unittest discover -s tests -v

train:
	$(PYTHON) -m anveshan train --output "$(OUT)/model.json" --metrics "$(OUT)/metrics.json"

predict:
	$(PYTHON) -m anveshan predict --input "$(DATA)" --model "$(MODEL)" --output "$(OUT)/predictions.json"

analyze:
	$(PYTHON) -m anveshan analyze --input "$(DATA)" --model "$(MODEL)" --reports --output "$(OUT)/analysis"

verify:
	$(PYTHON) -m anveshan verify-sample --input "$(DATA)" --statements-only --output "$(OUT)/ncrp-comparison.json"

serve:
	$(PYTHON) -m anveshan serve --input "$(DATA)" --model "$(MODEL)"

demo:
	$(PYTHON) -m anveshan export-html --input "$(DATA)" --model "$(MODEL)" --output "$(OUT)/Anveshan_PS05_Demo.html"

docker:
	docker build -t anveshan:local .

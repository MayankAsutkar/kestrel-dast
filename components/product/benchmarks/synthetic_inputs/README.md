# synthetic_inputs/

* `fixture_report.json` — a real `kestrel.product.report` v1.0 export produced
  by the product backend against the **standalone fixture controller**
  (`python -m benchmarks.runner.cli export-fixture-bundle --out ...`). Every
  value is synthetic; the report is labelled `STANDALONE FIXTURE — NOT LIVE`.
* `labels.synthetic.json` — labels the product team wrote against that fixture
  to exercise every scoring branch.

Scores computed from these files prove the **scoring pipeline** works. They are
not detection-accuracy results and must never be presented as such.

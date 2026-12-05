# Explicit matrix packaging interpreter

Initial Ubuntu Python3.13 CI passed the financial tests and failed package construction: `uv build --no-build-isolation` followed .python-version3.12 and selected an environment without hatchling. The failure is a packaging/matrix selection defect, not passing remote evidence.

The workflow now uses `uv build --python ${{ matrix.python }}` with the declared isolated build-system requirements. Actual local `uv build --python 3.13` passes; explicit-build313.log records the command outcome. Existing independent Python3.12/3.13 financial, temporal/permission and recovery evidence remains attached to identical domain/source/test bytes. The only implementation-file change in this follow-up is CI configuration. Final remote CI status is recorded centrally after the corrected commit is checked.

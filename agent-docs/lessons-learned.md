
- system python has no pip/ensurepip -> install uv to ~/.local/bin and `uv venv .venv && uv pip install --python .venv/bin/python ...`
- typesafe images: each side must be 280-1568 px, total px <= 2,458,624, else 400 'Invalid image dimensions' -> resize before sending (box fractions are scale-invariant)
- api.typesafe.ai accepts multipart (recommended by docs); the jevmodel.org mirror does not
- typesafe counts each reference of an image again toward the 32 MiB expanded-request limit -> check bytes x uses before sending; put images used by several questions in state once

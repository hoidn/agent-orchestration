# Standard: a code change

Review the change as a maintainer would before merging it. Cite a rule by its number.

1. The change does what its description or commit message says, and nothing it does not say.
2. No input, state or ordering that the code can meet makes it fail, lose data or return a wrong result.
3. An error is reported with enough context to act on; none is silently ignored.
4. The change adds no security hole: no injection, no secret in the code, no unchecked input reaching a shell, a
   query or a file path.
5. A behaviour the change adds or alters is covered by a test that would fail without it.
6. The change fits the code around it: it reuses what exists instead of adding a second mechanism beside the first.
7. A reader can follow the change without its author: names say what things are, and a non-obvious choice is
   explained.

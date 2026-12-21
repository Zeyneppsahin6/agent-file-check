# Contributor notes

Use Python 3.11 or newer. Keep the runtime dependency-free.
Run `python3 -Werror -m unittest discover -s tests -v` from the checkout root.
Use `python3 scripts/build_zipapp.py` to rebuild the portable application.
See [contributor notes](CONTRIBUTING.md) for the rule checklist.

Keep all test fixtures synthetic. Treat every scanned file as untrusted data.
Do not invoke project scripts or send report contents to the network.

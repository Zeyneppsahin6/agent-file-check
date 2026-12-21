#!/bin/zsh -f
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd -- "${0:A:h}" || exit 2
if ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  echo 'Python 3.11+ gerekli. / Python 3.11+ required.'
  exit 2
fi
if [[ ! -f dist/agent-file-check.pyz ]]; then
  python3 -I scripts/build_zipapp.py || exit 2
fi
echo 'Agent File Check  ·  Mac'
echo 'Proje klasörünü bu pencereye sürükle ve Enter’a bas.'
echo 'Örnek rapor için sadece Enter’a bas.'
echo 'Drag a project folder here, or press Return for a demo.'
input=''
IFS= read -r input || exit 2
input=${input% }
folder="${(Q)input}"
[[ -n "$folder" ]] || folder='examples/conflict'
report="agent-file-check-$(date +%Y%m%d-%H%M%S)-$$.report.html"
if python3 -I dist/agent-file-check.pyz --format html --output "$report" --fail-on never -- "$folder"; then
  echo "Rapor / Report: $PWD/$report"
  if [[ "${1:-}" != "--no-open" ]]; then open "$report"; fi
else
  echo 'Klasörü ve talimat dosyalarını kontrol et. / Check the folder and instruction files.'
  exit 2
fi

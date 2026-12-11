#!/usr/bin/env bash
# Рендеринг C4-моделі з workspace.dsl (architecture as code).
# Потрібні: structurizr-cli (brew install structurizr-cli), plantuml (brew install plantuml).
set -euo pipefail
cd "$(dirname "$0")"
structurizr-cli validate -workspace workspace.dsl
structurizr-cli export -workspace workspace.dsl -format mermaid -output generated        # для Markdown/GitHub
structurizr-cli export -workspace workspace.dsl -format plantuml/c4plantuml -output generated
plantuml -tpng -Sdpi=150 generated/*.puml                                                    # PNG для звітів
